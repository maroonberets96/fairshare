# FairShare

A Windows desktop service charge calculator for housing providers. Import supplier bills and PDF invoices, classify and review communal costs by scheme and block, apply per-heading uplifts and management fees, and export formula-driven Excel schedules alongside OmniLedger upload files.

Built with Python (`pywebview` + Microsoft Edge WebView2) and vanilla HTML/CSS/JS. Everything runs locally with automatic daily backups.

## Features

- **Traceable Scheme Calculations** — Works out weekly, monthly, and yearly service charges per home for every estate and block, with expandable drill-down to the exact bills behind each cost heading.
- **Accountants' Report & PDF Invoice Import** — Imports Excel service charge reports with duplicate detection, and extracts supplier, date, invoice number, and total from PDF invoices (saving a local copy in `data\invoices\`).
- **Needs-Review Queue & Bulk Actions** — Automatically routes bills into schemes and cost headings using configurable keyword rules, while holding ambiguous items (repairs, single-flat items, large costs, or alternate addresses) in a review queue until approved.
- **Flexible Cost Treatments** — Supports *Recurring* (annualised from the cost period), *Covers its own period* (e.g. quarterly bills annualised by covered months), *One-off*, *Spread over several years*, and *Fixed yearly cost* (e.g. annual fire risk assessments or depreciation).
- **Multi-Block Estates** — Split bills across all blocks on an estate by home count, or allocate meter-specific bills to a single block.
- **Formula-Driven Excel Export** — Exports a formatted `.xlsx` workbook with an Overview sheet, one live-formula calculation sheet per block (plus backing bills), and a filterable full Bills ledger.
- **OmniLedger Import & Upload Export** — Imports current service charges and charge slots from OmniLedger exports, flags homes whose current charge differs from their block, and generates Rent Changes Template G2 `.xlsx` upload files (skipping blocks with no included bills so charges are never zeroed by mistake).

## How Charges Are Calculated

For each cost heading in a block:

```text
weekly charge per home = (yearly cost / homes sharing it) × (1 + uplift %) / charging weeks
```

- **Management charge** = `management % × sum of service cost headings`
- **Monthly** = `weekly × charging weeks / 12`
- **Yearly** = `weekly × charging weeks`

## Project Structure

```text
fairshare/
├── requirements.txt       # Python dependencies
├── README.md
└── source/
    ├── fairshare.py       # Desktop window, single-instance lock, and pywebview API
    ├── sc_store.py        # Storage, keyword classifier, calculation engine, Excel/Omni export
    ├── seed_data.py       # Demo dataset generator & initial workbook seeder
    ├── build_exe.bat      # PyInstaller build script for FairShare.exe
    └── ui/
        ├── index.html     # Overview, scheme detail, bills review, settings, and edit drawer
        ├── app.css        # Light and dark theme styles
        ├── app.js         # UI controller and live calculation preview
        ├── icon.ico       # Application icon
        └── logo-dark.png  # Application logo
```

## Quick Start (Running from Source)

Requires Python 3.10+ on Windows 10/11 (with Microsoft Edge WebView2 runtime, pre-installed on Windows 11).

```powershell
pip install -r requirements.txt
python source\seed_data.py --demo
python source\fairshare.py
```

`seed_data.py --demo` creates a fictional sample portfolio so you can explore the app immediately. You can also seed from your own spreadsheets with `python source\seed_data.py --rent <rent_schedule.xlsx> --report <report.xlsx>`.

## Building the `.exe`

Close any running instance of FairShare, then run:

```powershell
source\build_exe.bat
```

This creates `FairShare.exe` in the repository root using PyInstaller.

## Data Storage

All runtime files live locally next to the executable (or in the repository root when running from source) and are excluded from Git:

- `data\schemes.json` — Estates, blocks, unit counts, current charges, and address aliases
- `data\bills.csv` — Every bill and its classification/review decision
- `data\settings.json` — Cost period, charging weeks, management %, uplift %, keyword rules, and OmniLedger charge-type settings (`omni_sc_types`, `omni_ignore`)
- `data\invoices\` — Copies of attached PDF invoices
- `backups\` — Automatic daily copies of data files (retained for 60 days)
- `exports\` — Generated Excel schedules and OmniLedger upload workbooks

---

Designed & built by [Yafa Studio](https://yafastudio.com)
