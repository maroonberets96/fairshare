"""
FairShare - desktop app (pywebview + Edge WebView2).
Feed it bills and invoices; it works out weekly, monthly and yearly service charges per scheme.
"""
from __future__ import annotations

import ctypes
import datetime as dt
import os
import sys
from pathlib import Path
from typing import Any

import webview

from sc_store import APP_ROOT, EXPORT_DIR, INVOICE_DIR, Store


def _resource_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "ui"  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent / "ui"


def _first(result: Any) -> str | None:
    if not result:
        return None
    return str(result[0] if isinstance(result, (list, tuple)) else result)


class Api:
    def __init__(self, store: Store) -> None:
        self._store = store
        self._window: webview.Window | None = None

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def _ok(self, **extra: Any) -> dict[str, Any]:
        return {"ok": True, "snap": self._store.snapshot(), **extra}

    def bootstrap(self) -> dict[str, Any]:
        return self._store.snapshot()

    def save_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        self._store.save_settings(patch or {})
        return self._ok()

    def update_block(self, block_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        self._store.update_block(block_id, patch or {})
        return self._ok()

    def save_bill(self, data: dict[str, Any]) -> dict[str, Any]:
        if not str(data.get("description") or "").strip() and not str(data.get("supplier") or "").strip():
            return {"ok": False, "error": "Please enter a supplier or a description."}
        try:
            float(str(data.get("amount") or "").replace(",", "").replace("£", ""))
        except ValueError:
            return {"ok": False, "error": "Please enter the amount as a number, for example 125.50."}
        bill = self._store.save_bill(data)
        return self._ok(bill=bill)

    def delete_bill(self, bill_id: str) -> dict[str, Any]:
        self._store.delete_bill(bill_id)
        return self._ok()

    def bulk_update(self, ids: list[str], patch: dict[str, Any]) -> dict[str, Any]:
        n = self._store.bulk_update(ids or [], patch or {})
        return self._ok(count=n)

    def import_report(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "Window not ready."}
        path = _first(self._window.create_file_dialog(
            webview.OPEN_DIALOG, file_types=("Excel workbook (*.xlsx)",)))
        if not path:
            return {"ok": False, "cancelled": True}
        try:
            res = self._store.import_accounts_report(path)
        except PermissionError:
            return {"ok": False, "error": "That file is open in Excel. Close it and try again."}
        except Exception as exc:
            return {"ok": False, "error": f"Could not read that workbook: {exc}"}
        if not res["added"] and not res["skipped"]:
            return {"ok": False, "error": "No bills found. The sheet needs the columns Transaction date, "
                                          "Supplier Name, Property Address, Description and Amount."}
        return self._ok(**res)

    def pick_invoice(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "Window not ready."}
        path = _first(self._window.create_file_dialog(
            webview.OPEN_DIALOG, file_types=("PDF invoice (*.pdf)",)))
        if not path:
            return {"ok": False, "cancelled": True}
        return self._store.read_invoice_pdf(path)

    def open_invoice(self, file_name: str) -> dict[str, Any]:
        p = INVOICE_DIR / file_name
        if not p.exists():
            return {"ok": False, "error": "The invoice file is missing from data\\invoices."}
        os.startfile(str(p))  # type: ignore[attr-defined]
        return {"ok": True}

    def export_excel(self) -> dict[str, Any]:
        name = f"Service Charges {self._store.settings['charge_year']} - {dt.date.today():%Y-%m-%d}.xlsx"
        target = EXPORT_DIR / name
        if self._window is not None:
            EXPORT_DIR.mkdir(parents=True, exist_ok=True)
            chosen = _first(self._window.create_file_dialog(
                webview.SAVE_DIALOG, directory=str(EXPORT_DIR), save_filename=name,
                file_types=("Excel workbook (*.xlsx)",)))
            if not chosen:
                return {"ok": False, "cancelled": True}
            target = Path(chosen)
            if target.suffix.lower() != ".xlsx":
                target = target.with_suffix(".xlsx")
        try:
            saved = self._store.export_excel(target)
        except PermissionError:
            return {"ok": False, "error": "That file is open in Excel. Close it and try again."}
        try:
            os.startfile(str(saved))  # type: ignore[attr-defined]
        except OSError:
            pass
        return {"ok": True, "path": str(saved)}

    def import_omni(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "Window not ready."}
        path = _first(self._window.create_file_dialog(
            webview.OPEN_DIALOG, file_types=("OmniLedger export (*.csv;*.xlsx)",)))
        if not path:
            return {"ok": False, "cancelled": True}
        try:
            res = self._store.import_omni_charges(path)
        except PermissionError:
            return {"ok": False, "error": "That file is open in Excel. Close it and try again."}
        except Exception as exc:
            return {"ok": False, "error": f"Could not read that file: {exc}"}
        return self._ok(**res)

    def export_omni(self) -> dict[str, Any]:
        name = f"Omni service charge upload {self._store.settings['charge_year']} - {dt.date.today():%Y-%m-%d}.xlsx"
        target = EXPORT_DIR / name
        if self._window is not None:
            EXPORT_DIR.mkdir(parents=True, exist_ok=True)
            chosen = _first(self._window.create_file_dialog(
                webview.SAVE_DIALOG, directory=str(EXPORT_DIR), save_filename=name,
                file_types=("Excel workbook (*.xlsx)",)))
            if not chosen:
                return {"ok": False, "cancelled": True}
            target = Path(chosen)
            if target.suffix.lower() != ".xlsx":
                target = target.with_suffix(".xlsx")
        try:
            saved, warnings = self._store.export_omni_upload(target)
        except PermissionError:
            return {"ok": False, "error": "That file is open in Excel. Close it and try again."}
        return {"ok": True, "path": str(saved), "warnings": warnings}

    def open_folder(self) -> dict[str, Any]:
        os.startfile(str(APP_ROOT))  # type: ignore[attr-defined]
        return {"ok": True}


WINDOW_TITLE = "FairShare"
MUTEX = "Local\\FairShare_SingleInstance"


def _single_instance() -> bool:
    if not sys.platform.startswith("win"):
        return True
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    handle = k32.CreateMutexW(None, False, MUTEX)
    if k32.GetLastError() == 183:
        hwnd = u32.FindWindowW(None, WINDOW_TITLE)
        if hwnd:
            if u32.IsIconic(hwnd):
                u32.ShowWindow(hwnd, 9)
            u32.SetForegroundWindow(hwnd)
        if handle:
            k32.CloseHandle(handle)
        return False
    return True


def main() -> None:
    if sys.platform.startswith("win"):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    if not _single_instance():
        sys.exit(0)
    store = Store()
    api = Api(store)
    window = webview.create_window(
        title=WINDOW_TITLE, url=str(_resource_dir() / "index.html"), js_api=api,
        width=1440, height=900, min_size=(1100, 700), background_color="#f5f5f7", text_select=True)
    api.attach_window(window)
    webview.start(debug=False, gui="edgechromium")


if __name__ == "__main__":
    main()
