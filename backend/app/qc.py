"""Batch quality control: checks every participant certificate before export."""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from . import fields, fonts
from .participants import FLAG_TEXT, validate
from .render import Renderer
from .textlayout import layout_text


def _content_rect(el: dict, lay) -> tuple[float, float, float, float] | None:
    if abs(float(el.get("rotation") or 0)) > 0.5 or not lay.lines:
        return None
    x0 = min(l.x for l in lay.lines)
    x1 = max(l.x + l.width for l in lay.lines)
    top = lay.lines[0].baseline - lay.font_size * 0.8
    bottom = lay.lines[-1].baseline + lay.font_size * 0.2
    return (el["x"] + x0, el["y"] + top, el["x"] + x1, el["y"] + bottom)


def _intersects(a, b, tol=1.0) -> bool:
    return a[0] < b[2] - tol and b[0] < a[2] - tol and a[1] < b[3] - tol and b[1] < a[3] - tol


def run_qc(project_dir: Path, project: dict[str, Any], indices: list[int] | None = None) -> dict[str, Any]:
    pages = project.get("template", {}).get("pages", [])
    participants = project.get("participants", []) or []
    validate(participants, project.get("dataOptions") or {})
    r = Renderer(project_dir, project)
    template_issues: list[dict[str, Any]] = []

    if not pages:
        template_issues.append({"severity": "error", "code": "no_pages", "message": "The certificate has no pages."})
    all_tokens: set[str] = set()
    for pi, page in enumerate(pages):
        els = r.visible_elements(page)
        if page.get("pageMode") != "blank" and not els and (page.get("background") or {}).get("type", "none") == "none":
            template_issues.append({"severity": "warning", "code": "empty_page", "page": pi,
                                    "message": f"Page {pi + 1} is empty."})
        for el in els:
            for tok in fields.tokens_in(el.get("text") or el.get("content")):
                all_tokens.add(tok)
            if el.get("type") == "image":
                try:
                    r.asset_path(el.get("assetId"))
                except Exception:
                    template_issues.append({"severity": "error", "code": "missing_image", "page": pi, "elementId": el["id"],
                                            "message": f"Image '{el.get('name') or 'image'}' on page {pi + 1} is missing."})
            x, y, w, h = float(el["x"]), float(el["y"]), float(el["width"]), float(el["height"])
            if abs(float(el.get("rotation") or 0)) < 0.5 and (x > page["width"] or y > page["height"] or x + w < 0 or y + h < 0):
                template_issues.append({"severity": "warning", "code": "off_page", "page": pi, "elementId": el["id"],
                                        "message": f"'{el.get('name') or el['type']}' on page {pi + 1} is outside the page."})
        if page.get("pageMode") == "dynamic" and not any(r.is_dynamic(e) for e in els):
            template_issues.append({"severity": "info", "code": "dynamic_page_without_fields", "page": pi,
                                    "message": f"Page {pi + 1} is marked as participant-specific but has no dynamic fields."})
    if "NAME" not in all_tokens:
        template_issues.append({"severity": "error", "code": "no_name_field",
                                "message": "The certificate has no {NAME} field, so every certificate would look the same."})
    if "ID_NUMBER" not in all_tokens:
        template_issues.append({"severity": "info", "code": "no_id_field", "message": "The certificate does not show the ID number."})
    for g in project.get("globals") or []:
        if fields.norm_key(g.get("key", "")) in all_tokens and not str(g.get("value") or "").strip():
            template_issues.append({"severity": "warning", "code": "empty_global",
                                    "message": f"Field {{{g['key']}}} is used on the certificate but has no value."})
    if "CERTIFICATE_NUMBER" in all_tokens and not all(p.get("certNo") for p in participants):
        template_issues.append({"severity": "warning", "code": "missing_cert_numbers",
                                "message": "Some participants have no certificate number. Open the Fields tab on the Review page and click 'Generate for all participants'."})

    # static-text boxes for overlap checks
    static_boxes: dict[int, list[tuple]] = {}
    for pi, page in enumerate(pages):
        boxes = []
        ctx = fields.build_context(project, None, 0)
        for el in r.visible_elements(page):
            if el.get("type") == "text" and not r.is_dynamic(el):
                fid, _ = fonts.resolve(el.get("fontFamily") or fonts.DEFAULT_FAMILY, bool(el.get("bold")), bool(el.get("italic")))
                lay = layout_text(el, fields.substitute(el.get("text"), ctx), r.measurer(fid))
                rect = _content_rect(el, lay)
                if rect:
                    boxes.append((el["id"], rect))
        static_boxes[pi] = boxes

    results = []
    sel = indices if indices is not None else list(range(len(participants)))
    counters = {"overflow": 0, "duplicate_id": 0, "missing": 0}
    for i in sel:
        if i < 0 or i >= len(participants):
            continue
        p = participants[i]
        issues: list[dict[str, Any]] = []
        for f in p.get("flags", []):
            sev, msg = FLAG_TEXT.get(f, ("info", f))
            issues.append({"severity": sev, "code": f, "message": msg})
            if f in ("duplicate_id", "duplicate_record"):
                counters["duplicate_id"] += 1
        ctx = fields.build_context(project, p, i)
        for pi, page in enumerate(pages):
            if page.get("pageMode") == "blank":
                continue
            for el0 in r.visible_elements(page):
                if not r.is_dynamic(el0):
                    continue
                el = r.merged(el0, p)
                if el.get("type") != "text":
                    if el.get("type") in ("qr", "barcode"):
                        miss: list[str] = []
                        fields.substitute(el.get("content"), ctx, miss)
                        if miss:
                            issues.append({"severity": "warning", "code": "missing_field", "page": pi, "elementId": el["id"],
                                           "message": f"{el.get('name') or el['type']}: no value for {', '.join(sorted(set(miss)))}"})
                    continue
                missing: list[str] = []
                text = fields.substitute(el.get("text"), ctx, missing)
                if missing:
                    issues.append({"severity": "warning", "code": "missing_field", "page": pi, "elementId": el["id"],
                                   "message": f"{el.get('name') or 'Text'}: no value for {', '.join(sorted(set(missing)))}"})
                    counters["missing"] += 1
                fid, fw = fonts.resolve(el.get("fontFamily") or fonts.DEFAULT_FAMILY, bool(el.get("bold")), bool(el.get("italic")))
                for w in fw:
                    issues.append({"severity": "warning", "code": "font", "page": pi, "elementId": el["id"], "message": w})
                miss_g = fonts.missing_glyphs(fid, text)
                if miss_g:
                    issues.append({"severity": "warning", "code": "font_glyphs", "page": pi, "elementId": el["id"],
                                   "message": f"Font '{el.get('fontFamily')}' cannot display: {' '.join(miss_g[:8])}"})
                lay = layout_text(el, text, r.measurer(fid))
                if lay.overflow and text.strip():
                    issues.append({"severity": "warning", "code": "overflow", "page": pi, "elementId": el["id"],
                                   "message": f"{el.get('name') or 'Text'} does not fit its box"})
                    counters["overflow"] += 1
                elif el.get("autoFit") and lay.font_size < float(el.get("fontSize") or 12) * 0.7 and text.strip():
                    issues.append({"severity": "info", "code": "shrunk", "page": pi, "elementId": el["id"],
                                   "message": f"{el.get('name') or 'Text'} was shrunk to {lay.font_size:g} pt to fit"})
                rect = _content_rect(el, lay)
                if rect:
                    for sid, srect in static_boxes.get(pi, []):
                        if _intersects(rect, srect, tol=2.0):
                            issues.append({"severity": "warning", "code": "overlap", "page": pi, "elementId": el["id"],
                                           "message": f"{el.get('name') or 'Text'} overlaps other text"})
                            break
                    if rect[0] < -1 or rect[2] > page["width"] + 1:
                        issues.append({"severity": "warning", "code": "off_page", "page": pi, "elementId": el["id"],
                                       "message": f"{el.get('name') or 'Text'} extends past the page edge"})
        sev = [x["severity"] for x in issues]
        status = "error" if "error" in sev else "warning" if "warning" in sev else "ok"
        results.append({"uid": p.get("uid"), "index": i, "name": p.get("name"), "idNumber": p.get("idNumber"),
                        "status": status, "issues": issues})
    tsev = [x["severity"] for x in template_issues]
    summary = {
        "total": len(results),
        "ready": sum(1 for x in results if x["status"] == "ok"),
        "review": sum(1 for x in results if x["status"] != "ok"),
        "errors": sum(1 for x in results if x["status"] == "error"),
        "duplicateIds": counters["duplicate_id"],
        "overflow": counters["overflow"],
        "missingFields": counters["missing"],
        "templateErrors": tsev.count("error"),
        "templateWarnings": tsev.count("warning"),
        "pagesPerCertificate": len(pages),
    }
    return {"summary": summary, "template": template_issues, "participants": results}
