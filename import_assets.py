"""
Bulk & AI-Vision Hardware Label Importer for JumpCloud Asset Management.

Reads a JSON batch of hardware items (extracted from label photos by an AI agent or
prepared from a purchase order) and performs fast, idempotent create/update/rename
operations directly via the official JumpCloud API (`x-api-key`).
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

from jc_client import (
    JumpCloudCatalog,
    jc_request,
    load_config,
    serialize_editable_fields,
    utc_now_iso,
)


def parse_iso_datetime(date_str: str) -> str:
    s = (date_str or "").strip()
    if not s:
        return utc_now_iso()
    if "T" in s and s.endswith("Z"):
        return s
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            dt = datetime.strptime(s, fmt)
            now_utc = datetime.now(timezone.utc)
            if dt.date() == now_utc.date():
                return utc_now_iso()
            return dt.strftime("%Y-%m-%dT12:00:00.000Z")
        except ValueError:
            continue
    return utc_now_iso()


def normalize_item(raw: dict[str, Any], config: dict[str, Any]) -> dict[str, str]:
    """Apply naming prefixes, category mappings, and default values to an input item."""
    categories = config.get("categories") or {}
    defaults = config.get("defaults") or {}

    old_name = str(raw.get("old_name") or "").strip()
    cat_key = str(raw.get("category") or raw.get("type") or "other").strip().lower()
    fallback_rule = {"section": "accessories", "prefix": "AST-", "type": "Other"}
    rule = categories.get(cat_key, categories.get("other", fallback_rule))

    prefix = str(raw.get("prefix") if raw.get("prefix") is not None else rule["prefix"])
    asset_type = str(raw.get("type") or rule["type"]).strip()
    section = str(raw.get("section") or rule["section"]).strip().lower()

    serial = re.sub(r"\s+", "", str(raw.get("serial_number") or "").strip())
    if prefix and serial.upper().startswith(prefix.upper()):
        serial = serial[len(prefix):]

    seq_raw = raw.get("sequential") if raw.get("sequential") is not None else raw.get("sequencial")
    match_seq = re.match(r"^(?:ASSET[-_]?|PAT[-_]?)?#?(\d+)$", serial, re.I) if serial else None
    use_sequential = seq_raw is not None or (
        match_seq is not None
        and asset_type.lower() != "yubikey"
        and (serial.upper().startswith(("ASSET", "PAT", "#")) or len(match_seq.group(1)) <= 3)
    )

    if use_sequential:
        num_str = str(seq_raw).strip() if seq_raw is not None else match_seq.group(1)
        digits = re.sub(r"\D", "", num_str)
        if not digits:
            raise ValueError(f"Invalid sequential number in item: {raw}")
        seq_code = f"{int(digits):03d}"
        seq_prefix = f"{prefix}-" if prefix and not prefix.endswith("-") else prefix
        name = str(raw.get("new_name") or raw.get("name") or f"{seq_prefix}{seq_code}").strip()
        serial = ""
    elif old_name and (raw.get("new_name") or raw.get("name")):
        name = str(raw.get("new_name") or raw.get("name")).strip()
    else:
        if not serial:
            raise ValueError(f"Item requires either 'serial_number' or 'sequential': {raw}")
        if asset_type.lower() == "yubikey":
            digits = re.sub(r"\D", "", serial)
            serial = (digits or serial).zfill(8)
        name = str(raw.get("new_name") or raw.get("name") or f"{prefix}{serial}").strip()

    model = str(raw.get("model") or "").strip()
    if not old_name and not model:
        raise ValueError(f"Item requires 'model': {raw}")

    tag = str(raw.get("new_tag") or raw.get("tag") or name).strip()

    loc_val = (
        str(defaults.get("location") or "").strip()
        if "location" not in raw or raw.get("location") is None
        else str(raw.get("location")).strip()
    )
    own_val = (
        str(defaults.get("ownership_type") or "Company Owned").strip()
        if "ownership_type" not in raw or raw.get("ownership_type") is None
        else str(raw.get("ownership_type")).strip()
    )

    return {
        "old_name": old_name,
        "clear_serial": "1" if raw.get("clear_serial") else "",
        "section": section,
        "name": name,
        "tag": tag,
        "type": asset_type,
        "status": str(raw.get("status") or defaults.get("status") or "Ready").strip(),
        "location": loc_val,
        "owner": str(raw.get("owner") or "").strip(),
        "date_deployed": parse_iso_datetime(str(raw.get("date_deployed") or "")),
        "model": model,
        "vendor": str(raw.get("vendor") or "").strip(),
        "ownership_type": own_val,
        "serial_number": serial,
        "imei": re.sub(r"\D", "", str(raw.get("imei") or "").strip()),
    }


def upsert_asset(item: dict[str, str], catalog: JumpCloudCatalog) -> tuple[str, str]:
    sec = item["section"]
    payload_updates: dict[str, Any] = {
        "name": item["name"],
        "tag": item["tag"],
        "type": item["type"],
        "status": item["status"],
        "date_deployed": item["date_deployed"],
        "model": item["model"],
    }
    if item["vendor"]:
        payload_updates["vendor"] = item["vendor"]
    if item["location"]:
        payload_updates["location"] = item["location"]
    if item["ownership_type"]:
        payload_updates["ownership_type"] = item["ownership_type"]
    if item["owner"]:
        payload_updates["owner"] = item["owner"]
    if item["serial_number"]:
        payload_updates["serial_number"] = item["serial_number"]
    if sec == "devices" and item.get("imei"):
        payload_updates["imei"] = item["imei"]

    new_fields, _ = catalog.build_field_entries(sec, payload_updates)
    existing = catalog.assets_by_name[sec].get(item["name"].upper())

    if existing:
        asset_id = str(existing["id"])
        editable_cur = serialize_editable_fields(existing.get("fields", []))
        overwrite_ids = {f["fieldConfigId"] for f in new_fields}
        merged = [f for f in editable_cur if f["fieldConfigId"] not in overwrite_ids] + new_fields
        resp = jc_request("PUT", f"/api/v2/asset-management/{sec}/{asset_id}", payload={"fields": merged})
        saved = resp.get("asset") if isinstance(resp, dict) and "asset" in resp else resp
        catalog.assets_by_name[sec][item["name"].upper()] = saved
        return "UPDATED", asset_id

    resp = jc_request("POST", f"/api/v2/asset-management/{sec}", payload={"fields": new_fields})
    saved = resp.get("asset") if isinstance(resp, dict) and "asset" in resp else resp
    asset_id = str(saved.get("id") or "")
    catalog.assets_by_name[sec][item["name"].upper()] = saved
    return "CREATED", asset_id


def rename_asset(item: dict[str, str], catalog: JumpCloudCatalog) -> tuple[str, str]:
    sec = item["section"]
    old_name = item["old_name"]
    existing = catalog.assets_by_name[sec].get(old_name.upper())

    if not existing:
        already = catalog.assets_by_name[sec].get(item["name"].upper())
        if already:
            return "ALREADY_RENAMED", str(already["id"])
        raise RuntimeError(f"Asset '{old_name}' not found in '{sec}'.")

    asset_id = str(existing["id"])
    fmap = catalog.ensure_field_ids(sec)
    fc_name = fmap.get("name")
    fc_tag = fmap.get("tag")
    fc_serial = fmap.get("serial_number")
    if not fc_name or not fc_tag:
        raise RuntimeError("Could not resolve Name/Tag fieldConfigIds for rename.")

    editable_cur = serialize_editable_fields(existing.get("fields", []))
    kept: list[dict[str, Any]] = []
    for f in editable_cur:
        fcid = f["fieldConfigId"]
        if fcid in (fc_name, fc_tag):
            continue
        if fc_serial and fcid == fc_serial:
            val_sn = str(f.get("text", {}).get("value") or "").strip()
            if item.get("clear_serial") or val_sn.upper() == old_name.upper():
                continue
        kept.append(f)

    kept.insert(0, {"fieldConfigId": fc_tag, "label": "Tag", "dataType": "text", "editable": True, "text": {"value": item["tag"]}})
    kept.insert(0, {"fieldConfigId": fc_name, "label": "Name", "dataType": "text", "editable": True, "text": {"value": item["name"]}})

    resp = jc_request("PUT", f"/api/v2/asset-management/{sec}/{asset_id}", payload={"fields": kept})
    saved = resp.get("asset") if isinstance(resp, dict) and "asset" in resp else resp
    catalog.assets_by_name[sec].pop(old_name.upper(), None)
    catalog.assets_by_name[sec][item["name"].upper()] = saved
    return "RENAMED", asset_id


def main() -> int:
    try:
        sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")
    except Exception:
        pass

    parser = argparse.ArgumentParser(
        description="Bulk & AI-Vision Hardware Label Importer for JumpCloud Asset Management."
    )
    parser.add_argument("--file", "-f", type=str, help="Path to a UTF-8 JSON file containing the list of assets.")
    parser.add_argument("--json", "-j", type=str, help="Inline JSON array of assets.")
    parser.add_argument("--dry-run", action="store_true", help="Normalize and preview assets locally without calling the JumpCloud API.")
    parser.add_argument("--discover-fields", action="store_true", help="Discover and print your JumpCloud org's Asset Management fieldConfigIds.")
    args = parser.parse_args()

    config = load_config()

    if args.discover_fields:
        cat = JumpCloudCatalog(config=config)
        discovered = {
            "devices": cat.ensure_field_ids("devices"),
            "accessories": cat.ensure_field_ids("accessories"),
        }
        print(json.dumps(discovered, indent=2, ensure_ascii=False))
        return 0

    if args.file:
        raw_items = json.loads(Path(args.file).read_text(encoding="utf-8"))
    elif args.json:
        raw_items = json.loads(args.json)
    else:
        parser.print_help(sys.stderr)
        return 1

    if not isinstance(raw_items, list) or not raw_items:
        raise ValueError("Input must be a non-empty JSON array of asset objects.")

    t_start = time.perf_counter()
    normalized = [normalize_item(x, config) for x in raw_items]

    if args.dry_run:
        print(f"[DRY RUN] Normalized {len(normalized)} asset(s) (no API calls made):\n")
        print(json.dumps(normalized, indent=2, ensure_ascii=False))
        return 0

    sections_needed = {it["section"] for it in normalized}
    catalog = JumpCloudCatalog(config=config)
    for sec in sections_needed:
        catalog.preload_section_assets(sec)
        catalog.ensure_field_ids(sec)

    for idx, item in enumerate(normalized, start=1):
        t0 = time.perf_counter()
        if item.get("old_name"):
            print(f"[{idx}/{len(normalized)}] Renaming '{item['old_name']}' -> '{item['name']}'...")
            action, aid = rename_asset(item, catalog)
        else:
            print(f"[{idx}/{len(normalized)}] Upserting {item['name']} ({item['type']} | {item['model']})...")
            action, aid = upsert_asset(item, catalog)
        elapsed = time.perf_counter() - t0
        print(f"  -> {action} (ID: {aid}) in {elapsed:.2f}s")

    total_elapsed = time.perf_counter() - t_start
    print(f"\nDone: {len(normalized)} asset(s) processed via JumpCloud API in {total_elapsed:.2f}s.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
