# JumpCloud Asset Toolkit (MCP Server + AI Label Importer)

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#why-zero-dependencies)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> 🇧🇷 **[Leia em Português (README.pt-BR.md)](README.pt-BR.md)**

A **zero-dependency** Python toolkit for **JumpCloud Asset Management** (`devices` & `accessories`). Built to eliminate manual data entry in IT Operations:

1. **Photo-to-JumpCloud Importer (`import_assets.py` + AI Skill):** Snap a single photo of 5–10 hardware box labels (laptops, monitors, phones with IMEI, docks, YubiKeys), let any multimodal AI agent extract the serials/models, and bulk-upsert everything straight into JumpCloud via `x-api-key` in ~2 seconds. No browser automation or typing required.
2. **JumpCloud Asset Management MCP Server (`mcp_server.py`):** Plug-and-play Model Context Protocol (MCP) server over `stdio` for Claude Desktop, Cursor, Windsurf, VS Code, and Antigravity. Query, create, update, and cross-reference **Assets**, **Managed Systems**, **Users**, and **Locations** from natural language.

---

## Key Features

- **Zero External Dependencies:** Pure Python 3.10+ standard library (`urllib`, `json`, `argparse`). No `pip install` bloat, no broken virtualenvs, easy security review.
- **Auto-Discovery of Tenant Field IDs:** JumpCloud's Asset Management v2 API uses tenant-specific `fieldConfigId`s. This toolkit discovers your org's IDs automatically via the API (and supports explicit overrides in `config.json`).
- **Safe Partial Updates (`PUT` Merge):** JumpCloud's `PUT /api/v2/asset-management/{section}/{id}` replaces the editable fields array. Both the CLI importer and MCP server automatically read existing editable fields and merge updates so you never accidentally wipe an asset's existing metadata.
- **Idempotent Upserts & Smart Naming:**
  - Automatically applies category prefixes (`CORP-`, `MNT-`, `DCK-`, `HUB-`, `YBK`, etc. — 100% customizable in `config.json`).
  - Zero-pads YubiKey serials to 8 digits (`YBK01234567`).
  - Supports sequential numbering (`CHG-001`, `HUB-002`) for non-serialized accessories like chargers and adapters.
- **MSP / Multi-Tenant Ready:** Supports optional `JUMPCLOUD_ORG_ID` (`x-org-id` header).

---

## Quick Start

### 1. Clone & Configure

```bash
git clone https://github.com/nicolaszambel/jumpcloud-asset-toolkit.git
cd jumpcloud-asset-toolkit

cp .env.example .env
cp config.example.json config.json
```

Edit `.env` and add your JumpCloud Admin API Key:

```ini
JUMPCLOUD_API_KEY=your_jumpcloud_api_key_here
# Optional:
# JUMPCLOUD_ORG_ID=your_org_id_for_msp
```

Customize your naming prefixes and default location/status in `config.json` (optional).

### 2. Test Locally (Dry Run — No API Key Required)

```bash
python import_assets.py --file examples/sample_batch.json --dry-run
```

### 3. Bulk Upsert Assets via CLI

```bash
python import_assets.py --file examples/sample_batch.json
```

Or pass inline JSON directly:

```bash
python import_assets.py --json '[{"category":"Monitor","model":"Dell U2723QE","serial_number":"CN0X123456"}]'
```

---

## AI Vision Label Workflow (Photo -> JumpCloud)

If you use an AI coding/ops assistant that supports **Skills** (such as Antigravity, Claude Code, or Cursor):

1. Copy [`skills/register-labels/SKILL.md`](skills/register-labels/SKILL.md) into your agent's skills folder (and adjust the path to `import_assets.py` if needed).
2. Drop a photo of one or multiple hardware boxes/stickers into the chat.
3. The agent extracts every `serial_number`, `model`, `category`, and `imei` (for phones), runs `import_assets.py`, and returns a clean summary table of created/updated JumpCloud assets.

---

## MCP Server Setup (`mcp_server.py`)

Add `mcp_server.py` to your MCP client configuration (`claude_desktop_config.json`, `mcp_config.json`, `.cursor/mcp.json`, etc.):

```json
{
  "mcpServers": {
    "jumpcloud": {
      "command": "python",
      "args": ["/absolute/path/to/jumpcloud-asset-toolkit/mcp_server.py"],
      "env": {
        "JUMPCLOUD_API_KEY": "your_jumpcloud_api_key_here"
      }
    }
  }
}
```

### Available MCP Tools

| Tool | Description |
| :--- | :--- |
| `jc_search_assets` | Search `devices` or `accessories` by serial, name, model, owner, status, or type. |
| `jc_create_asset` | Create a new Device or Accessory with automatic select/location/user reference resolution. |
| `jc_update_asset` | Safely update specific fields on an asset (or pass `""` to clear `owner` / `location`). |
| `jc_delete_asset` | Delete an asset record by ID. |
| `jc_list_users` | Search JumpCloud `systemusers` (name, email, username, department, suspended state). |
| `jc_list_systems` | Search managed JumpCloud agent `systems` (hostname, serialNumber, OS, lastContact). |
| `jc_list_locations` | List all Locations configured in JumpCloud Asset Management. |

### Example Prompts with MCP Enabled

- *"Check if any suspended JumpCloud users still own active laptops in Asset Management."*
- *"Compare managed macOS systems in JumpCloud Systems against Asset Management devices and list any missing serial numbers."*
- *"Assign monitor MNT-CN0X123456 to jane.doe@example.com and set its status to In Use."*

---

## Troubleshooting

- **`Could not auto-discover JumpCloud fieldConfigId`:** If your JumpCloud Asset Management tenant is completely empty (0 devices and 0 accessories) and your API role restricts `field-configurations`, create a single dummy Device and Accessory once in the JumpCloud Admin Console, then run `python import_assets.py --discover-fields` to inspect or pin them in `config.json`.

---

## License

Released under the [MIT License](LICENSE).
