"""Deterministic participant data parsing, name/ID normalisation and validation.

AI (optional, see ``ai.py``) only assists with ambiguous input; everything here is
rule-based so that personal data never has to leave the computer.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from .util import new_id

# --------------------------------------------------------------------------- patterns
MYKAD_RE = re.compile(r"(?<![\w])(\d{6})[\s-]?(\d{2})[\s-]?(\d{4})(?![\w-])")
PASSPORT_RE = re.compile(r"(?<![\w])([A-Z]{1,2}\d{6,9}[A-Z]?)(?![\w])")
GENERIC_ID_RE = re.compile(r"(?<![\w@.])([A-Z]{0,4}[-/]?\d[\d\-/]{3,}\d[A-Z]?)(?![\w@])", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)
PHONE_RE = re.compile(r"(?:\+?6?0)1\d[\s-]?\d{3,4}[\s-]?\d{4}\b|\+\d{1,3}[\s-]?\d{2,4}[\s-]?\d{3,4}[\s-]?\d{3,4}")
WHATSAPP_PREFIX = re.compile(r"^\s*\[\d{1,2}[:.]\d{2}(?:\s?[AP]M)?,?\s*\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}\]\s*[^:]{1,40}:\s*", re.I)
TELEGRAM_PREFIX = re.compile(r"^\s*[^,\[\]]{1,40},\s*\[\d{1,2}[/.]\d{1,2}[/.]\d{2,4} \d{1,2}:\d{2}(?: ?[AP]M)?\]\s*", re.I)
LIST_MARKER = re.compile(r"^\s*(?:[-*•·▪►◦‣–—>]+\s*|\(?\d{1,4}[.)]\s+|\(?[a-z][.)]\s+|#\d+\s+|No\.?\s*\d+[.):]?\s+)", re.I)
ID_LABEL = re.compile(r"\b(?:ic|nric|my\s?kad|no\.?\s*k/?p|kad\s+pengenalan|id|identification(?:\s+number)?|passport)"
                      r"(?:\s*(?:no\.?|number|num|#))?\s*[:#=]\s*", re.I)
ID_LABEL_TAIL = re.compile(r"(?:^|\s|[,;(\[])(?:ic|nric|my\s?kad|no\.?\s*k/?p|id|passport)(?:\s*(?:no\.?|number))?\s*[:#=.-]?\s*$", re.I)
HEADING_WORDS = re.compile(r"\b(participants?|attendees?|list|senarai|peserta|names|students|delegates|registrations?|class|batch|group|kumpulan)\b", re.I)
NAME_LABEL = re.compile(r"\b(?:name|nama|full\s*name|participant|peserta)\s*[:=-]\s*", re.I)
HEADER_WORDS = {"name", "names", "nama", "id", "ic", "no", "number", "nric", "mykad", "participant", "participants",
                "peserta", "senarai", "list", "of", "attendees", "attendee", "student", "students", "full", "ic/passport",
                "passport", "identification", "kad", "pengenalan", "no.", "bil", "bil.", "s/n", "sn", "num", "#",
                "kp", "no.kp", "no_kp", "nama_peserta", "email", "phone", "company", "remarks", "and", "&", "/"}
SEPARATORS = re.compile(r"\s*(?:\t|\||;|,|\s[-–—]\s|:\s|=)\s*")


# --------------------------------------------------------------------------- normalisation
def normalize_name(raw: str, uppercase: bool = True) -> str:
    s = unicodedata.normalize("NFC", raw or "")
    s = s.replace(" ", " ")
    s = re.sub(r"\s+", " ", s).strip()
    s = s.strip(" ,;:|-–—\t[]{}\"*_").strip()
    if s.startswith("(") and s.endswith(")"):
        s = s[1:-1].strip()
    # drop wrapping quotes but keep apostrophes that belong to the name (e.g. O'Brien)
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1].strip()
    if uppercase:
        s = s.upper()
    return s


def digits_only(raw: str) -> str:
    return re.sub(r"\D", "", raw or "")


def format_mykad(raw: str) -> str | None:
    d = re.sub(r"[\s-]", "", raw or "")
    if re.fullmatch(r"\d{12}", d):
        return f"{d[:6]}-{d[6:8]}-{d[8:]}"
    return None


def apply_custom_pattern(raw: str, pattern: str) -> str | None:
    """Pattern: '#' = one character from the input (letters/digits); other chars are literals."""
    chars = re.sub(r"[^A-Za-z0-9]", "", raw or "")
    slots = pattern.count("#")
    if not pattern or slots == 0 or len(chars) != slots:
        return None
    it = iter(chars)
    return "".join(next(it) if c == "#" else c for c in pattern)


def detect_id_type(raw: str) -> str:
    if not raw:
        return "none"
    if format_mykad(raw):
        return "mykad"
    if PASSPORT_RE.fullmatch(raw.strip().upper()):
        return "passport"
    return "other"


def normalize_id(raw: Any, mode: str = "mykad", custom_pattern: str = "") -> tuple[str, str, list[str]]:
    """Return (formatted_id, id_type, flags). IDs are always strings; never truncated or invented."""
    if raw is None:
        raw = ""
    s = str(raw)
    s = unicodedata.normalize("NFC", s).replace(" ", " ").strip()
    flags: list[str] = []
    if not s:
        return "", "none", ["missing_id"]
    id_type = detect_id_type(s)
    if mode == "preserve":
        return s, id_type, flags
    if mode == "none":
        plain = re.sub(r"[\s-]", "", s)
        return plain, id_type, flags
    if mode == "custom":
        out = apply_custom_pattern(s, custom_pattern)
        if out is None:
            return s, id_type, ["id_pattern_mismatch"]
        return out, id_type, flags
    # default: Malaysian IC auto-format
    mk = format_mykad(s)
    if mk:
        mm = int(mk[2:4])
        dd = int(mk[4:6])
        if not (1 <= mm <= 12 and 1 <= dd <= 31):
            flags.append("ic_unusual_date")
        return mk, "mykad", flags
    d = digits_only(s)
    if re.fullmatch(r"[\d\s-]+", s) and len(d) == 11:
        flags.append("possible_lost_leading_zero")
    elif re.fullmatch(r"[\d\s-]+", s) and len(d) != 12:
        flags.append("id_not_12_digits")
    elif id_type == "other":
        flags.append("id_unrecognised_format")
    return s, id_type, flags


def make_record(name: str, id_raw: str, opts: dict[str, Any], confidence: float = 1.0, source: str = "",
                extra: dict[str, Any] | None = None, flags: list[str] | None = None) -> dict[str, Any]:
    uppercase = opts.get("uppercase", True)
    mode = opts.get("idFormat", "mykad")
    nm = normalize_name(name, uppercase)
    idv, idt, idflags = normalize_id(id_raw, mode, opts.get("customPattern", ""))
    fl = list(flags or []) + idflags
    if not nm:
        fl.append("missing_name")
    return {
        "uid": new_id("r"),
        "name": nm,
        "idNumber": idv,
        "idType": idt,
        "originalName": (name or "").strip(),
        "originalId": "" if id_raw is None else str(id_raw).strip(),
        "extra": extra or {},
        "certNo": "",
        "overrides": {},
        "confidence": round(confidence, 2),
        "flags": sorted(set(fl)),
        "source": source,
    }


# --------------------------------------------------------------------------- text parsing
def _clean_line(line: str) -> str:
    line = line.replace(" ", " ").replace("​", "")
    line = WHATSAPP_PREFIX.sub("", line)
    line = TELEGRAM_PREFIX.sub("", line)
    return line.rstrip()


def _strip_marker(line: str) -> str:
    m = LIST_MARKER.match(line)
    if m:
        rest = line[m.end():]
        # don't strip if what we removed was actually the start of an ID (e.g. "010203-04-5678")
        if not re.match(r"^\d{2,}", line.strip()) or re.match(r"^\s*\(?\d{1,4}[.)]\s", line):
            return rest
    return line


def _is_header_line(line: str) -> bool:
    words = [w for w in re.split(r"[\s|,;:\t()\[\]+=]+", line.lower()) if w]
    if not words:
        return True
    return all(w.strip(".:-_") in HEADER_WORDS or not w.strip(".:-_") for w in words) and len(words) <= 8


def _find_id(text: str) -> tuple[str | None, tuple[int, int] | None, float]:
    """Find the most likely ID in text. Returns (id, span, confidence)."""
    for m in MYKAD_RE.finditer(text):
        return m.group(0), m.span(), 1.0
    tmp = text
    for rx in (EMAIL_RE, URL_RE):
        tmp = rx.sub(lambda mm: " " * len(mm.group(0)), tmp)
    phones = [m.span() for m in PHONE_RE.finditer(tmp)]
    m = PASSPORT_RE.search(tmp.upper())
    if m:
        return text[m.start():m.end()], m.span(), 0.85
    for m in GENERIC_ID_RE.finditer(tmp):
        if any(a <= m.start() < b for a, b in phones):
            continue
        val = m.group(1)
        if len(digits_only(val)) >= 5:
            return text[m.start(1):m.end(1)], m.span(1), 0.75
    if phones:
        a, b = phones[0]
        return None, None, 0.0
    return None, None, 0.0


def _letters(s: str) -> int:
    return sum(1 for c in s if c.isalpha())


def _name_from_rest(rest: str) -> tuple[str, dict[str, str], float]:
    """Pick the name-like segment from the text that remains after removing the ID."""
    extra: dict[str, str] = {}
    rest = ID_LABEL.sub(" ", rest)
    rest = ID_LABEL_TAIL.sub(" ", rest)
    rest = NAME_LABEL.sub("", rest)
    emails = EMAIL_RE.findall(rest)
    if emails:
        extra["Email"] = emails[0]
    rest = EMAIL_RE.sub(" ", rest)
    rest = URL_RE.sub(" ", rest)
    phones = PHONE_RE.findall(rest)
    if phones:
        extra["Phone"] = phones[0].strip()
    rest = PHONE_RE.sub(" ", rest)
    rest = re.sub(r"[()\[\]{}<>]", " ", rest)
    segs = [s.strip(" -–—:;,|=\t.") for s in SEPARATORS.split(rest)]
    segs = [s for s in segs if s and _letters(s) > 0]
    if not segs:
        return "", extra, 0.0
    # Name = segment with most letters and no digits; others become extra info.
    scored = sorted(segs, key=lambda s: (any(c.isdigit() for c in s), -_letters(s)))
    name = scored[0]
    others = [s for s in segs if s is not name]
    # "Surname, Given" style: two alphabetic comma-separated parts -> keep together as typed
    if (len(segs) == 2 and len(others) == 1 and "," in rest and not any(c.isdigit() for c in others[0])
            and len(others[0].split()) == 1 and segs.index(name) == 0):
        return f"{name}, {others[0]}", extra, 0.8
    if others:
        extra["Notes"] = "; ".join(others)
    conf = 1.0 if not others else 0.85
    if any(c.isdigit() for c in name):
        conf = 0.5
    return name, extra, conf


def _split_cells(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


_SEP_ROW = re.compile(r"^\s*[|+]?\s*:?-{2,}:?\s*([|+]\s*:?-{2,}:?\s*)*[|+]?\s*$")
_ASCII_BORDER = re.compile(r"^\s*\+[-=+]+\+\s*$")


def _header_role(cell: str) -> str | None:
    c = cell.lower().strip()
    c2 = re.sub(r"[^a-z/ ]", " ", c)
    if re.search(r"\b(name|nama|participant|peserta|attendee|student|recipient)\b", c2) and not re.search(r"\b(company|organi[sz]ation|course|school)\b", c2):
        return "name"
    if re.search(r"\b(ic|nric|mykad|id|identification|passport|kp|k/p|pengenalan)\b", c2):
        return "id"
    if re.search(r"\b(cert|certificate|serial)\b", c2):
        return "cert"
    if re.fullmatch(r"(no|bil|#|s/n|sn|num|number)\.?", c.strip()):
        return "index"
    return None


def _rows_to_records(rows: list[list[str]], opts: dict[str, Any], source: str) -> list[dict[str, Any]]:
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return []
    header = rows[0]
    roles = [_header_role(c) for c in header]
    has_header = any(r in ("name", "id") for r in roles)
    data = rows[1:] if has_header else rows
    ncol = max(len(r) for r in rows)
    if not has_header:
        roles = [None] * ncol
    # content-based detection when headers are missing/ambiguous
    def col_vals(i):
        return [r[i] for r in data if i < len(r) and r[i].strip()]
    if "id" not in roles:
        best, best_score = None, 0.0
        for i in range(ncol):
            if roles[i] in ("name", "index"):
                continue
            vals = col_vals(i)
            if not vals:
                continue
            score = sum(1 for v in vals if _find_id(v)[0] and _letters(v) <= 3) / len(vals)
            if score > best_score:
                best, best_score = i, score
        if best is not None and best_score >= 0.5:
            roles[best] = "id"
    if "name" not in roles:
        best, best_score = None, 0.0
        for i in range(ncol):
            if roles[i] is not None:
                continue
            vals = col_vals(i)
            if not vals:
                continue
            score = sum(_letters(v) for v in vals) / len(vals) - 5 * sum(1 for v in vals if "@" in v) / len(vals)
            if score > best_score:
                best, best_score = i, score
        if best is not None:
            roles[best] = "name"
    out = []
    for r in data:
        r = r + [""] * (ncol - len(r))
        name = next((r[i] for i in range(ncol) if roles[i] == "name"), "")
        idv = next((r[i] for i in range(ncol) if roles[i] == "id"), "")
        cert = next((r[i] for i in range(ncol) if roles[i] == "cert"), "")
        extra = {}
        if has_header:
            for i in range(ncol):
                if roles[i] is None and r[i].strip():
                    extra[header[i].strip() or f"Column {i+1}"] = r[i].strip()
        if not name.strip() and not idv.strip():
            continue
        rec = make_record(name, idv, opts, 0.95 if has_header else 0.85, source, extra)
        if cert.strip():
            rec["certNo"] = cert.strip()
        out.append(rec)
    return out


def _parse_table_block(lines: list[str], opts: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for ln in lines:
        if _SEP_ROW.match(ln) or _ASCII_BORDER.match(ln) or not ln.strip():
            continue
        rows.append(_split_cells(ln))
    return _rows_to_records(rows, opts, "table")


def _looks_delimited(lines: list[str], delim: str) -> bool:
    counts = [ln.count(delim) for ln in lines if ln.strip()]
    return len(counts) >= 2 and min(counts) >= 1 and max(counts) == min(counts) and (delim == "\t" or counts[0] >= 2)


def parse_text(text: str, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse free-form participant text. Returns {records, warnings, unparsed}."""
    opts = opts or {}
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = [_clean_line(l) for l in text.split("\n")]
    records: list[dict[str, Any]] = []
    warnings: list[str] = []
    unparsed: list[str] = []

    # 1) Whole input is a markdown / ASCII table?
    nonempty = [l for l in raw_lines if l.strip()]
    if not nonempty:
        return {"records": [], "warnings": ["No text to parse."], "unparsed": []}
    table_lines = [l for l in nonempty if l.strip().startswith(("|", "+"))]
    if len(table_lines) >= max(2, int(0.6 * len(nonempty))):
        recs = _parse_table_block(table_lines, opts)
        others = [l for l in nonempty if l not in table_lines]
        if others:
            sub = parse_text("\n".join(others), opts)
            recs += sub["records"]
            unparsed += sub["unparsed"]
        return {"records": recs, "warnings": warnings, "unparsed": unparsed, "format": "table"}

    # 2) Spreadsheet paste (tabs) or consistent CSV-ish text
    for delim in ("\t", ";"):
        if _looks_delimited(nonempty, delim):
            rows = [[c.strip() for c in l.split(delim)] for l in nonempty]
            return {"records": _rows_to_records(rows, opts, "delimited"), "warnings": warnings, "unparsed": [], "format": "delimited"}
    if _looks_delimited(nonempty, ",") and _header_role(nonempty[0].split(",")[0]) is not None:
        import csv, io
        rows = list(csv.reader(io.StringIO("\n".join(nonempty))))
        return {"records": _rows_to_records(rows, opts, "csv"), "warnings": warnings, "unparsed": [], "format": "csv"}

    # 3) Line-based parsing with name/ID pairing across lines
    pending: dict[str, Any] | None = None   # name waiting for an ID on following line
    pending_id: str | None = None           # ID waiting for a name (ID-first two-line format)

    def flush_pending(reason_flag: str | None = "missing_id"):
        nonlocal pending
        if pending is not None:
            records.append(make_record(pending["name"], "", opts, 0.6, "text", pending["extra"],
                                       [reason_flag] if reason_flag else None))
            pending = None

    for idx, raw in enumerate(raw_lines):
        line = raw.strip()
        if not line:
            continue
        if _SEP_ROW.match(line) or _ASCII_BORDER.match(line):
            continue
        line = _strip_marker(line).strip()
        if not line:
            continue
        if _is_header_line(line) and not _find_id(line)[0]:
            continue
        if line.endswith(":") and HEADING_WORDS.search(line) and not _find_id(line)[0]:
            continue  # e.g. "Participants for Robotics Workshop:"
        idv, span, idconf = _find_id(line)
        if idv:
            rest = (line[:span[0]] + " " + line[span[1]:]).strip()
            name, extra, nconf = _name_from_rest(rest)
            if name:
                flush_pending()
                if pending_id:
                    records.append(make_record("", pending_id, opts, 0.4, "text", flags=["missing_name"]))
                    pending_id = None
                records.append(make_record(name, idv, opts, min(idconf, nconf or 1.0), "text", extra))
            elif pending is not None:
                records.append(make_record(pending["name"], idv, opts, min(idconf, 0.95), "text", pending["extra"]))
                pending = None
            else:
                if pending_id:
                    records.append(make_record("", pending_id, opts, 0.4, "text", flags=["missing_name"]))
                pending_id = idv
            continue
        # no ID on this line
        name_line = line.rstrip(":").strip()
        name, extra, nconf = _name_from_rest(name_line)
        if not name:
            unparsed.append(raw)
            continue
        if pending_id is not None and pending is None:
            records.append(make_record(name, pending_id, opts, 0.8, "text", extra))
            pending_id = None
            continue
        flush_pending()
        pending = {"name": name, "extra": extra}
    flush_pending()
    if pending_id:
        records.append(make_record("", pending_id, opts, 0.4, "text", flags=["missing_name"]))
    if unparsed:
        warnings.append(f"{len(unparsed)} line(s) could not be interpreted and were not imported. Review them below.")
    return {"records": records, "warnings": warnings, "unparsed": unparsed, "format": "lines"}


