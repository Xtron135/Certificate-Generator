"""CSV / Excel / Google Sheets import with automatic column-mapping suggestions."""
from __future__ import annotations

import csv
import datetime
import io
import re
import urllib.error
import urllib.request
from typing import Any

from .participants import _find_id, _letters
from .util import UserError, log

MAX_ROWS = 100_000

NAME_HEADERS = re.compile(r"\b(name|nama|full\s*name|participant|peserta|student|attendee|recipient|pelajar)\b", re.I)
ID_HEADERS = re.compile(r"\b(ic|nric|my\s?kad|id|identification|passport|no\.?\s*k/?p|kad\s*pengenalan|ic\s*no|ic\s*number)\b", re.I)
CERT_HEADERS = re.compile(r"\b(cert(ificate)?\s*(no|number|id)|serial)\b", re.I)
EXCLUDE_NAME = re.compile(r"\b(company|organi[sz]ation|school|course|program|syarikat|email|file)\b", re.I)


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16"):
        try:
            text = data.decode(enc)
            if enc == "utf-16" and not data[:2] in (b"\xff\xfe", b"\xfe\xff"):
                continue
            return text
        except UnicodeDecodeError:
            continue
    for enc in ("cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise UserError("The file's text encoding could not be recognised. Save it as 'CSV UTF-8'.")


def _cell_to_str(v: Any, number_format: str | None = None) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, float):
        if v.is_integer():
            v = int(v)
        else:
            return repr(v)
    if isinstance(v, int):
        s = str(v)
        # Respect zero-padded number formats like "000000000000" so leading zeros shown in Excel are kept.
        if number_format and re.fullmatch(r"0+", number_format.strip()):
            s = s.zfill(len(number_format.strip()))
        return s
    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.strftime("%d/%m/%Y")
    return str(v).strip()


def _detect_header(rows: list[list[str]]) -> bool:
    if not rows:
        return False
    first = rows[0]
    if any(NAME_HEADERS.search(c) or ID_HEADERS.search(c) for c in first if c):
        return True
    # header if first row has no ID-like/numeric values while later rows do
    if len(rows) > 1:
        first_numeric = sum(1 for c in first if re.search(r"\d{5,}", c))
        later_numeric = sum(1 for c in rows[1] if re.search(r"\d{5,}", c))
        return first_numeric == 0 and later_numeric > 0
    return False


def suggest_mapping(header: list[str], rows: list[list[str]]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    sample = rows[:200]
    name_col = id_col = cert_col = None
    for i, h in enumerate(header):
        if cert_col is None and CERT_HEADERS.search(h or ""):
            cert_col = i
        elif id_col is None and ID_HEADERS.search(h or ""):
            id_col = i
        elif name_col is None and NAME_HEADERS.search(h or "") and not EXCLUDE_NAME.search(h or ""):
            name_col = i
    ncol = len(header)

    def vals(i):
        return [r[i] for r in sample if i < len(r) and str(r[i]).strip()]

    if id_col is None:
        best, score = None, 0.0
        for i in range(ncol):
            if i in (name_col, cert_col):
                continue
            v = vals(i)
            if not v:
                continue
            s = sum(1 for x in v if _find_id(x)[0] and _letters(x) <= 3) / len(v)
            if s > score:
                best, score = i, s
        if score >= 0.6:
            id_col = best
    if name_col is None:
        best, score = None, 0.0
        for i in range(ncol):
            if i in (id_col, cert_col):
                continue
            v = vals(i)
            if not v:
                continue
            s = sum(_letters(x) for x in v) / len(v)
            s -= 50 * sum(1 for x in v if "@" in x) / len(v)
            s -= 30 * sum(1 for x in v if any(c.isdigit() for c in x)) / len(v)
            if s > score:
                best, score = i, s
        if score > 3:
            name_col = best
    for i in range(ncol):
        mapping[str(i)] = ("name" if i == name_col else "id" if i == id_col else "certNo" if i == cert_col else "ignore")
    return mapping


def _table_result(sheets: list[dict[str, Any]], source: str) -> dict[str, Any]:
    for s in sheets:
        rows = s.pop("_rows")
        has_header = _detect_header(rows)
        header = rows[0] if has_header and rows else [f"Column {i+1}" for i in range(max((len(r) for r in rows), default=0))]
        data = rows[1:] if has_header else rows
        ncol = max([len(header)] + [len(r) for r in data[:1000]]) if (header or data) else 0
        header = list(header) + [f"Column {i+1}" for i in range(len(header), ncol)]
        header = [h if h else f"Column {i+1}" for i, h in enumerate(header)]
        data = [list(r) + [""] * (ncol - len(r)) for r in data if any(str(c).strip() for c in r)]
        s.update({"header": header, "rows": data, "rowCount": len(data), "hasHeader": has_header,
                  "mapping": suggest_mapping(header, data)})
    return {"source": source, "sheets": sheets}


def read_csv(data: bytes, filename: str = "data.csv") -> dict[str, Any]:
    text = _decode(data)
    sample = text[:20000]
    delim = ","
    try:
        delim = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {d: sample.count(d) for d in (",", ";", "\t", "|")}
        delim = max(counts, key=counts.get) if any(counts.values()) else ","
    try:
        rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), delimiter=delim)]
    except csv.Error as exc:
        raise UserError("This CSV file is malformed and could not be read.", str(exc))
    if len(rows) > MAX_ROWS:
        raise UserError(f"The file has more than {MAX_ROWS:,} rows.")
    return _table_result([{"name": filename, "_rows": rows, "delimiter": delim}], "csv")


