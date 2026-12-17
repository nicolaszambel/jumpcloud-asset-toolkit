"""
Zero-dependency JumpCloud API & Asset Management client (Python 3.10+ stdlib only).

Handles authentication (`x-api-key` + optional MSP `x-org-id`), automatic pagination,
exponential backoff on rate limits, dynamic tenant `fieldConfigId` discovery, and
safe partial updates for JumpCloud Asset Management (`devices` and `accessories`).
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
ENV_PATH = BASE_DIR / ".env"
CONFIG_PATH = BASE_DIR / "config.json"
EXAMPLE_CONFIG_PATH = BASE_DIR / "config.example.json"
JC_BASE_URL = "https://console.jumpcloud.com"

# Canonical field keys -> (JumpCloud Field Label, logical field kind)
FIELD_SPECS: dict[str, tuple[str, str]] = {
    "name": ("Name", "text"),
    "tag": ("Tag", "text"),
    "serial_number": ("Serial Number", "text"),
    "model": ("Model", "text"),
    "vendor": ("Vendor", "text"),
    "cpu": ("CPU", "text"),
    "imei": ("IMEI", "text"),
    "ram": ("RAM", "integer"),
    "disk_size": ("Disk Size", "integer"),
    "battery_max_capacity": ("Battery Max Capacity", "integer"),
    "type": ("Type", "select"),
    "status": ("Status", "select"),
    "ownership_type": ("Ownership Type", "select"),
    "location": ("Location", "location"),
    "owner": ("Owner", "user"),
    "date_deployed": ("Date Deployed", "datetime"),
}

LABEL_TO_KEY: dict[str, str] = {lbl.lower(): key for key, (lbl, _) in FIELD_SPECS.items()}


def load_dotenv_dict(env_path: Path = ENV_PATH) -> dict[str, str]:
    values: dict[str, str] = {}
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = line.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                values[k.strip()] = v.strip().strip('"').strip("'")
    return values


def get_env_setting(name: str, default: str = "") -> str:
    val = os.environ.get(name, "").strip()
    if val:
        return val
    dotenv = load_dotenv_dict()
    return dotenv.get(name, default).strip()


def load_config() -> dict[str, Any]:
    path = CONFIG_PATH if CONFIG_PATH.exists() else EXAMPLE_CONFIG_PATH
    cfg: dict[str, Any] = {}
    if path.exists():
        cfg = json.loads(path.read_text(encoding="utf-8"))

    defaults = dict(cfg.get("defaults") or {})
    if get_env_setting("JC_DEFAULT_STATUS"):
        defaults["status"] = get_env_setting("JC_DEFAULT_STATUS")
    if get_env_setting("JC_DEFAULT_LOCATION"):
        defaults["location"] = get_env_setting("JC_DEFAULT_LOCATION")
    if get_env_setting("JC_DEFAULT_OWNERSHIP"):
        defaults["ownership_type"] = get_env_setting("JC_DEFAULT_OWNERSHIP")
    cfg["defaults"] = defaults

    dev_prefix = get_env_setting("JC_DEVICE_PREFIX") or cfg.get("device_prefix") or "CORP-"
    cfg["device_prefix"] = dev_prefix

    categories = dict(cfg.get("categories") or {})
    if get_env_setting("JC_DEVICE_PREFIX"):
        for cat_cfg in categories.values():
            if cat_cfg.get("section") == "devices":
                cat_cfg["prefix"] = dev_prefix
    cfg["categories"] = categories
    return cfg


def get_api_key() -> str:
    key = get_env_setting("JUMPCLOUD_API_KEY")
    if not key or key == "your_jumpcloud_api_key_here":
        raise RuntimeError(
            f"JUMPCLOUD_API_KEY is not set. Export it in your environment or configure {ENV_PATH}."
        )
    return key


def jc_request(
    method: str,
    path: str,
    payload: Any = None,
    params: dict[str, Any] | None = None,
    retries: int = 3,
    timeout: float = 25.0,
) -> Any:
    url = path if path.startswith("http") else f"{JC_BASE_URL}{path}"
    if params:
        qs = urllib.parse.urlencode(params)
        url = f"{url}{'&' if '?' in url else '?'}{qs}"

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    headers = {
        "x-api-key": get_api_key(),
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    org_id = get_env_setting("JUMPCLOUD_ORG_ID")
    if org_id:
        headers["x-org-id"] = org_id

    for attempt in range(retries):
        req = urllib.request.Request(url, data=body, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="ignore")
            if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < retries:
                time.sleep(0.7 * (attempt + 1))
                continue
            raise RuntimeError(f"JumpCloud HTTP {exc.code} ({method} {path}): {err_body[:350]}") from exc
        except urllib.error.URLError as exc:
            if attempt + 1 < retries:
                time.sleep(0.7 * (attempt + 1))
                continue
            raise RuntimeError(f"Network error calling JumpCloud ({method} {path}): {exc}") from exc


def fetch_all(path: str, key: str = "results", limit: int = 100) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    skip = 0
    while True:
        res = jc_request("GET", path, params={"limit": limit, "skip": skip})
        batch = res if isinstance(res, list) else (res.get(key) or [])
        out.extend(batch)
        total = res.get("totalCount", len(batch)) if isinstance(res, dict) else len(batch)
        if len(batch) < limit or len(out) >= total:
            break
        skip += limit
    return out


def parse_asset(item: dict[str, Any]) -> dict[str, Any]:
    parsed: dict[str, Any] = {"id": item.get("id"), "jcSystemId": item.get("jcSystemId")}
    for f in item.get("fields", []):
        lbl = f.get("label")
        dt = f.get("dataType")
        if not lbl:
            continue
        if dt == "text":
            val = f.get("text", {}).get("value")
        elif dt == "integer":
            val = f.get("integer", {}).get("value")
        elif dt == "boolean":
            val = f.get("boolean", {}).get("value")
        elif dt == "datetime":
            val = f.get("datetime", {}).get("value")
        elif dt == "date":
            val = f.get("date", {}).get("value")
        elif dt == "reference":
            rv = f.get("reference", {}).get("value")
            if isinstance(rv, dict):
                val = rv.get("name")
                if rv.get("id"):
                    parsed[f"{lbl}_id"] = rv.get("id")
            else:
                val = None
        else:
            val = None
        if val is not None and val != "":
            parsed[lbl] = val
    return parsed


def extract_asset_name(item: dict[str, Any]) -> str:
    for f in item.get("fields", []):
        if f.get("label") == "Name":
            return str(f.get("text", {}).get("value") or "").strip()
    return str(item.get("name") or item.get("displayName") or "").strip()


def serialize_editable_fields(raw_fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for f in raw_fields:
        if not f.get("editable"):
            continue
        fcid, lbl, dt = f.get("fieldConfigId"), f.get("label"), f.get("dataType")
        if dt == "text" and f.get("text", {}).get("value") is not None:
            out.append({"fieldConfigId": fcid, "label": lbl, "dataType": "text", "editable": True, "text": {"value": f["text"]["value"]}})
        elif dt == "integer" and f.get("integer", {}).get("value") is not None:
            out.append({"fieldConfigId": fcid, "label": lbl, "dataType": "integer", "editable": True, "integer": {"value": f["integer"]["value"]}})
        elif dt == "boolean" and f.get("boolean", {}).get("value") is not None:
            out.append({"fieldConfigId": fcid, "label": lbl, "dataType": "boolean", "editable": True, "boolean": {"value": f["boolean"]["value"]}})
        elif dt == "date" and f.get("date", {}).get("value"):
            out.append({"fieldConfigId": fcid, "label": lbl, "dataType": "date", "editable": True, "date": {"value": f["date"]["value"]}})
        elif dt == "datetime" and f.get("datetime", {}).get("value"):
            out.append({"fieldConfigId": fcid, "label": lbl, "dataType": "datetime", "editable": True, "datetime": {"value": f["datetime"]["value"]}})
        elif dt == "price" and f.get("price", {}).get("value") is not None:
            out.append({"fieldConfigId": fcid, "label": lbl, "dataType": "price", "editable": True, "price": f["price"]})
        elif dt == "reference":
            ref = f.get("reference") or {}
            rv = ref.get("value")
            if isinstance(rv, dict) and rv.get("id"):
                out.append({
                    "fieldConfigId": fcid,
                    "label": lbl,
                    "dataType": "reference",
                    "editable": True,
                    "reference": {"type": ref.get("type"), "value": {"id": rv["id"]}},
                })
    return out


class JumpCloudCatalog:
    """
    Caches tenant Field Configuration IDs, Select Options, Locations, Users,
    and existing Assets in memory for fast, idempotent operations.
    """

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or load_config()
        configured = self.config.get("field_ids") or {}
        self.field_ids: dict[str, dict[str, str]] = {
            "devices": dict(configured.get("devices") or {}),
            "accessories": dict(configured.get("accessories") or {}),
        }
        self._discovered_sections: set[str] = set()
        self._field_configs_loaded = False
        self.select_options: dict[str, dict[str, str]] = {}
        self._locations: dict[str, str] | None = None
        self._users: list[dict[str, str]] | None = None
        self.assets_by_name: dict[str, dict[str, dict[str, Any]]] = {"devices": {}, "accessories": {}}

    def _ingest_fields_from_assets(self, section: str, items: list[dict[str, Any]]) -> None:
        target = self.field_ids.setdefault(section, {})
        for item in items:
            for f in item.get("fields", []):
                lbl = str(f.get("label") or "").strip().lower()
                fcid = str(f.get("fieldConfigId") or "").strip()
                key = LABEL_TO_KEY.get(lbl)
                if key and fcid and key not in target:
                    target[key] = fcid

    def _load_field_configurations_endpoint(self) -> None:
        if self._field_configs_loaded:
            return
        self._field_configs_loaded = True
        try:
            configs = fetch_all("/api/v2/asset-management/field-configurations", limit=100)
        except Exception:
            return

        for fc in configs:
            fcid = str(fc.get("id") or fc.get("fieldConfigId") or "").strip()
            lbl = str(fc.get("label") or fc.get("name") or "").strip().lower()
            key = LABEL_TO_KEY.get(lbl)
            if not fcid or not key:
                continue

            raw_scope = json.dumps(
                {
                    "assetType": fc.get("assetType"),
                    "assetTypes": fc.get("assetTypes"),
                    "entityType": fc.get("entityType"),
                    "section": fc.get("section"),
                    "scope": fc.get("scope"),
                }
            ).lower()

            applies_dev = "device" in raw_scope
            applies_acc = "accessor" in raw_scope
            is_common = key in ("name", "tag") or "common" in raw_scope or (not applies_dev and not applies_acc)

            if applies_dev or is_common:
                self.field_ids["devices"].setdefault(key, fcid)
            if applies_acc or is_common:
                self.field_ids["accessories"].setdefault(key, fcid)

    def ensure_field_ids(self, section: str) -> dict[str, str]:
        if section not in self._discovered_sections:
            self._load_field_configurations_endpoint()
            # Also inspect existing assets in this section if any field IDs are still unknown
            missing = [k for k in ("name", "tag", "type", "status", "serial_number", "model") if k not in self.field_ids[section]]
            if missing:
                try:
                    sample = jc_request("GET", f"/api/v2/asset-management/{section}", params={"limit": 25, "skip": 0})
                    items = sample if isinstance(sample, list) else (sample.get("results") or [])
                    self._ingest_fields_from_assets(section, items)
                except Exception:
                    pass
            self._discovered_sections.add(section)
        return self.field_ids[section]

    def preload_section_assets(self, section: str) -> dict[str, dict[str, Any]]:
        items = fetch_all(f"/api/v2/asset-management/{section}")
        self._ingest_fields_from_assets(section, items)
        self._discovered_sections.add(section)
        by_name: dict[str, dict[str, Any]] = {}
        for item in items:
            nm = extract_asset_name(item)
            if nm:
                by_name[nm.upper()] = item
        self.assets_by_name[section] = by_name
        return by_name

    @property
    def locations(self) -> dict[str, str]:
        if self._locations is None:
            locs: dict[str, str] = {}
            for loc in fetch_all("/api/v2/asset-management/locations"):
                lid = str(loc.get("id") or "")
                for f in loc.get("fields", []):
                    if f.get("label") == "Name":
                        lname = str(f.get("text", {}).get("value") or "").strip()
                        if lname and lid:
                            locs[lname.lower()] = lid
            self._locations = locs
        return self._locations

    @property
    def users(self) -> list[dict[str, str]]:
        if self._users is None:
            parsed: list[dict[str, str]] = []
            for u in fetch_all("/api/systemusers"):
                uid = str(u.get("id") or u.get("_id") or "")
                full = f"{u.get('firstname') or ''} {u.get('lastname') or ''}".strip()
                parsed.append({
                    "id": uid,
                    "email": str(u.get("email") or "").strip().lower(),
                    "username": str(u.get("username") or "").strip().lower(),
                    "displayname": str(u.get("displayname") or "").strip().lower(),
                    "fullname": full.lower(),
                })
            self._users = parsed
        return self._users

    def resolve_select_option(self, fcid: str, value: str, field_label: str) -> str:
        if fcid not in self.select_options:
            opts = fetch_all(f"/api/v2/asset-management/field-configurations/{fcid}/select-options", limit=100)
            self.select_options[fcid] = {
                str(o.get("value") or "").strip().lower(): str(o.get("id") or "").strip()
                for o in opts
                if o.get("value") and o.get("id")
            }
        options_map = self.select_options.get(fcid, {})
        oid = options_map.get(value.strip().lower())
        if not oid:
            available = ", ".join(sorted(options_map.keys()))
            raise ValueError(f"Invalid option '{value}' for '{field_label}'. Allowed values: {available}")
        return oid

    def resolve_location(self, location_name: str) -> str:
        lid = self.locations.get(location_name.strip().lower())
        if not lid:
            available = ", ".join(sorted(self.locations.keys())) or "(none)"
            raise ValueError(f"Location '{location_name}' not found in JumpCloud. Available: {available}")
        return lid

    def resolve_user(self, query: str) -> str:
        q = query.strip().lower()
        for u in self.users:
            if q in (u["id"].lower(), u["email"], u["username"], u["displayname"], u["fullname"]):
                return u["id"]
        partial = [
            u for u in self.users
            if q in u["email"] or q in u["fullname"] or q in u["displayname"] or q in u["username"]
        ]
        if len(partial) == 1:
            return partial[0]["id"]
        if len(partial) > 1:
            matches = [f"{u['fullname']} ({u['email']})" for u in partial[:5]]
            raise ValueError(f"Ambiguous user '{query}' ({len(partial)} matches): {matches}")
        raise ValueError(f"User '{query}' not found in JumpCloud.")

    def build_field_entries(self, section: str, updates: dict[str, Any]) -> tuple[list[dict[str, Any]], set[str]]:
        fmap = self.ensure_field_ids(section)
        entries: list[dict[str, Any]] = []
        cleared_ids: set[str] = set()

        for k, raw_v in updates.items():
            if k not in FIELD_SPECS:
                continue
            fcid = fmap.get(k)
            if not fcid:
                if raw_v is None or (isinstance(raw_v, str) and raw_v.strip() == ""):
                    continue
                raise RuntimeError(
                    f"Could not auto-discover JumpCloud fieldConfigId for '{k}' in section '{section}'. "
                    f"Create at least one sample asset in JumpCloud UI or specify 'field_ids.{section}.{k}' in config.json."
                )

            lbl, kind = FIELD_SPECS[k]
            if raw_v is None or (isinstance(raw_v, str) and raw_v.strip() == ""):
                cleared_ids.add(fcid)
                continue

            if kind == "text":
                entries.append({"fieldConfigId": fcid, "label": lbl, "dataType": "text", "editable": True, "text": {"value": str(raw_v).strip()}})
            elif kind == "integer":
                entries.append({"fieldConfigId": fcid, "label": lbl, "dataType": "integer", "editable": True, "integer": {"value": int(raw_v)}})
            elif kind == "datetime":
                v_str = str(raw_v).strip()
                if "T" not in v_str:
                    v_str = f"{v_str}T12:00:00.000Z"
                entries.append({"fieldConfigId": fcid, "label": lbl, "dataType": "datetime", "editable": True, "datetime": {"value": v_str}})
            elif kind == "select":
                oid = self.resolve_select_option(fcid, str(raw_v), lbl)
                entries.append({"fieldConfigId": fcid, "label": lbl, "dataType": "reference", "editable": True, "reference": {"type": "REFERENCE_TYPE_SELECT", "value": {"id": oid}}})
            elif kind == "location":
                lid = self.resolve_location(str(raw_v))
                entries.append({"fieldConfigId": fcid, "label": lbl, "dataType": "reference", "editable": True, "reference": {"type": "REFERENCE_TYPE_LOCATION", "value": {"id": lid}}})
            elif kind == "user":
                uid = self.resolve_user(str(raw_v))
                entries.append({"fieldConfigId": fcid, "label": lbl, "dataType": "reference", "editable": True, "reference": {"type": "REFERENCE_TYPE_USER", "value": {"id": uid}}})

        return entries, cleared_ids


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