# --------------------------------------------------------------------------- validation
FLAG_TEXT = {
    "missing_name": ("error", "Name is missing"),
    "missing_id": ("warning", "ID number is missing"),
    "id_not_12_digits": ("warning", "ID is not 12 digits – kept as entered"),
    "possible_lost_leading_zero": ("warning", "11-digit ID – a spreadsheet may have removed a leading zero"),
    "id_unrecognised_format": ("info", "ID is not a Malaysian IC – kept as entered"),
    "id_pattern_mismatch": ("warning", "ID does not match the custom pattern"),
    "ic_unusual_date": ("info", "IC birth date part looks unusual"),
    "duplicate_id": ("warning", "Duplicate ID number"),
    "duplicate_name": ("info", "Duplicate name"),
    "duplicate_record": ("warning", "Duplicate record (same name and ID)"),
    "long_name": ("info", "Very long name – check it fits"),
    "unexpected_chars": ("warning", "Name contains unexpected characters"),
    "low_confidence": ("warning", "Parsed with low confidence – please check"),
}

_ALLOWED_NAME = re.compile(r"^[\w\s'’.\-@/(),&]+$", re.UNICODE)


def validate(records: list[dict[str, Any]], opts: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Recompute dynamic flags (duplicates, long names...) while keeping parse-time flags."""
    opts = opts or {}
    keep = {"possible_lost_leading_zero", "ic_unusual_date", "id_not_12_digits", "id_unrecognised_format", "id_pattern_mismatch"}
    ids: dict[str, int] = {}
    names: dict[str, int] = {}
    pairs: dict[tuple, int] = {}
    for r in records:
        k = re.sub(r"[\s-]", "", r.get("idNumber") or "").upper()
        if k:
            ids[k] = ids.get(k, 0) + 1
        n = (r.get("name") or "").strip().upper()
        if n:
            names[n] = names.get(n, 0) + 1
        pairs[(n, k)] = pairs.get((n, k), 0) + 1
    for r in records:
        fl = {f for f in r.get("flags", []) if f in keep}
        # re-evaluate the ID-related flags from current value (user may have edited)
        idv, _t, idflags = normalize_id(r.get("idNumber"), "preserve")
        if r.get("idNumber"):
            mode = opts.get("idFormat", "mykad")
            _v, _t2, f2 = normalize_id(r.get("idNumber"), mode if mode != "custom" else "preserve")
            fl = {f for f in fl if f not in ("missing_id",)}
            fl |= {f for f in f2 if f != "ic_unusual_date"} | ({"ic_unusual_date"} & set(f2))
            if format_mykad(r["idNumber"]):
                fl -= {"id_not_12_digits", "possible_lost_leading_zero", "id_unrecognised_format"}
        else:
            fl = {"missing_id"}
        n = (r.get("name") or "").strip()
        if not n:
            fl.add("missing_name")
        else:
            if len(n) > 45:
                fl.add("long_name")
            if not _ALLOWED_NAME.match(n):
                fl.add("unexpected_chars")
        k = re.sub(r"[\s-]", "", r.get("idNumber") or "").upper()
        if pairs.get((n.upper(), k), 0) > 1:
            fl.add("duplicate_record")
        elif k and ids.get(k, 0) > 1:
            fl.add("duplicate_id")
        if n and names.get(n.upper(), 0) > 1 and "duplicate_record" not in fl:
            fl.add("duplicate_name")
        if (r.get("confidence") or 1) < 0.7:
            fl.add("low_confidence")
        r["flags"] = sorted(fl)
        sev = [FLAG_TEXT.get(f, ("info", f))[0] for f in fl]
        r["status"] = "error" if "error" in sev else "warning" if "warning" in sev else "ok"
    return records


def records_from_mapping(rows: list[list[Any]], header: list[str], mapping: dict[str, str], opts: dict[str, Any]) -> list[dict[str, Any]]:
    """Convert spreadsheet rows to records using a column mapping {column_index: target}.

    target is one of: name | id | certNo | ignore | extra
    """
    out = []
    for row in rows:
        name, idv, cert = "", "", ""
        extra: dict[str, str] = {}
        for ci_s, target in mapping.items():
            ci = int(ci_s)
            val = row[ci] if ci < len(row) else ""
            val = "" if val is None else str(val)
            if target == "name":
                name = (name + " " + val).strip() if name else val
            elif target == "id":
                idv = val
            elif target == "certNo":
                cert = val
            elif target == "extra":
                extra[header[ci] if ci < len(header) else f"Column {ci+1}"] = val
        if not name.strip() and not idv.strip():
            continue
        rec = make_record(name, idv, opts, 1.0, "sheet", extra)
        rec["certNo"] = cert.strip()
        out.append(rec)
    return out
