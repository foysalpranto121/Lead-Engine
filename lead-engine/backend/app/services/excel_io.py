"""Spreadsheet files in and out: every cell is read as plain text, and written back so that nothing
turns into a formula or a number (phones stay text)."""

import csv
import io
import json
import re
import zipfile
from datetime import UTC, date, datetime, time
from pathlib import PurePath

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font

Tabs = dict[str, list[list[str]]]

MAX_UPLOAD = 20 * 1024 * 1024
MAX_UNZIPPED = 300 * 1024 * 1024  # an .xlsx is a zip: refuse ones that blow up when opened
MAX_CELLS = 3_000_000
MAX_CELL_TEXT = 32767  # Excel's limit per cell


class FileError(ValueError):
    """The file can't be used; `code` is turned into text by the frontend."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def iso(dt: datetime) -> str:
    """Like the Sheet: 2026-12-01T17:41:26.826Z."""
    dt = dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def cell_text(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() else repr(v)
    if isinstance(v, datetime):
        return iso(v)
    if isinstance(v, (date, time)):
        return v.isoformat()
    return str(v).strip()


def _trim(rows: list[list[str]]) -> list[list[str]]:
    """Drops empty cells at the end of each row and empty rows at the end (row numbers stay right)."""
    out = []
    for r in rows:
        while r and r[-1] == "":
            r = r[:-1]
        out.append(r)
    while out and not out[-1]:
        out.pop()
    return out


def read_xlsx(content: bytes) -> Tabs:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNZIPPED:
                raise FileError("file_too_large")
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except FileError:
        raise
    except Exception as exc:  # not a real .xlsx (or a damaged one)
        raise FileError("file_unreadable") from exc
    tabs: Tabs = {}
    cells = 0
    try:
        for ws in wb.worksheets:
            ws.reset_dimensions()  # some writers store wrong sizes; read what is really there
            rows = []
            for row in ws.iter_rows(values_only=True):
                cells += len(row)
                if cells > MAX_CELLS:
                    raise FileError("file_too_large")
                rows.append([cell_text(v) for v in row])
            tabs[ws.title] = _trim(rows)
    finally:
        wb.close()
    return tabs


def read_csv(content: bytes, filename: str) -> Tabs:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("cp1252", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    if sum(len(r) for r in rows) > MAX_CELLS:
        raise FileError("file_too_large")
    return {PurePath(filename).stem or "sheet": _trim(rows)}


def read_snapshot(content: bytes) -> Tabs:
    """LEAD ENGINE's own copy of the Google Sheet (saved through n8n): {"tabs": {name: rows}}."""
    try:
        data = json.loads(content)
        raw = data["tabs"]
        return {str(name): _trim([[cell_text(v) for v in row] for row in rows]) for name, rows in raw.items()}
    except (ValueError, KeyError, TypeError) as exc:
        raise FileError("file_unreadable") from exc


def read_any(filename: str, content: bytes) -> tuple[str, Tabs]:
    """(kind, tabs) for an uploaded file."""
    if len(content) > MAX_UPLOAD:
        raise FileError("file_too_large")
    ext = PurePath(filename).suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        return "xlsx", read_xlsx(content)
    if ext in (".csv", ".txt"):
        return "csv", read_csv(content, filename)
    if ext == ".json":
        return "sheet", read_snapshot(content)
    raise FileError("file_type")


def _clean(v: object) -> object:
    if isinstance(v, str):
        v = ILLEGAL_CHARACTERS_RE.sub("", v)
        if len(v) > MAX_CELL_TEXT:
            v = v[:MAX_CELL_TEXT]
    return v


_BAD_TITLE = re.compile(r"[\\*?:/\[\]]")


def _sheet_title(title: str, used: set[str]) -> str:
    """Excel's rules: at most 31 characters, none of \\ * ? : / [ ], no quote at either end, unique."""
    base = _BAD_TITLE.sub("_", str(title)).strip().strip("'")[:31] or "sheet"
    name, n = base, 2
    while name.lower() in used:
        suffix = f" ({n})"
        name, n = base[: 31 - len(suffix)] + suffix, n + 1
    used.add(name.lower())
    return name


def _text_cell(ws, v: object) -> WriteOnlyCell:
    v = _clean(v)
    c = WriteOnlyCell(ws, value=v)
    if isinstance(v, str) and v.startswith("="):  # text, never a formula
        c.data_type = "s"
    return c


def write_xlsx(sheets: list[tuple[str, list[str], list[list]]], text_columns: frozenset[str] = frozenset()) -> bytes:
    """One worksheet per (title, header, rows). Text that starts with '=' stays text, never a formula."""
    wb = Workbook(write_only=True)
    bold = Font(bold=True)
    used: set[str] = set()
    for title, header, rows in sheets:
        ws = wb.create_sheet(title=_sheet_title(title, used))
        ws.freeze_panes = "A2"
        text_idx = {i for i, h in enumerate(header) if h in text_columns}
        head = []
        for h in header:
            c = _text_cell(ws, h)
            c.font = bold
            head.append(c)
        ws.append(head)
        for row in rows:
            out = []
            for i, v in enumerate(row):
                c = _text_cell(ws, v)
                if i in text_idx:
                    c.number_format = "@"
                out.append(c)
            ws.append(out)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


_RISKY_START = ("=", "+", "-", "@", "\t", "\r")


def write_csv(header: list[str], rows: list[list]) -> bytes:
    """UTF-8 with a BOM (so Excel shows Bengali right). Text that a spreadsheet could run as a formula
    gets a leading apostrophe."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for row in rows:
        w.writerow(["'" + v if isinstance(v, str) and v.startswith(_RISKY_START) else ("" if v is None else v) for v in row])
    return ("﻿" + buf.getvalue()).encode("utf-8")