def read_excel(data: bytes, filename: str) -> dict[str, Any]:
    ext = filename.lower().rsplit(".", 1)[-1]
    sheets = []
    if ext in ("xlsx", "xlsm"):
        try:
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as exc:
            raise UserError("This Excel file could not be opened. It may be corrupted or password-protected.", str(exc))
        for ws in wb.worksheets:
            rows = []
            for row in ws.iter_rows():
                vals = []
                for c in row:
                    fmt = getattr(c, "number_format", None)
                    vals.append(_cell_to_str(getattr(c, "value", None), fmt))
                while vals and vals[-1] == "":
                    vals.pop()
                rows.append(vals)
                if len(rows) > MAX_ROWS:
                    raise UserError(f"Sheet '{ws.title}' has more than {MAX_ROWS:,} rows.")
            while rows and not any(rows[-1]):
                rows.pop()
            sheets.append({"name": ws.title, "_rows": rows})
        wb.close()
    elif ext == "xls":
        try:
            import xlrd  # type: ignore
        except ImportError:
            raise UserError("Reading old .xls files needs the 'xlrd' package. Save the file as .xlsx or CSV instead.")
        try:
            book = xlrd.open_workbook(file_contents=data)
        except Exception as exc:
            raise UserError("This .xls file could not be opened.", str(exc))
        for sh in book.sheets():
            rows = []
            for r in range(sh.nrows):
                vals = []
                for c in range(sh.ncols):
                    cell = sh.cell(r, c)
                    v = cell.value
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        try:
                            v = xlrd.xldate.xldate_as_datetime(v, book.datemode)
                        except Exception:
                            pass
                    vals.append(_cell_to_str(v))
                rows.append(vals)
            sheets.append({"name": sh.name, "_rows": rows})
    else:
        raise UserError("Unsupported spreadsheet type. Use .xlsx, .xls or .csv.")
    if not sheets:
        raise UserError("The workbook contains no worksheets.")
    return _table_result(sheets, "excel")


def read_file(filename: str, data: bytes) -> dict[str, Any]:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in ("csv", "txt", "tsv"):
        return read_csv(data, filename)
    if ext in ("xlsx", "xlsm", "xls"):
        return read_excel(data, filename)
    raise UserError("Unsupported file type. Please upload a .csv, .xlsx or .xls file.")


# --------------------------------------------------------------------------- Google Sheets
def google_sheet_csv_url(url: str) -> str:
    url = (url or "").strip()
    if not url.startswith("https://docs.google.com/spreadsheets/"):
        raise UserError("That doesn't look like a Google Sheets link. It should start with https://docs.google.com/spreadsheets/")
    gid = None
    m = re.search(r"[#&?]gid=(\d+)", url)
    if m:
        gid = m.group(1)
    m = re.search(r"/spreadsheets/d/e/([\w-]+)", url)
    if m:  # published to web
        base = f"https://docs.google.com/spreadsheets/d/e/{m.group(1)}/pub?output=csv"
        return base + (f"&gid={gid}" if gid else "")
    m = re.search(r"/spreadsheets/d/([\w-]+)", url)
    if not m:
        raise UserError("Could not find the spreadsheet ID in this link.")
    base = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv"
    return base + (f"&gid={gid}" if gid else "")


PRIVATE_HELP = ("This Google Sheet is private, so it can't be read without signing in. Either:\n"
                "• In Google Sheets choose Share → General access → 'Anyone with the link' (Viewer), then try again; or\n"
                "• Choose File → Download → Comma-separated values (.csv) or Microsoft Excel (.xlsx) and upload the file here.")


def fetch_google_sheet(url: str, opener=None) -> dict[str, Any]:
    csv_url = google_sheet_csv_url(url)
    req = urllib.request.Request(csv_url, headers={"User-Agent": "CertificateStudio/1.0"})
    try:
        op = opener or urllib.request.urlopen
        with op(req, timeout=25) as r:
            ctype = r.headers.get("Content-Type", "") if hasattr(r, "headers") else ""
            data = r.read(20 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 404):
            raise UserError(PRIVATE_HELP, f"HTTP {exc.code} for {csv_url}")
        raise UserError("Google Sheets returned an error. Try again later or download the sheet as CSV.", f"HTTP {exc.code}")
    except Exception as exc:
        raise UserError("Could not connect to Google Sheets. Check your internet connection, or download the sheet "
                        "as CSV/Excel and upload it instead.", str(exc))
    head = data[:600].lower()
    if "text/html" in ctype or b"<html" in head or b"<!doctype html" in head:
        raise UserError(PRIVATE_HELP, "received HTML (sign-in page) instead of CSV")
    log.info("google sheet imported (%d bytes)", len(data))
    res = read_csv(data, "Google Sheet")
    res["source"] = "google"
    return res
