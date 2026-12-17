"""
JumpCloud Asset Management MCP Server (Stdio JSON-RPC 2.0).

Zero external dependencies (Python 3.10+ standard library only).
Compatible with Claude Desktop, Cursor, Windsurf, VS Code, Antigravity, and any MCP client.
"""

from __future__ import annotations

import json
import sys
from typing import Any

from jc_client import (
    JumpCloudCatalog,
    fetch_all,
    jc_request,
    parse_asset,
    serialize_editable_fields,
    utc_now_iso,
)

TOOLS: list[dict[str, Any]] = [
    {
        "name": "jc_search_assets",
        "description": "List or search JumpCloud Asset Management records (devices or accessories) by free-text query (name, serial number, model, owner, status, or type).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "enum": ["devices", "accessories"],
                    "description": "Asset Management section to query.",
                },
                "query": {
                    "type": "string",
                    "description": "Optional case-insensitive filter (serial, asset name, model, owner, type, or status).",
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of matched records to return (default: 50).",
                },
            },
            "required": ["section"],
        },
    },
    {
        "name": "jc_create_asset",
        "description": "Create a new Device or Accessory in JumpCloud Asset Management.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "section": {"type": "string", "enum": ["devices", "accessories"]},
                "name": {"type": "string", "description": "Asset identifier (e.g., CORP-ABC1234, MNT-XYZ987)."},
                "tag": {"type": "string", "description": "Asset tag (defaults to name if omitted)."},
                "type": {
                    "type": "string",
                    "description": "JumpCloud asset type (e.g., Laptop, Desktop, Mobile, Monitor, Cable & Adapter, Headphone, Yubikey, Keyboard, Mouse, Webcam, Other).",
                },
                "status": {"type": "string", "description": "Lifecycle status (e.g., Ready, In Use, Repair, Maintenance)."},
                "ownership_type": {"type": "string", "description": "Ownership Type (e.g., Company Owned, BYOD)."},
                "location": {"type": "string", "description": "Optional JumpCloud Location name (e.g., Main Office, IT Storage)."},
                "owner": {"type": "string", "description": "Optional JumpCloud user email, username, or full name."},
                "serial_number": {"type": "string"},
                "model": {"type": "string"},
                "vendor": {"type": "string"},
                "cpu": {"type": "string"},
                "ram": {"type": "integer", "description": "RAM in MB (e.g., 16384)."},
                "disk_size": {"type": "integer", "description": "Disk capacity in MB (e.g., 524288)."},
                "imei": {"type": "string"},
            },
            "required": ["section", "name", "type"],
        },
    },
    {
        "name": "jc_update_asset",
        "description": "Partially update an existing JumpCloud Asset Management record while preserving untouched fields. Pass an empty string '' to clear an optional field (such as owner or location).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "section": {"type": "string", "enum": ["devices", "accessories"]},
                "asset_id": {"type": "string", "description": "JumpCloud Asset ID."},
                "updates": {
                    "type": "object",
                    "description": "Fields to update: name, tag, serial_number, type, status, ownership_type, location, owner, model, vendor, cpu, ram, disk_size, imei.",
                },
            },
            "required": ["section", "asset_id", "updates"],
        },
    },
    {
        "name": "jc_delete_asset",
        "description": "Delete an asset from JumpCloud Asset Management by ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "section": {"type": "string", "enum": ["devices", "accessories"]},
                "asset_id": {"type": "string"},
            },
            "required": ["section", "asset_id"],
        },
    },
    {
        "name": "jc_list_users",
        "description": "List or search JumpCloud users (systemusers) by name, email, username, department, or state.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional search filter."},
            },
        },
    },
    {
        "name": "jc_list_systems",
        "description": "List managed machines with the JumpCloud Agent installed (systems).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional filter by hostname, displayName, serialNumber, or OS."},
            },
        },
    },
    {
        "name": "jc_list_locations",
        "description": "List all Locations configured in JumpCloud Asset Management.",
        "inputSchema": {"type": "object", "properties": {}},
    },
]

_CATALOG = JumpCloudCatalog()


