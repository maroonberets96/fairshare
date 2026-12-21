"""Seed data\\schemes.json and data\\bills.csv for FairShare.

Usage:
  python seed_data.py --demo [--force]
      Create a self-contained fictional sample dataset (schemes, blocks, and sample bills).

  python seed_data.py --rent <rent_schedule.xlsx> --report <service_charge_report.xlsx> [--force]
      Build data\\schemes.json from a rent schedule workbook and import an accountants' report.

Safe to re-run: refuses to overwrite existing data unless --force is passed.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

import openpyxl

import sc_store as S

# Fictional sample scheme definitions:
# (estate_id, name, address, aliases, [(block_id, block_name, prop_key_test, default_units, default_weekly)])
ESTATES = [
    ("oak", "Oak House", "Flats 1-24, 10 Example Street, London AB1 2CD", ["Oak House", "10 Example Street"],
     [("oak", "Flats 1-24", lambda k: k.startswith("OAK0"), 24, 21.50)]),
    ("maple", "Maple Court", "Flats 1-29, 12 Maple Avenue, London AB1 3EF", ["Maple Court", "12 Maple Avenue"],
     [("maple", "Flats 1-29", lambda k: k.startswith("MAP0"), 29, 24.00)]),
    ("cedar", "Cedar Walk", "Flats 13-33, 41-45 Cedar Walk, London AB1 4GH", ["Cedar Walk", "41-45 Cedar Walk"],
     [("cedar", "Flats 13-33", lambda k: k.startswith("CED0"), 21, 19.75)]),
    ("elm", "Elm Close", "1-10 Elm Close, London AB2 1CD", ["Elm Close"],
     [("elm-flats", "Flats 1A-1F", lambda k: k.startswith("ELM001"), 6, 22.40),
      ("elm-houses", "Houses 2-7", lambda k: k.startswith("ELM00") and not k.startswith("ELM001"), 6, 11.80)]),
    ("rowan", "Rowan Place", "Off Rowan Lane, London AB2 2EF", ["Rowan Place", "Rowan Lane"],
     [("rowan-houses", "Houses 1-10", lambda k: k.startswith("ROW0") and int(k[3:]) <= 10, 10, 12.20),
      ("rowan-flats", "Flats 11-19", lambda k: k.startswith("ROW0") and int(k[3:]) > 10, 9, 25.60)]),
    ("pine", "Pine Lodge (Hostel)", "58 Pine Road, London AB2 3GH", ["Pine Lodge", "58 Pine Road", "56 Pine Road"],
     [("pine", "Rooms 1-41", lambda k: k.startswith("PIN58"), 41, 48.00)]),
    ("willow", "Willow House (Hostel)", "61 Willow Road, London AB2 4JK", ["Willow House", "61 Willow Road"],
     [("willow", "Rooms 1-10", lambda k: k.startswith("WIL061"), 10, 52.50)]),
    ("ash", "Ash Lodge (Hostel)", "11 Ash Road, London AB3 1CD", ["Ash Lodge", "11 Ash Road"],
     [("ash", "Rooms 1-6", lambda k: k.startswith("ASH011"), 6, 46.00)]),
    ("hawthorn", "Hawthorn House (Hostel)", "91 Hawthorn Avenue, Sampleton AB3 2EF", ["Hawthorn House", "91 Hawthorn"],
     [("hawthorn", "Rooms 1-17", lambda k: k.startswith("HAW0"), 17, 44.20)]),
    ("birch", "1 Birch Road", "1A & 1B Birch Road, London AB3 3GH", ["Birch Road", "Birch Rd"],
     [("birch", "1A & 1B", lambda k: k.startswith("BIR001"), 2, 14.50)]),
    ("alder", "Alder Court", "Flats 1-5, 105 Alder Road, London AB3 4JK", ["Alder Court", "Alder Road"],
     [("alder", "Flats 1-5", lambda k: k.startswith("ALD0"), 5, 20.10)]),
    ("sycamore", "Sycamore Terrace", "Houses 1-13, Sycamore Terrace, London AB4 1CD", ["Sycamore Terrace"],
     [("sycamore", "Houses 1-13", lambda k: k.startswith("SYC0"), 13, 10.40)]),
    ("chestnut", "24 Chestnut Road", "24A & 24B Chestnut Road, London AB4 2EF", ["24 Chestnut", "Chestnut Road"],
     [("chestnut", "24A & 24B", lambda k: k.startswith("CHE024"), 2, 13.75)]),
]


def _demo_properties(bid: str, bname: str, estate_name: str, count: int, weekly: float) -> list[dict]:
    prefix = bid.split("-")[0][:3].upper()
    return [
        {
            "prop_key": f"{prefix}{i:03d}",
            "address": f"Unit {i}, {estate_name}",
            "current_weekly": weekly,
        }
        for i in range(1, count + 1)
    ]


def seed_demo(force: bool) -> None:
    if S.BILLS_FILE.exists() and not force:
        sys.exit("Data already exists. Use --force to rebuild it.")
    if force:
        S.SETTINGS_FILE.unlink(missing_ok=True)

    estates = []
    for eid, name, addr, aliases, blocks in ESTATES:
        out_blocks = []
        for bid, bname, _test, default_units, default_weekly in blocks:
            members = _demo_properties(bid, bname, name, default_units, default_weekly)
            out_blocks.append({
                "id": bid,
                "name": bname,
                "units": len(members),
                "current_weekly": default_weekly,
                "properties": members,
            })
        review = {"pine": ["56 Pine Road"]}.get(eid, [])
        estates.append({
            "id": eid,
            "name": name,
            "address": addr,
            "aliases": aliases,
            "review_aliases": review,
            "blocks": out_blocks,
        })

    store = S.Store()
    store.save_settings({})
    store.save_schemes(estates)
    store.bills = []

    sample_bills = [
        dict(date="2025-05-15", bill_no="INV-1001", supplier="ClearGrid Energy Ltd", address="Oak House, 10 Example Street",
             description="Communal electricity bill", amount=4280.00, estate_id="oak", block_id="",
             heading="Communal Electricity", status="include", cost_type="recurring"),
        dict(date="2025-06-01", bill_no="INV-1002", supplier="BrightClean Services", address="Oak House, 10 Example Street",
             description="Monthly communal cleaning", amount=3950.00, estate_id="oak", block_id="",
             heading="Communal Cleaning", status="include", cost_type="recurring"),
        dict(date="2025-07-10", bill_no="INV-1003", supplier="Metro Lift Care", address="Maple Court, 12 Maple Avenue",
             description="Quarterly lift maintenance contract (01/04/2025 to 30/09/2025)", amount=1860.00, estate_id="maple", block_id="",
             heading="Lift Maintenance", status="include", cost_type="period_bill", covers_months="6.0"),
        dict(date="2025-08-20", bill_no="INV-1004", supplier="GreenScape Grounds Ltd", address="Elm Close",
             description="Grounds and garden maintenance", amount=1420.00, estate_id="elm", block_id="",
             heading="Grounds & Garden Maintenance", status="include", cost_type="recurring"),
        dict(date="2025-09-05", bill_no="INV-1005", supplier="ClearGrid Energy Ltd", address="Elm Close Flats 1A-1F",
             description="Communal electricity meter - flats block", amount=980.00, estate_id="elm", block_id="elm-flats",
             heading="Communal Electricity", status="include", cost_type="recurring"),
        dict(date="2025-10-12", bill_no="INV-1006", supplier="Northgate Maintenance Ltd", address="Flat 14, Maple Court",
             description="Door entry handset repair in Flat 14", amount=245.00, estate_id="maple", block_id="",
             heading="Door Entry, Gates & Fobs", status="review", cost_type="one_off",
             reason="Mentions a single flat/room: check it is a communal cost"),
        dict(date="2025-11-04", bill_no="INV-1007", supplier="Sampleton Utilities", address="58 Pine Road",
             description="Hostel communal gas & heating", amount=8450.00, estate_id="pine", block_id="",
             heading="Communal Gas & Heating", status="include", cost_type="recurring"),
    ]
    for b in sample_bills:
        store.bills.append(store._new_bill(**b, source="Demo seed"))

    for e in estates:
        store.bills.append(store._new_bill(
            estate_id=e["id"],
            block_id="rowan-flats" if e["id"] == "rowan" else "",
            heading="Fire Safety (Alarms, Extinguishers, Lighting)",
            amount=99.50,
            description="Fire risk assessment (FRA) - yearly",
            supplier="Fire risk assessor",
            date=store.settings["period_from"],
            status="include",
            cost_type="fixed_annual",
            source="Demo seed",
        ))
    store.bills.append(store._new_bill(
        estate_id="willow",
        block_id="",
        heading="Depreciation of Common Parts",
        amount=4124.00,
        description="Depreciation of common parts - charge until 2029",
        supplier="Landlord",
        date=store.settings["period_from"],
        status="include",
        cost_type="fixed_annual",
        source="Demo seed",
    ))
    store._save_bills()
    print(f"Seeded {len(estates)} sample estates and {len(store.bills)} sample bills.")


def seed_from_files(rent_path: Path, report_path: Path, force: bool) -> None:
    if S.BILLS_FILE.exists() and not force:
        sys.exit("Data already exists. Use --force to rebuild it.")
    ws = openpyxl.load_workbook(rent_path, data_only=True)["MAIN"]
    units = [(str(r[1]).strip(), str(r[0]).strip(), r[10]) for r in ws.iter_rows(min_row=4, values_only=True) if r[1]]
    estates = []
    for eid, name, addr, aliases, blocks in ESTATES:
        out_blocks = []
        for bid, bname, test, _default_units, _default_weekly in blocks:
            members = []
            for key, address, sc in units:
                try:
                    if test(key):
                        members.append({"prop_key": key, "address": address, "current_weekly": S.to_float(sc)})
                except ValueError:
                    pass
            charges = Counter(round(m["current_weekly"], 2) for m in members)
            out_blocks.append({
                "id": bid,
                "name": bname,
                "units": len(members),
                "current_weekly": charges.most_common(1)[0][0] if charges else 0.0,
                "properties": members,
            })
        review = {"pine": ["56 Pine Road"]}.get(eid, [])
        estates.append({
            "id": eid,
            "name": name,
            "address": addr,
            "aliases": aliases,
            "review_aliases": review,
            "blocks": out_blocks,
        })
        print(f"{name:32} " + ", ".join(f"{b['name']}={b['units']} @ {b['current_weekly']}" for b in out_blocks))

    if force:
        S.SETTINGS_FILE.unlink(missing_ok=True)
    store = S.Store()
    store.save_settings({})
    store.save_schemes(estates)
    store.bills = []
    res = store.import_accounts_report(str(report_path))
    print("imported", res)

    for b in store.bills:
        if b["estate_id"] == "elm" and b["heading"] == "Communal Electricity":
            b["block_id"] = "elm-flats" if "flats" in b["address"].lower() else "elm-houses"

    fixed = [
        dict(estate_id=e["id"], block_id="rowan-flats" if e["id"] == "rowan" else "",
             heading="Fire Safety (Alarms, Extinguishers, Lighting)", amount=99.50,
             description="Fire risk assessment (FRA) - yearly", supplier="Fire risk assessor")
        for e in estates
    ]
    fixed.append(dict(estate_id="willow", block_id="", heading="Depreciation of Common Parts", amount=4124.00,
                      description="Depreciation of common parts - charge until 2029", supplier="Landlord"))
    for f in fixed:
        store.bills.append(store._new_bill(**f, date=store.settings["period_from"], status="include",
                                           cost_type="fixed_annual", source="Initial setup"))
    store._save_bills()
    st = Counter(b["status"] for b in store.bills)
    print("statuses", dict(st))


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed FairShare schemes and bills.")
    parser.add_argument("--demo", action="store_true", help="Create a fictional sample dataset.")
    parser.add_argument("--rent", type=Path, help="Path to rent schedule workbook (.xlsx).")
    parser.add_argument("--report", type=Path, help="Path to accountants' service charge report (.xlsx).")
    parser.add_argument("--force", action="store_true", help="Overwrite existing data files.")
    args = parser.parse_args()

    if args.demo or (not args.rent and not args.report):
        seed_demo(args.force)
    elif args.rent and args.report:
        seed_from_files(args.rent, args.report, args.force)
    else:
        parser.error("Provide both --rent and --report, or use --demo.")


if __name__ == "__main__":
    main()
