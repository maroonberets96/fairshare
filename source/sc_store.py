r"""
FairShare - data layer and calculation engine.

Data lives next to the app in data\:
  schemes.json   estates, blocks (charging groups), unit counts, current charges, address aliases
  bills.csv      every bill / invoice, with the scheme, heading and treatment chosen for it
  settings.json  headings + uplift %, management %, weeks per year, cost period, keyword rules
  invoices\      copies of PDF invoices added through the app
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
import shutil
import sys
import uuid
from pathlib import Path
from typing import Any


def _app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


APP_ROOT = _app_root()
DATA_DIR = APP_ROOT / "data"
INVOICE_DIR = DATA_DIR / "invoices"
BACKUP_DIR = APP_ROOT / "backups"
EXPORT_DIR = APP_ROOT / "exports"
SCHEMES_FILE = DATA_DIR / "schemes.json"
BILLS_FILE = DATA_DIR / "bills.csv"
SETTINGS_FILE = DATA_DIR / "settings.json"

BILL_FIELDS = [
    "id", "date", "bill_no", "supplier", "address", "description", "amount",
    "estate_id", "block_id", "heading", "status", "cost_type", "spread_years", "covers_months",
    "reason", "notes", "source", "invoice_file", "added",
]
STATUSES = {"include": "Included", "review": "Needs review", "exclude": "Excluded"}
COST_TYPES = {
    "recurring": "Recurring (annualised to 12 months)",
    "period_bill": "Covers its own period (annualised by that period)",
    "one_off": "One-off (counted once)",
    "spread": "Spread over several years",
    "fixed_annual": "Fixed yearly cost (always included)",
}

DEFAULT_HEADINGS = [
    {"name": "Communal Electricity", "uplift": 10.0},
    {"name": "Communal Gas & Heating", "uplift": 10.0},
    {"name": "Communal Water", "uplift": 7.0},
    {"name": "Communal Cleaning", "uplift": 7.0},
    {"name": "Bulk Rubbish & One-off Clearance", "uplift": 7.0},
    {"name": "Bin Hire & Waste Services", "uplift": 7.0},
    {"name": "Grounds & Garden Maintenance", "uplift": 7.0},
    {"name": "Pest Control", "uplift": 7.0},
    {"name": "Fire Safety (Alarms, Extinguishers, Lighting)", "uplift": 7.0},
    {"name": "Lift Maintenance", "uplift": 7.0},
    {"name": "Door Entry, Gates & Fobs", "uplift": 7.0},
    {"name": "CCTV & Security", "uplift": 7.0},
    {"name": "Drains & Guttering", "uplift": 7.0},
    {"name": "Communal Repairs & Maintenance", "uplift": 7.0},
    {"name": "Furniture & White Goods", "uplift": 7.0},
    {"name": "Council Tax", "uplift": 5.0},
    {"name": "Depreciation of Common Parts", "uplift": 0.0},
]

# keyword rules: (regex on "supplier | description", heading, status, cost_type, reason)
DEFAULT_RULES = [
    [r"\bcp12\b|gas safety cert", "", "exclude", "", "Gas safety certificate for a home (not a communal cost)"],
    [r"debt collection", "", "exclude", "", "Debt collection (not a service charge cost)"],
    [r"council tax", "Council Tax", "include", "recurring", ""],
    [r"electricity bill|electric(ity)? bill|corona energy|edf energy.*electric", "Communal Electricity", "include", "recurring", ""],
    [r"gas bill", "Communal Gas & Heating", "include", "recurring", ""],
    [r"water bill|castle water|thames water", "Communal Water", "include", "recurring", ""],
    [r"lift maintenance|lift service", "Lift Maintenance", "include", "recurring", ""],
    [r"\blift\b", "Lift Maintenance", "review", "one_off", "Lift repair: decide whether to spread over several years"],
    [r"clean", "Communal Cleaning", "include", "recurring", ""],
    [r"bulk|rubbish|clearance|clear .*tip|waste removal", "Bulk Rubbish & One-off Clearance", "include", "recurring", ""],
    [r"bin hire|dustbin|bins\b", "Bin Hire & Waste Services", "include", "recurring", ""],
    [r"pest|bait|\bants?\b|wasps?|rodent|mice|rats?\b|bed ?bugs", "Pest Control", "include", "recurring", ""],
    [r"fire|extinguisher|smoke|emergency light|\bfra\b", "Fire Safety (Alarms, Extinguishers, Lighting)", "include", "recurring", ""],
    [r"intercom|door entry|\bfobs?\b|access control|\bgates?\b|front door|\breader\b", "Door Entry, Gates & Fobs", "include", "recurring", ""],
    [r"cctv|security (services|guard|patrol)", "CCTV & Security", "include", "recurring", ""],
    [r"garden|grounds|grass|hedge|tree", "Grounds & Garden Maintenance", "include", "recurring", ""],
    [r"drain|gutter", "Drains & Guttering", "review", "one_off", "Check this is a communal drain, not one home"],
    [r"cooker|fridge|freezer|washing machine|dryer|microwave|kettle|furniture|mattress|bed\b", "Furniture & White Goods", "review", "one_off", "Check this is a shared item (hostel kitchen etc.)"],
    [r".", "Communal Repairs & Maintenance", "review", "one_off", "Repair: check it is to communal parts, not inside a home"],
]


def today_iso() -> str:
    return dt.date.today().isoformat()


def norm(s: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def to_float(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, ""):
            return default
        return float(str(v).replace("£", "").replace(",", "").strip())
    except ValueError:
        return default


def parse_date(v: Any) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    s = str(v or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d.%m.%Y", "%d %B %Y", "%d %b %Y"):
        try:
            return dt.datetime.strptime(s[:20].strip(), fmt).date()
        except ValueError:
            continue
    return None


def months_between(a: dt.date, b: dt.date) -> float:
    """Length of the inclusive period a..b in months (1 Apr - 31 Jan = 10)."""
    m = (b.year - a.year) * 12 + (b.month - a.month)
    start_frac = (a.day - 1) / 30.4375
    end_next = b + dt.timedelta(days=1)
    m = (end_next.year - a.year) * 12 + (end_next.month - a.month) + (end_next.day - 1) / 30.4375 - start_frac
    return max(m, 0.01)


class Store:
    def __init__(self) -> None:
        for d in (DATA_DIR, INVOICE_DIR, BACKUP_DIR, EXPORT_DIR):
            d.mkdir(parents=True, exist_ok=True)
        self.settings = self._load_json(SETTINGS_FILE, {})
        self._apply_setting_defaults()
        self.schemes = self._load_json(SCHEMES_FILE, {"estates": []})
        self.bills = self._load_bills()
        self._daily_backup()

    # ------------------------------------------------------------------ io
    @staticmethod
    def _load_json(path: Path, default: Any) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    @staticmethod
    def _save_json(path: Path, data: Any) -> None:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)

    def _apply_setting_defaults(self) -> None:
        s = self.settings
        s.setdefault("headings", DEFAULT_HEADINGS)
        s.setdefault("rules", DEFAULT_RULES)
        s.setdefault("management_pct", 12.5)
        s.setdefault("weeks_per_year", 52)
        s.setdefault("period_from", "2025-04-01")
        s.setdefault("period_to", "2026-01-31")
        s.setdefault("charge_year", "2027-28")
        s.setdefault("theme", "system")
        # Default OmniLedger charge element codes treated as service charges
        s.setdefault("omni_sc_types", ["7", "9", "2"])
        # Optional property key prefixes to skip in OmniLedger import warnings
        s.setdefault("omni_ignore", ["POB"])
        s.setdefault("effective_date", self.default_effective_date(s["charge_year"]))

    @staticmethod
    def default_effective_date(charge_year: str) -> str:
        """First Monday in April of the charge year (rent weeks start on a Monday)."""
        m = re.match(r"(\d{4})", str(charge_year))
        d = dt.date(int(m.group(1)) if m else dt.date.today().year, 4, 1)
        return (d + dt.timedelta(days=(7 - d.weekday()) % 7)).isoformat()

    def _load_bills(self) -> list[dict[str, Any]]:
        if not BILLS_FILE.exists():
            return []
        with BILLS_FILE.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            for k in BILL_FIELDS:
                r.setdefault(k, "")
            r["amount"] = to_float(r["amount"])
        return rows

    def _save_bills(self) -> None:
        tmp = BILLS_FILE.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=BILL_FIELDS, extrasaction="ignore")
            w.writeheader()
            for r in self.bills:
                w.writerow({**r, "amount": f"{to_float(r['amount']):.2f}"})
        tmp.replace(BILLS_FILE)

    def _daily_backup(self) -> None:
        if not BILLS_FILE.exists():
            return
        stamp = today_iso()
        for src in (BILLS_FILE, SCHEMES_FILE, SETTINGS_FILE):
            if src.exists():
                dst = BACKUP_DIR / f"{src.stem}_{stamp}{src.suffix}"
                if not dst.exists():
                    shutil.copy2(src, dst)
        cutoff = dt.date.today() - dt.timedelta(days=60)
        for f in BACKUP_DIR.glob("*_????-??-??.*"):
            d = parse_date(f.stem[-10:])
            if d and d < cutoff:
                f.unlink(missing_ok=True)

    # ------------------------------------------------------------ settings
    def save_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        for k in ("headings", "rules", "management_pct", "weeks_per_year", "period_from",
                  "period_to", "charge_year", "theme", "effective_date", "omni_sc_types", "omni_ignore"):
            if k in patch:
                self.settings[k] = patch[k]
        self._save_json(SETTINGS_FILE, self.settings)
        return self.settings

    def save_schemes(self, estates: list[dict[str, Any]]) -> None:
        self.schemes["estates"] = estates
        self._save_json(SCHEMES_FILE, self.schemes)

    def update_block(self, block_id: str, patch: dict[str, Any]) -> None:
        for e in self.schemes["estates"]:
            for b in e["blocks"]:
                if b["id"] == block_id:
                    for k in ("units", "current_weekly", "name"):
                        if k in patch:
                            b[k] = to_float(patch[k]) if k != "name" else patch[k]
                    if "units" in patch:
                        b["units"] = int(b["units"])
        self._save_json(SCHEMES_FILE, self.schemes)

    # -------------------------------------------------------- classification
    def match_estate(self, address: str) -> str:
        a = norm(address)
        if not a:
            return ""
        best, best_len = "", 0
        for e in self.schemes["estates"]:
            for alias in e.get("aliases", []) + [e["name"]]:
                n = norm(alias)
                if n and n in a and len(n) > best_len:
                    best, best_len = e["id"], len(n)
        return best

    def classify(self, supplier: str, description: str, address: str, amount: float) -> dict[str, str]:
        text = f"{supplier} | {description}".lower()
        out = {"estate_id": self.match_estate(address), "heading": "", "status": "review",
               "cost_type": "one_off", "reason": ""}
        for pattern, heading, status, cost_type, reason in self.settings["rules"]:
            try:
                if re.search(pattern, text):
                    out.update(heading=heading, status=status, cost_type=cost_type or "one_off", reason=reason)
                    break
            except re.error:
                continue
        if out["status"] != "exclude" and not out["estate_id"]:
            out.update(status="exclude", reason="Address is not a service charge scheme")
        est = next((e for e in self.schemes["estates"] if e["id"] == out["estate_id"]), None)
        if est and out["status"] == "include" and any(
                norm(x) and norm(x) in norm(address) for x in est.get("review_aliases", [])):
            out.update(status="review", reason=f"Billed to {address.strip()}: check it is this scheme's meter/building")
        if out["status"] == "include" and amount >= 2000 and out["heading"] not in (
                "Communal Electricity", "Communal Gas & Heating", "Communal Water", "Council Tax", "Communal Cleaning"):
            out.update(status="review", reason="Large cost: consider spreading over several years")
        if out["status"] == "include" and (re.match(r"(flat|rm|room)\s*\d", str(address).strip().lower())
                                           or re.search(r"\b(flat|room|rm)\s*\d+", str(description).lower())):
            out.update(status="review", reason="Mentions a single flat/room: check it is a communal cost")
        span = self.bill_span_months(description)
        if out["status"] != "exclude" and out["cost_type"] == "recurring" and span and span >= 2.5:
            out.update(cost_type="period_bill", covers_months=f"{span:.1f}")
        return out

    @staticmethod
    def bill_span_months(description: str) -> float | None:
        """Months covered by 'from dd/mm/yyyy to dd/mm/yyyy' in a description, if stated."""
        m = re.search(r"(\d{1,2}/\d{1,2}/\d{2,4})\s*(?:to|-)\s*(\d{1,2}/\d{1,2}/\d{2,4})", str(description), re.I)
        if not m:
            return None
        a, b = parse_date(m.group(1)), parse_date(m.group(2))
        if not a or not b or b <= a:
            return None
        return round(months_between(a, b), 1)

    # --------------------------------------------------------------- bills
    def _new_bill(self, **kw: Any) -> dict[str, Any]:
        b = {k: "" for k in BILL_FIELDS}
        b.update(kw)
        b["id"] = b.get("id") or uuid.uuid4().hex[:10]
        b["added"] = b.get("added") or today_iso()
        b["amount"] = to_float(b["amount"])
        return b

    def import_accounts_report(self, path: str) -> dict[str, Any]:
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        existing = {(r["date"], str(r["bill_no"]).strip(), f"{to_float(r['amount']):.2f}", norm(r["address"]))
                    for r in self.bills}
        added = skipped = 0
        for ws in wb.worksheets:
            header_row, cols = None, {}
            rows = list(ws.iter_rows(values_only=True))
            for i, row in enumerate(rows[:15]):
                labels = [norm(c) for c in row]
                if "transactiondate" in labels and "amount" in labels:
                    header_row = i
                    for want, key in (("transactiondate", "date"), ("billno", "bill_no"), ("suppliername", "supplier"),
                                      ("propertyaddress", "address"), ("description", "description"), ("amount", "amount")):
                        if want in labels:
                            cols[key] = labels.index(want)
                    break
            if header_row is None:
                continue
            for row in rows[header_row + 1:]:
                get = lambda k: row[cols[k]] if k in cols and cols[k] < len(row) else None
                d = parse_date(get("date"))
                amt = to_float(get("amount"))
                if not d or not amt:
                    continue
                rec = dict(date=d.isoformat(), bill_no=str(get("bill_no") or "").strip(),
                           supplier=str(get("supplier") or "").strip(), address=str(get("address") or "").strip(),
                           description=str(get("description") or "").strip(), amount=amt)
                key = (rec["date"], rec["bill_no"], f"{amt:.2f}", norm(rec["address"]))
                if key in existing:
                    skipped += 1
                    continue
                existing.add(key)
                cls = self.classify(rec["supplier"], rec["description"], rec["address"], amt)
                self.bills.append(self._new_bill(**rec, **cls, source=Path(path).name))
                added += 1
            break  # only the first sheet with the report layout
        self._save_bills()
        return {"added": added, "skipped": skipped}

    def save_bill(self, data: dict[str, Any]) -> dict[str, Any]:
        bid = data.get("id")
        target = next((b for b in self.bills if b["id"] == bid), None) if bid else None
        if target is None:
            target = self._new_bill(source=data.get("source") or "Added in app")
            self.bills.append(target)
        for k in BILL_FIELDS:
            if k in data and k not in ("id", "added"):
                target[k] = data[k]
        target["amount"] = to_float(target["amount"])
        if target["status"] != "review":
            target["reason"] = "" if target["status"] == "include" else target.get("reason", "")
        src_pdf = data.get("pdf_path")
        if src_pdf and Path(src_pdf).exists():
            dst = INVOICE_DIR / f"{target['id']}_{Path(src_pdf).name}"
            shutil.copy2(src_pdf, dst)
            target["invoice_file"] = dst.name
        self._save_bills()
        return target

    def delete_bill(self, bid: str) -> None:
        self.bills = [b for b in self.bills if b["id"] != bid]
        self._save_bills()

    def bulk_update(self, ids: list[str], patch: dict[str, Any]) -> int:
        n = 0
        for b in self.bills:
            if b["id"] in ids:
                for k in ("status", "heading", "estate_id", "block_id", "cost_type", "spread_years", "covers_months"):
                    if k in patch:
                        b[k] = patch[k]
                if patch.get("status") == "include":
                    b["reason"] = ""
                n += 1
        self._save_bills()
        return n

    def read_invoice_pdf(self, path: str) -> dict[str, Any]:
        """Best-effort extraction of supplier, date, invoice number and total from a PDF invoice."""
        text = ""
        try:
            import logging
            logging.getLogger("pypdf").setLevel(logging.ERROR)
            from pypdf import PdfReader
            reader = PdfReader(path)
            text = "\n".join((p.extract_text() or "") for p in reader.pages[:4])
        except Exception as exc:  # scanned or protected PDF
            return {"ok": True, "found": False, "message": f"Could not read text from this PDF ({exc}). Please type the details.",
                    "pdf_path": path}
        if not text.strip():
            return {"ok": True, "found": False, "pdf_path": path,
                    "message": "This PDF looks like a scan, so there is no text to read. Please type the details."}
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        money = r"£?\s?(\d{1,3}(?:,\d{3})*(?:\.\d{2}))"
        total = None
        for pat in (r"(?:amount due|total due|balance due|invoice total|total amount|grand total|total to pay|total payable)[^\d£]{0,30}" + money,
                    r"\btotal\b[^\d£]{0,30}" + money):
            hits = re.findall(pat, text, flags=re.I)
            if hits:
                total = max(to_float(h) for h in hits)
                break
        if total is None:
            amounts = [to_float(h) for h in re.findall(r"£\s?(\d{1,3}(?:,\d{3})*(?:\.\d{2}))", text)]
            total = max(amounts) if amounts else 0.0
        date = None
        m = re.search(r"(?:invoice date|date of invoice|tax point|date)[^\d]{0,15}(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})", text, re.I) \
            or re.search(r"(\d{1,2}[/.-]\d{1,2}[/.-]\d{4})", text)
        if m:
            date = parse_date(m.group(1).replace(".", "/").replace("-", "/"))
        if not date:
            m = re.search(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+(\d{4})", text, re.I)
            if m:
                date = parse_date(f"{m.group(1)} {m.group(2)[:3].title()} {m.group(3)}")
        m = re.search(r"(?:invoice|bill|account)\s*(?:no\.?|number|#|ref(?:erence)?)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]{2,})", text, re.I)
        bill_no = m.group(1) if m else ""
        # supplier: prefer one we already know (from earlier bills), else a company-looking line
        known = sorted({b["supplier"] for b in self.bills if b["supplier"]}, key=len, reverse=True)
        ntext = norm(text)
        def _short(s: str) -> str:
            return norm(re.sub(r"\b(ltd|limited|plc|services?)\b\.?", "", s, flags=re.I))
        supplier = next((s for s in known if len(norm(s)) > 4 and
                         (norm(s) in ntext or (len(_short(s)) > 5 and _short(s) in ntext))), "")
        if not supplier:
            for ln in lines[:12]:
                if re.search(r"example housing|account number|invoice to|bill to", ln, re.I):
                    continue
                if re.search(r"\b(ltd|limited|plc|services|energy|water|council)\b", ln, re.I):
                    supplier = ln[:80]
                    break
        address = ""
        for e in self.schemes["estates"]:
            for alias in e.get("aliases", []):
                if norm(alias) and norm(alias) in norm(text):
                    address = e["name"]
                    break
            if address:
                break
        desc = ""
        kwh = re.search(r"\bkwh\b", text, re.I)
        if kwh and re.search(r"electricity", text, re.I):
            desc = "Electricity bill"
        elif kwh and re.search(r"\bgas\b", text, re.I):
            desc = "Gas bill"
        elif re.search(r"\bwater\b", text, re.I) and re.search(r"\bm3\b|m³|cubic met|sewerage|wastewater", text, re.I):
            desc = "Water bill"
        if desc:
            span = re.search(r"(\d{1,2}[/.]\d{1,2}[/.]\d{2,4})\s*(?:to|-|–)\s*(\d{1,2}[/.]\d{1,2}[/.]\d{2,4})", text)
            if span:
                desc += f" from {span.group(1).replace('.', '/')} to {span.group(2).replace('.', '/')}"
        else:
            for ln in lines:
                if re.search(r"electric|gas|water|clean|pest|fire|lift|cctv|rubbish|repair|maintenance|service", ln, re.I) and len(ln) > 12:
                    desc = ln[:140]
                    break
        cls = self.classify(supplier, desc or text[:400], address, total or 0)
        return {"ok": True, "found": True, "pdf_path": path,
                "bill": {"date": date.isoformat() if date else "", "bill_no": bill_no, "supplier": supplier,
                         "address": address, "description": desc, "amount": total or "", **cls},
                "message": "Details read from the PDF. Please check them before saving."}

    # ----------------------------------------------------------- calculate
    def _period(self) -> tuple[dt.date, dt.date, float]:
        a = parse_date(self.settings["period_from"]) or dt.date(2025, 4, 1)
        b = parse_date(self.settings["period_to"]) or dt.date(2026, 3, 31)
        return a, b, months_between(a, b)

    def annual_amount(self, bill: dict[str, Any], months: float, period_months: float = 0.0) -> float:
        """Yearly cost of one bill. period_months = total months covered by all the
        'own period' bills in the same scheme/block/heading, so consecutive quarterly
        bills add up to one year rather than each being scaled to a year."""
        amt = to_float(bill["amount"])
        ct = bill.get("cost_type") or "one_off"
        if ct == "recurring":
            return amt * 12 / months
        if ct == "spread":
            return amt / max(to_float(bill.get("spread_years"), 1), 1)
        if ct == "period_bill":
            cm = period_months or to_float(bill.get("covers_months"))
            return amt * 12 / cm if cm > 0 else amt
        return amt

    def bill_in_period(self, bill: dict[str, Any], a: dt.date, b: dt.date) -> bool:
        if bill.get("cost_type") == "fixed_annual":
            return True
        d = parse_date(bill["date"])
        return bool(d and a <= d <= b)

    def calculate(self) -> dict[str, Any]:
        a, b, months = self._period()
        weeks = to_float(self.settings["weeks_per_year"], 52) or 52
        mgmt = to_float(self.settings["management_pct"]) / 100
        uplift = {h["name"]: to_float(h["uplift"]) / 100 for h in self.settings["headings"]}
        order = [h["name"] for h in self.settings["headings"]]
        results = []
        for e in self.schemes["estates"]:
            blocks = e["blocks"]
            all_units = sum(int(x["units"]) for x in blocks) or 1
            ebills = [x for x in self.bills if x["estate_id"] == e["id"]]
            span: dict[tuple[str, str], float] = {}
            for bill in ebills:
                if (bill["status"] == "include" and bill.get("cost_type") == "period_bill"
                        and self.bill_in_period(bill, a, b)):
                    k = (bill["heading"], bill["block_id"])
                    span[k] = span.get(k, 0.0) + to_float(bill.get("covers_months"))
            for blk in blocks:
                lines: dict[str, dict[str, Any]] = {}
                for bill in ebills:
                    if bill["status"] != "include" or not self.bill_in_period(bill, a, b):
                        continue
                    if bill["block_id"] and bill["block_id"] != blk["id"]:
                        continue
                    share_units = int(blk["units"]) if bill["block_id"] else all_units
                    annual = self.annual_amount(bill, months, span.get((bill["heading"], bill["block_id"]), 0.0))
                    h = bill["heading"] or "Communal Repairs & Maintenance"
                    ln = lines.setdefault(h, {"heading": h, "annual_cost": 0.0, "per_unit_annual": 0.0,
                                              "uplift": uplift.get(h, 0.0) * 100, "bills": []})
                    ln["annual_cost"] += annual
                    ln["per_unit_annual"] += annual / (share_units or 1)
                    ln["bills"].append({"id": bill["id"], "annual": round(annual, 2), "shared_by": share_units})
                out_lines = []
                for h in sorted(lines, key=lambda k: order.index(k) if k in order else 999):
                    ln = lines[h]
                    yearly = ln["per_unit_annual"] * (1 + ln["uplift"] / 100)
                    ln["weekly"] = yearly / weeks
                    ln["annual_cost"] = round(ln["annual_cost"], 2)
                    out_lines.append(ln)
                services = sum(x["weekly"] for x in out_lines)
                mgmt_w = services * mgmt
                weekly = round(services + mgmt_w, 2)
                current = to_float(blk.get("current_weekly"))
                results.append({
                    "estate_id": e["id"], "estate": e["name"], "block_id": blk["id"], "block": blk["name"],
                    "units": int(blk["units"]), "lines": out_lines, "services_weekly": services,
                    "management_weekly": mgmt_w, "weekly": weekly, "monthly": round(weekly * weeks / 12, 2),
                    "annual": round(weekly * weeks, 2), "current_weekly": current,
                    "change": round(weekly - current, 2),
                    "review_count": sum(1 for x in ebills if x["status"] == "review"
                                        and (not x["block_id"] or x["block_id"] == blk["id"])),
                })
        return {"period_from": a.isoformat(), "period_to": b.isoformat(), "months": round(months, 2),
                "weeks": weeks, "management_pct": mgmt * 100, "blocks": results}

    # -------------------------------------------------------------- export
    def export_excel(self, target: Path) -> Path:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        calc = self.calculate()
        bills_by_id = {x["id"]: x for x in self.bills}
        wb = openpyxl.Workbook()
        navy = PatternFill("solid", fgColor="1F3864")
        hfont = Font(bold=True, color="FFFFFF")
        money = '£#,##0.00'
        bold = Font(bold=True)

        def header(ws, row, labels, widths=None):
            for i, h in enumerate(labels, 1):
                c = ws.cell(row, i, h)
                c.fill, c.font = navy, hfont
                c.alignment = Alignment(wrap_text=True, vertical="center")
            for i, w in enumerate(widths or [], 1):
                ws.column_dimensions[get_column_letter(i)].width = w

        ws = wb.active
        ws.title = "Summary"
        ws["A1"] = f"Service charges {self.settings['charge_year']}"
        ws["A1"].font = Font(bold=True, size=14)
        ws["A2"] = (f"Based on bills from {calc['period_from']} to {calc['period_to']} ({calc['months']} months), "
                    f"{calc['weeks']:g} charging weeks, management {calc['management_pct']:g}% of service costs.")
        header(ws, 4, ["Estate", "Block", "Units", "Current / wk", "Proposed / wk", "Change / wk",
                       "Proposed / month", "Proposed / year"], [26, 26, 8, 14, 14, 13, 16, 15])
        sheet_names: dict[str, str] = {}
        used: set[str] = {"Summary", "Bills"}
        for blk in calc["blocks"]:
            base = re.sub(r"[\[\]:*?/\\]", "", f"{blk['estate']} {blk['block']}".strip())[:31]
            name, i = base, 2
            while name in used:
                name = f"{base[:28]} {i}"
                i += 1
            used.add(name)
            sheet_names[blk["block_id"]] = name

        r = 5
        for blk in calc["blocks"]:
            sn = sheet_names[blk["block_id"]]
            ws.cell(r, 1, blk["estate"]); ws.cell(r, 2, blk["block"]); ws.cell(r, 3, blk["units"])
            ws.cell(r, 4, blk["current_weekly"]).number_format = money
            c = ws.cell(r, 5, f"='{sn}'!G{{TOTALROW}}"); c.number_format = money
            ws.cell(r, 6, f"=E{r}-D{r}").number_format = money
            ws.cell(r, 7, f"=E{r}*{calc['weeks']}/12").number_format = money
            ws.cell(r, 8, f"=E{r}*{calc['weeks']}").number_format = money
            blk["_summary_row"] = r
            r += 1
        ws.freeze_panes = "A5"

        for blk in calc["blocks"]:
            sn = sheet_names[blk["block_id"]]
            s = wb.create_sheet(sn)
            s["A1"] = f"{blk['estate']} - {blk['block']}"; s["A1"].font = Font(bold=True, size=13)
            s["A2"] = f"{blk['units']} units. Weekly charge per unit = cost per unit × (1 + uplift) ÷ {calc['weeks']:g} weeks."
            header(s, 4, ["Heading", "Annual cost (bills)", "Cost per unit / year", "Uplift %",
                          "Per unit / year after uplift", "", "Weekly per unit"], [42, 18, 18, 10, 20, 2, 16])
            rr = 5
            for ln in blk["lines"]:
                s.cell(rr, 1, ln["heading"])
                s.cell(rr, 2, ln["annual_cost"]).number_format = money
                s.cell(rr, 3, round(ln["per_unit_annual"], 4)).number_format = money
                s.cell(rr, 4, ln["uplift"] / 100).number_format = "0.0%"
                s.cell(rr, 5, f"=C{rr}*(1+D{rr})").number_format = money
                s.cell(rr, 7, f"=E{rr}/{calc['weeks']}").number_format = money
                rr += 1
            first, last = 5, rr - 1
            s.cell(rr, 1, "Service costs").font = bold
            s.cell(rr, 7, f"=SUM(G{first}:G{last})" if last >= first else 0).number_format = money
            s.cell(rr + 1, 1, f"Management charge ({calc['management_pct']:g}% of service costs)")
            s.cell(rr + 1, 4, calc["management_pct"] / 100).number_format = "0.0%"
            s.cell(rr + 1, 7, f"=G{rr}*D{rr + 1}").number_format = money
            tot = rr + 2
            s.cell(tot, 1, "Total weekly service charge per unit").font = bold
            c = s.cell(tot, 7, f"=ROUND(G{rr}+G{rr + 1},2)"); c.number_format = money; c.font = bold
            s.cell(tot + 1, 1, "Monthly"); s.cell(tot + 1, 7, f"=G{tot}*{calc['weeks']}/12").number_format = money
            s.cell(tot + 2, 1, "Yearly"); s.cell(tot + 2, 7, f"=G{tot}*{calc['weeks']}").number_format = money
            ws.cell(blk["_summary_row"], 5).value = f"='{sn}'!G{tot}"

            br = tot + 5
            s.cell(br - 1, 1, "Bills behind these figures").font = bold
            header(s, br, ["Heading", "Date", "Supplier", "Description", "Amount", "Treatment", "Annual amount", "Shared by units"])
            s.column_dimensions["C"].width = 18
            for ln in blk["lines"]:
                for ref in ln["bills"]:
                    bill = bills_by_id[ref["id"]]
                    br += 1
                    vals = [ln["heading"], bill["date"], bill["supplier"], bill["description"], to_float(bill["amount"]),
                            COST_TYPES.get(bill["cost_type"], bill["cost_type"]), ref["annual"], ref["shared_by"]]
                    for i, v in enumerate(vals, 1):
                        cell = s.cell(br, i, v)
                        if i in (5, 7):
                            cell.number_format = money

        b = wb.create_sheet("Bills")
        header(b, 1, ["Date", "Bill no", "Supplier", "Address", "Description", "Amount", "Scheme", "Block",
                      "Heading", "Status", "Treatment", "Spread years", "Covers months", "Note", "Invoice file"],
               [11, 14, 24, 24, 50, 11, 22, 18, 30, 13, 26, 8, 8, 40, 30])
        names = {e["id"]: e["name"] for e in self.schemes["estates"]}
        bnames = {x["id"]: x["name"] for e in self.schemes["estates"] for x in e["blocks"]}
        for i, x in enumerate(sorted(self.bills, key=lambda x: x["date"]), 2):
            vals = [x["date"], x["bill_no"], x["supplier"], x["address"], x["description"], to_float(x["amount"]),
                    names.get(x["estate_id"], ""), bnames.get(x["block_id"], "All blocks" if x["estate_id"] else ""),
                    x["heading"], STATUSES.get(x["status"], x["status"]), COST_TYPES.get(x["cost_type"], ""),
                    x["spread_years"], x["covers_months"], x["reason"] or x["notes"], x["invoice_file"]]
            for j, v in enumerate(vals, 1):
                c = b.cell(i, j, v)
                if j == 6:
                    c.number_format = money
        b.freeze_panes = "A2"
        b.auto_filter.ref = f"A1:O{len(self.bills) + 1}"
        target.parent.mkdir(parents=True, exist_ok=True)
        wb.save(target)
        return target

    # ---------------------------------------------------------- OmniLedger
    @staticmethod
    def _read_table(path: str) -> list[dict[str, Any]]:
        if path.lower().endswith((".xlsx", ".xlsm")):
            import openpyxl
            ws = openpyxl.load_workbook(path, data_only=True, read_only=True).worksheets[0]
            rows = list(ws.iter_rows(values_only=True))
            head = [str(h or "").strip() for h in rows[0]]
            return [dict(zip(head, r)) for r in rows[1:]]
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    def import_omni_charges(self, path: str) -> dict[str, Any]:
        """Read an OmniLedger charges export (Prop Key, Ten Key, Chg n Type, Chg n Val) and record each
        home's current service charge, tenant and the charge slot it sits in."""
        rows = self._read_table(path)
        if not rows or "Prop Key" not in rows[0]:
            raise ValueError("This is not an OmniLedger charges export (no 'Prop Key' column).")
        sc_types = {str(t) for t in self.settings.get("omni_sc_types", ["7", "9"])}
        omni: dict[str, dict[str, Any]] = {}
        for r in rows:
            key = str(r.get("Prop Key") or "").strip()
            if not key:
                continue
            rec = {"ten_key": str(r.get("Ten Key") or "").strip(), "sc": 0.0, "sc_type": "", "sc_slot": "",
                   "rent": 0.0, "other": {}}
            for i in range(1, 11):
                t = str(r.get(f"Chg {i} Type") or "0").strip()
                if t.endswith(".0"):
                    t = t[:-2]
                v = to_float(r.get(f"Chg {i} Val"))
                if t in ("", "0"):
                    continue
                if t in sc_types:
                    rec.update(sc=rec["sc"] + v, sc_type=t, sc_slot=str(i))
                elif t in ("1", "3", "4", "6"):
                    rec["rent"] += v
                elif v:
                    rec["other"][t] = v
            omni[key] = rec

        stamp = today_iso()
        matched, differs, missing = 0, [], []
        in_app: set[str] = set()
        for e in self.schemes["estates"]:
            for b in e["blocks"]:
                vals = []
                for p in b.get("properties", []):
                    in_app.add(p["prop_key"])
                    rec = omni.get(p["prop_key"])
                    if not rec:
                        missing.append(p["prop_key"])
                        continue
                    matched += 1
                    p.update(omni_sc=round(rec["sc"], 2), omni_sc_slot=rec["sc_slot"], omni_sc_type=rec["sc_type"],
                             ten_key=rec["ten_key"], omni_rent=round(rec["rent"], 2), omni_date=stamp)
                    p["current_weekly"] = round(rec["sc"], 2)
                    vals.append(round(rec["sc"], 2))
                if vals:
                    common = max(set(vals), key=vals.count)
                    if abs(common - to_float(b.get("current_weekly"))) > 0.004:
                        differs.append(f"{e['name']} {b['name']}: block charge {to_float(b.get('current_weekly')):.2f} -> {common:.2f}")
                    b["current_weekly"] = common
                    for p in b.get("properties", []):
                        if "omni_sc" in p and abs(p["omni_sc"] - common) > 0.004:
                            differs.append(f"{p['address']} ({p['prop_key']}) is charged {p['omni_sc']:.2f}, "
                                           f"the rest of the block {common:.2f}")
        ignore = tuple(str(x).upper() for x in self.settings.get("omni_ignore", []) if x)
        skip = lambda k: k in in_app or (ignore and k.upper().startswith(ignore))  # noqa: E731
        others = sorted(f"{k} ({', '.join(f'type {t} {v:.2f}' for t, v in r['other'].items())})"
                        for k, r in omni.items() if not skip(k) and r["other"])
        not_in_app = sorted(k for k, r in omni.items() if not skip(k) and r["sc"])
        self.schemes["omni_import"] = {"file": Path(path).name, "date": stamp}
        self._save_json(SCHEMES_FILE, self.schemes)
        return {"matched": matched, "differs": differs, "missing": missing,
                "sc_not_in_app": not_in_app, "other_charges": others}

    def export_omni_upload(self, target: Path) -> tuple[Path, list[str]]:
        """Proposed service charges in OmniLedger's Rent Changes Template G2 layout."""
        import openpyxl
        calc = {b["block_id"]: b for b in self.calculate()["blocks"]}
        eff = parse_date(self.settings.get("effective_date")) or parse_date(
            self.default_effective_date(self.settings["charge_year"]))
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Import_Template"
        ws.append(["Company", "Property Key", "Charge Element", "Next Value", "Next Date",
                   "Next Tenant Value", "Zero Next Tenant Value"])
        warnings = []
        for e in self.schemes["estates"]:
            for b in e["blocks"]:
                weekly = calc[b["id"]]["weekly"]
                if not calc[b["id"]]["lines"]:
                    warnings.append(f"{e['name']} {b['name']}: left out because no bills are included yet "
                                    f"(it would have set the charge to £0.00)")
                    continue
                for p in b.get("properties", []):
                    slot = p.get("omni_sc_slot") or ""
                    if not slot:
                        slot = "2"
                        warnings.append(f"{p['prop_key']}: no service charge slot found in Omni, used element 2")
                    ws.append([1, p["prop_key"], int(slot), round(weekly, 2), dt.datetime.combine(eff, dt.time()), 0, 0])
                    ws.cell(ws.max_row, 5).number_format = "yyyy-mm-dd"
        for col, w in zip("ABCDEFG", (9, 14, 15, 12, 12, 17, 22)):
            ws.column_dimensions[col].width = w
        info = wb.create_sheet("Information")
        info.append(["property_charge", f"Service charges {self.settings['charge_year']} from the FairShare "
                                        f"Calculator, {today_iso()}"])
        target.parent.mkdir(parents=True, exist_ok=True)
        wb.save(target)
        return target, warnings

    # ----------------------------------------------------------- bootstrap
    def snapshot(self) -> dict[str, Any]:
        return {
            "settings": self.settings,
            "estates": self.schemes["estates"],
            "bills": self.bills,
            "statuses": STATUSES,
            "cost_types": COST_TYPES,
            "calc": self.calculate(),
            "data_dir": str(DATA_DIR),
            "omni_import": self.schemes.get("omni_import"),
        }
