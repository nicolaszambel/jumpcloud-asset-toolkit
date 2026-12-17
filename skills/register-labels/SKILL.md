---
name: register-labels
description: Extracts serial numbers, models, and IMEIs from photos of hardware box labels (laptops, monitors, phones, docks, USB-C hubs, headsets, keyboards, mice, YubiKeys) and registers/updates them directly in JumpCloud Asset Management via API.
---

# Hardware Label Registration for JumpCloud (`/register-labels`)

When the user sends one or more photos of hardware box labels or asset stickers:

## 1. Extract Hardware Data Immediately
Inspect every visible label in the attached image(s) and build a JSON array where each item contains:
- `serial_number`: Exact Serial Number / Service Tag (skip items whose S/N is completely illegible and notify the user afterward).
  - **Non-serialized accessories:** When an item has no manufacturer serial number (e.g., power adapters, generic USB-C hubs, or headsets without S/N), set `"sequential": 1` (or `2`, `3`...). The importer generates `Name` and `Tag` using `<PREFIX>-001` and leaves `Serial Number` blank.
- `model`: Commercial model name (e.g., `"ThinkPad T14 Gen 5"`, `"Dell P2422H"`, `"YubiKey 5C NFC"`).
- `category`: One of:
  - `"Laptop"` / `"Desktop"` / `"Tablet"`
  - `"Mobile"` (if an IMEI barcode/number is visible on the box label, also include `"imei": "<15_digits>"`)
  - `"Monitor"`
  - `"Dock Station"` / `"Hub"` / `"Charger"`
  - `"Headset"` / `"Keyboard"` / `"Mouse"` / `"Webcam"`
  - `"YubiKey"`
  - `"Other"`
- Optional fields (include **only** when specified by the user):
  - `owner`: JumpCloud user email, username, or full name.
  - `status`: Lifecycle status (defaults to `config.json` / `"Ready"`).
  - `location`: JumpCloud Location name.
  - `ownership_type`: `"Company Owned"` or `"BYOD"`.
  - `old_name`: Existing asset name when performing an asset rename.

## 2. Upsert via JumpCloud API
1. Save the extracted JSON array to `batch.json` in the `jumpcloud-asset-toolkit` directory.
2. Run:
   ```bash
   python import_assets.py --file batch.json
   ```
3. Display a concise markdown summary table of the processed assets (`Name`, `Type`, `Model`, `Serial Number`, `Status`, `Action`).
