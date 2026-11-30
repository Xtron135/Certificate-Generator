"""Optional AI assistance.

* Local: Ollama (http://127.0.0.1:11434) — nothing leaves the computer.
* Cloud: any OpenAI-compatible endpoint — ONLY when the user configured it AND confirmed the
  data-transfer warning for the specific request.

Deterministic parsing (participants.py) is always the primary method; AI is a helper for messy input.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from .config import load_settings
from .participants import make_record, validate
from .util import UserError, log

PARSE_PROMPT = """You extract participant records from messy text for printing certificates.
Return ONLY JSON of the form {"participants":[{"name":"...","id":"..."}]}.
Rules: keep names exactly as written (do not translate or invent); "id" is the identification / IC / passport
number exactly as written, or "" if absent. Ignore headers, emails, phone numbers and commentary.
Do not drop people whose ID is missing. Do not invent people.
TEXT:
"""

ROLE_PROMPT = """You label text found on a certificate template. For each item return a role from:
title, subtitle, name, id, course, date, venue, trainer, organization, certno, signature_text, footer, label, text.
"name" means the participant name placeholder/sample. Return ONLY JSON {"roles":{"<index>":"<role>"}}.
ITEMS:
"""


def _http_json(url: str, payload: dict | None = None, headers: dict | None = None, timeout: float = 60) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})},
                                 method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def status() -> dict[str, Any]:
    s = load_settings().get("ai", {})
    out: dict[str, Any] = {"provider": s.get("provider", "none"), "ollama": {"available": False, "models": []},
                           "cloudConfigured": bool(s.get("cloudBaseUrl") and s.get("cloudModel"))}
    url = (s.get("ollamaUrl") or "http://127.0.0.1:11434").rstrip("/")
    if not re.match(r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$", url):
        out["ollama"]["error"] = "Ollama URL must point to this computer."
        return out
    try:
        tags = _http_json(url + "/api/tags", timeout=1.5)
        out["ollama"] = {"available": True, "models": [m.get("name") for m in tags.get("models", [])]}
    except Exception:
        pass
    return out


def _extract_json(text: str) -> dict:
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in model output")
    return json.loads(m.group(0))


def _chat(prompt: str, cloud_confirmed: bool = False) -> str:
    s = load_settings().get("ai", {})
    provider = s.get("provider", "none")
    if provider == "ollama":
        url = (s.get("ollamaUrl") or "http://127.0.0.1:11434").rstrip("/")
        if not re.match(r"^https?://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$", url):
            raise UserError("For privacy, the Ollama address must be on this computer (localhost).")
        model = s.get("ollamaModel")
        if not model:
            raise UserError("Choose an Ollama model in Settings → AI first.")
        try:
            res = _http_json(url + "/api/generate", {"model": model, "prompt": prompt, "stream": False, "format": "json",
                                                     "options": {"temperature": 0}}, timeout=180)
        except urllib.error.URLError as exc:
            raise UserError("Could not reach Ollama. Make sure Ollama is running (https://ollama.com).", str(exc))
        return res.get("response", "")
    if provider == "openai_compatible":
        if not (s.get("cloudConsent") and cloud_confirmed):
            raise UserError("Sending data to a cloud AI service needs your explicit confirmation.", status=409)
        base = (s.get("cloudBaseUrl") or "").rstrip("/")
        if not base.startswith("https://"):
            raise UserError("The cloud AI address must use https://")
        try:
            res = _http_json(base + "/chat/completions",
                             {"model": s.get("cloudModel"), "temperature": 0,
                              "messages": [{"role": "user", "content": prompt}]},
                             headers={"Authorization": f"Bearer {s.get('cloudApiKey', '')}"}, timeout=120)
        except urllib.error.HTTPError as exc:
            raise UserError(f"The cloud AI service returned an error (HTTP {exc.code}).")
        except urllib.error.URLError as exc:
            raise UserError("Could not reach the cloud AI service.", str(exc))
        return res["choices"][0]["message"]["content"]
    raise UserError("No AI model is configured. Open Settings → AI to connect a local Ollama model. "
                    "(The built-in parser works without AI.)")


def parse_participants(text: str, opts: dict[str, Any], cloud_confirmed: bool = False) -> dict[str, Any]:
    if len(text) > 60_000:
        raise UserError("Text is too long for AI parsing; use the standard parser or a spreadsheet.")
    raw = _chat(PARSE_PROMPT + text, cloud_confirmed)
    try:
        data = _extract_json(raw)
    except Exception as exc:
        log.warning("AI returned unparseable output: %s", raw[:300])
        raise UserError("The AI model returned an unexpected answer. Try again or use the standard parser.", str(exc))
    recs = []
    for item in data.get("participants", []):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        idv = str(item.get("id") or "")
        if not name.strip() and not idv.strip():
            continue
        recs.append(make_record(name, idv, opts, 0.75, "ai"))
    validate(recs, opts)
    return {"records": recs, "warnings": ["Parsed by AI – please check every record."], "unparsed": []}


def suggest_roles(items: list[dict[str, Any]]) -> dict[str, str]:
    """Ask the local model to label template text items. Only template text is sent (no participant data)."""
    s = load_settings().get("ai", {})
    if s.get("provider") != "ollama":
        return {}
    lines = "\n".join(f'{i}: "{it["text"][:120]}" (size {it.get("fontSize")}, y {round(it.get("y", 0))})' for i, it in enumerate(items[:80]))
    try:
        data = _extract_json(_chat(ROLE_PROMPT + lines))
        return {str(k): str(v) for k, v in (data.get("roles") or {}).items()}
    except Exception as exc:
        log.warning("AI role suggestion failed: %s", exc)
        return {}