def handle_tool_call(name: str, args: dict[str, Any]) -> Any:
    if name == "jc_search_assets":
        sec = args["section"]
        q = str(args.get("query") or "").strip().lower()
        lim = int(args.get("limit") or 50)
        raw_items = fetch_all(f"/api/v2/asset-management/{sec}")
        _CATALOG._ingest_fields_from_assets(sec, raw_items)
        items = [parse_asset(x) for x in raw_items]
        if q:
            items = [it for it in items if q in json.dumps(it, ensure_ascii=False).lower()]
        return {"total_matched": len(items), "results": items[:lim]}

    if name == "jc_create_asset":
        sec = args["section"]
        _CATALOG._locations = None
        _CATALOG._users = None
        payload_dict = dict(args)
        payload_dict.pop("section", None)
        payload_dict.setdefault("tag", payload_dict["name"])
        payload_dict.setdefault("status", _CATALOG.config.get("defaults", {}).get("status") or "Ready")
        payload_dict.setdefault("date_deployed", utc_now_iso())
        fields, _ = _CATALOG.build_field_entries(sec, payload_dict)
        res = jc_request("POST", f"/api/v2/asset-management/{sec}", payload={"fields": fields})
        asset = res.get("asset") if isinstance(res, dict) and "asset" in res else res
        return parse_asset(asset)

    if name == "jc_update_asset":
        sec = args["section"]
        aid = args["asset_id"]
        updates = args.get("updates") or {}
        _CATALOG._locations = None
        _CATALOG._users = None
        cur = jc_request("GET", f"/api/v2/asset-management/{sec}/{aid}")
        asset_cur = cur.get("asset") if isinstance(cur, dict) and "asset" in cur else cur
        _CATALOG._ingest_fields_from_assets(sec, [asset_cur])
        base_fields = serialize_editable_fields(asset_cur.get("fields", []))
        new_entries, cleared_ids = _CATALOG.build_field_entries(sec, updates)
        replace_ids = {f["fieldConfigId"] for f in new_entries} | cleared_ids
        merged = [f for f in base_fields if f["fieldConfigId"] not in replace_ids] + new_entries
        res = jc_request("PUT", f"/api/v2/asset-management/{sec}/{aid}", payload={"fields": merged})
        asset_after = res.get("asset") if isinstance(res, dict) and "asset" in res else res
        return parse_asset(asset_after)

    if name == "jc_delete_asset":
        sec = args["section"]
        aid = args["asset_id"]
        jc_request("DELETE", f"/api/v2/asset-management/{sec}/{aid}")
        return {"deleted": True, "section": sec, "asset_id": aid}

    if name == "jc_list_users":
        q = str(args.get("query") or "").strip().lower()
        users = fetch_all("/api/systemusers")
        slim = [
            {
                "id": u.get("id") or u.get("_id"),
                "name": f"{u.get('firstname') or ''} {u.get('lastname') or ''}".strip(),
                "displayname": u.get("displayname"),
                "email": u.get("email"),
                "username": u.get("username"),
                "state": u.get("state"),
                "suspended": u.get("suspended"),
                "department": u.get("department"),
                "jobTitle": u.get("jobTitle"),
            }
            for u in users
        ]
        if q:
            slim = [u for u in slim if q in json.dumps(u, ensure_ascii=False).lower()]
        return {"count": len(slim), "users": slim}

    if name == "jc_list_systems":
        q = str(args.get("query") or "").strip().lower()
        systems = fetch_all("/api/systems")
        slim = [
            {
                "id": s.get("id") or s.get("_id"),
                "displayName": s.get("displayName"),
                "hostname": s.get("hostname"),
                "serialNumber": s.get("serialNumber"),
                "os": s.get("os"),
                "version": s.get("version"),
                "arch": s.get("arch"),
                "active": s.get("active"),
                "lastContact": s.get("lastContact"),
                "primarySystemUserId": (s.get("primarySystemUser") or {}).get("id"),
            }
            for s in systems
        ]
        if q:
            slim = [s for s in slim if q in json.dumps(s, ensure_ascii=False).lower()]
        return {"count": len(slim), "systems": slim}

    if name == "jc_list_locations":
        locs = [parse_asset(x) for x in fetch_all("/api/v2/asset-management/locations")]
        return {"count": len(locs), "locations": locs}

    raise ValueError(f"Unknown tool: {name}")


def main() -> int:
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")

    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue

        req_id = msg.get("id")
        method = msg.get("method", "")
        params = msg.get("params") or {}

        if req_id is None:
            continue

        try:
            if method == "initialize":
                result = {
                    "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "jumpcloud-asset-mcp", "version": "1.0.0"},
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": TOOLS}
            elif method == "tools/call":
                t_name = params.get("name", "")
                t_args = params.get("arguments") or {}
                try:
                    out = handle_tool_call(t_name, t_args)
                    result = {
                        "content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=2)}],
                        "isError": False,
                    }
                except Exception as exc:
                    result = {
                        "content": [{"type": "text", "text": f"Error: {exc}"}],
                        "isError": True,
                    }
            else:
                resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
                sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
                sys.stdout.flush()
                continue

            resp = {"jsonrpc": "2.0", "id": req_id, "result": result}
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32603, "message": str(exc)}}
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
