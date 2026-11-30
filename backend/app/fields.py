"""Dynamic field tokens such as {NAME}, {ID_NUMBER}, {COURSE_NAME}."""
from __future__ import annotations

import re
from typing import Any

TOKEN_RE = re.compile(r"\{([A-Za-z][A-Za-z0-9_ ]{0,40})\}")

ALIASES = {
    "PARTICIPANT_NAME": "NAME", "FULL_NAME": "NAME", "NAMA": "NAME", "STUDENT_NAME": "NAME", "RECIPIENT": "NAME",
    "IC_NUMBER": "ID_NUMBER", "IC": "ID_NUMBER", "NRIC": "ID_NUMBER", "MYKAD": "ID_NUMBER", "ID": "ID_NUMBER",
    "IC_NO": "ID_NUMBER", "NO_KP": "ID_NUMBER", "PASSPORT": "ID_NUMBER",
    "CERT_NO": "CERTIFICATE_NUMBER", "CERTIFICATE_NO": "CERTIFICATE_NUMBER", "CERT_NUMBER": "CERTIFICATE_NUMBER",
    "SERIAL": "CERTIFICATE_NUMBER", "CERT_ID": "CERTIFICATE_NUMBER",
    "COURSE": "COURSE_NAME", "WORKSHOP": "COURSE_NAME", "PROGRAM": "COURSE_NAME", "PROGRAMME": "COURSE_NAME",
    "EVENT": "COURSE_NAME", "TRAINING": "COURSE_NAME",
    "TARIKH": "DATE", "LOCATION": "VENUE", "TEMPAT": "VENUE", "SPEAKER": "TRAINER", "INSTRUCTOR": "TRAINER",
}

PARTICIPANT_KEYS = {"NAME", "ID_NUMBER", "CERTIFICATE_NUMBER", "INDEX"}


def norm_key(key: str) -> str:
    k = re.sub(r"\s+", "_", key.strip()).upper()
    return ALIASES.get(k, k)


def tokens_in(text: str | None) -> list[str]:
    if not text:
        return []
    return [norm_key(m.group(1)) for m in TOKEN_RE.finditer(text)]


def build_context(project: dict[str, Any], participant: dict[str, Any] | None, index: int = 0) -> dict[str, str]:
    ctx: dict[str, str] = {}
    for g in project.get("globals", []) or []:
        k = norm_key(g.get("key", ""))
        if k:
            ctx[k] = str(g.get("value") or "")
    if participant:
        for k, v in (participant.get("extra") or {}).items():
            ctx[norm_key(k)] = "" if v is None else str(v)
        ctx["NAME"] = participant.get("name") or ""
        ctx["ID_NUMBER"] = participant.get("idNumber") or ""
        ctx["CERTIFICATE_NUMBER"] = participant.get("certNo") or ""
    ctx["INDEX"] = str(index + 1)
    return ctx


def substitute(text: str | None, ctx: dict[str, str], missing: list[str] | None = None) -> str:
    if not text:
        return ""

    def rep(m: re.Match) -> str:
        k = norm_key(m.group(1))
        if k in ctx:
            v = ctx[k]
            if v == "" and missing is not None:
                missing.append(k)
            return v
        if missing is not None:
            missing.append(k)
        return ""

    return TOKEN_RE.sub(rep, text)


def element_is_dynamic(el: dict[str, Any]) -> bool:
    t = el.get("type")
    if t == "text":
        return bool(tokens_in(el.get("text")))
    if t in ("qr", "barcode"):
        return bool(tokens_in(el.get("content")))
    return False


def format_cert_number(fmt: str, seq: int, digits: int, year: int | None = None, prefix: str = "") -> str:
    import datetime
    y = year or datetime.date.today().year
    s = str(seq).zfill(max(1, int(digits or 1)))
    out = (fmt or "{PREFIX}{SEQ}")
    out = out.replace("{YYYY}", str(y)).replace("{YY}", str(y)[-2:]).replace("{SEQ}", s).replace("{PREFIX}", prefix or "")
    return out
