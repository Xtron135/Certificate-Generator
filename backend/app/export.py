"""Background certificate generation jobs (single PDF or ZIP of individual PDFs)."""
from __future__ import annotations

import datetime
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from typing import Any

import pymupdf as fitz

from . import fields
from .config import VERIFY_FILE, output_dir
from .render import Renderer
from .util import PDF_LOCK, UserError, log, new_id, sanitize_filename

_jobs: dict[str, "ExportJob"] = {}
_jobs_lock = threading.Lock()

PAGE_SIZES = {"A4": (595.28, 841.89), "A3": (841.89, 1190.55), "A5": (419.53, 595.28), "Letter": (612, 792), "Legal": (612, 1008)}
QUALITY_DPI = {"high": None, "standard": 200, "small": 150}


def build_filenames(project: dict[str, Any], indices: list[int], pattern: str) -> dict[int, str]:
    pattern = (pattern or "{NAME}_{ID_NUMBER}").strip()
    if pattern.lower().endswith(".pdf"):
        pattern = pattern[:-4]
    used: dict[str, int] = {}
    out: dict[int, str] = {}
    parts = project.get("participants") or []
    for i in indices:
        ctx = fields.build_context(project, parts[i], i)
        raw = fields.substitute(pattern, ctx)
        raw = re.sub(r"_+", "_", raw).strip("_- ")
        base = sanitize_filename(raw, fallback=f"certificate_{i + 1:04d}")
        key = base.lower()
        if key in used:
            used[key] += 1
            n = used[key]
            cand = f"{base}_{n}"
            while cand.lower() in used:
                n += 1
                cand = f"{base}_{n}"
            used[cand.lower()] = 1
            base = cand
        else:
            used[key] = 1
        out[i] = base + ".pdf"
    return out


def _mask_id(idv: str) -> str:
    d = re.sub(r"\W", "", idv or "")
    if len(d) <= 4:
        return "*" * len(d)
    return "*" * (len(d) - 4) + d[-4:]


def append_verification(project: dict[str, Any], indices: list[int], output: str) -> int:
    parts = project.get("participants") or []
    try:
        reg = json.loads(VERIFY_FILE.read_text("utf-8")) if VERIFY_FILE.exists() else []
    except Exception:
        reg = []
    globals_ = {g.get("key"): g.get("value") for g in project.get("globals") or []}
    n = 0
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    existing = {r.get("certNo") for r in reg}
    for i in indices:
        p = parts[i]
        cn = (p.get("certNo") or "").strip()
        if not cn or cn in existing:
            continue
        reg.append({"certNo": cn, "name": p.get("name"), "idMasked": _mask_id(p.get("idNumber", "")),
                    "course": globals_.get("COURSE_NAME", ""), "date": globals_.get("DATE", ""),
                    "project": project.get("name"), "issuedAt": stamp, "output": output})
        n += 1
    VERIFY_FILE.write_text(json.dumps(reg, ensure_ascii=False, indent=1), "utf-8")
    return n


def verify(query: str) -> list[dict[str, Any]]:
    q = (query or "").strip().lower()
    if not q or not VERIFY_FILE.exists():
        return []
    try:
        reg = json.loads(VERIFY_FILE.read_text("utf-8"))
    except Exception:
        return []
    return [r for r in reg if q == (r.get("certNo") or "").lower()] or \
        [r for r in reg if q in (r.get("certNo") or "").lower() or q in (r.get("name") or "").lower()][:50]


class ExportJob:
    def __init__(self, project_dir: Path, project: dict[str, Any], settings: dict[str, Any], indices: list[int]):
        self.id = new_id("j")
        self.dir = project_dir
        self.project = project
        self.settings = settings
        self.indices = indices
        self.status = "queued"
        self.done = 0
        self.total = len(indices)
        self.current = ""
        self.started = time.time()
        self.finished: float | None = None
        self.failed: list[dict[str, Any]] = []
        self.warnings: dict[int, list[str]] = {}
        self.result: dict[str, Any] | None = None
        self.error: str | None = None
        self._cancel = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name=f"export-{self.id}")

    # -------------------------------------------------------------- status
    def to_dict(self) -> dict[str, Any]:
        elapsed = (self.finished or time.time()) - self.started
        eta = None
        if self.status == "running" and self.done > 0:
            eta = round(elapsed / self.done * (self.total - self.done), 1)
        return {
            "id": self.id, "status": self.status, "done": self.done, "total": self.total,
            "percent": round(100 * self.done / self.total, 1) if self.total else 100,
            "current": self.current, "elapsed": round(elapsed, 1), "eta": eta,
            "failed": self.failed, "warnings": [{"index": k, "name": (self.project["participants"][k].get("name")), "messages": v}
                                                for k, v in list(self.warnings.items())[:500]],
            "warningCount": sum(1 for v in self.warnings.values() if v),
            "result": self.result, "error": self.error,
        }

    def cancel(self) -> None:
        self._cancel.set()

    # -------------------------------------------------------------- worker
    def _target_size(self) -> tuple[float, float] | None:
        ps = self.settings.get("pageSize") or "template"
        if ps == "template" or ps not in PAGE_SIZES:
            return None
        w, h = PAGE_SIZES[ps]
        orient = self.settings.get("orientation") or "auto"
        tp = (self.project.get("template") or {}).get("pages") or [{}]
        landscape = orient == "landscape" or (orient == "auto" and float(tp[0].get("width", 1)) > float(tp[0].get("height", 1)))
        return (max(w, h), min(w, h)) if landscape else (min(w, h), max(w, h))

    def _render_one(self, renderer: Renderer, idx: int) -> fitz.Document:
        part = self.project["participants"][idx]
        doc = fitz.open()
        warns: list[str] = []
        with PDF_LOCK:
            renderer.render_certificate(doc, part, idx, warns)
            target = self._target_size()
            if target:
                resized = fitz.open()
                for pg in doc:
                    np_ = resized.new_page(width=target[0], height=target[1])
                    np_.show_pdf_page(np_.rect, doc, pg.number, keep_proportion=True)
                doc = resized
        if warns:
            self.warnings[idx] = sorted(set(warns))
        return doc

    def _metadata(self) -> dict[str, str]:
        s = self.settings
        return {"title": s.get("title") or f"Certificates – {self.project.get('name') or ''}".strip(" –"),
                "author": s.get("author") or "", "subject": s.get("subject") or "Certificates",
                "keywords": s.get("keywords") or "certificate", "creator": "Certificate Studio", "producer": "Certificate Studio (PyMuPDF)"}

    def _apply_quality(self) -> None:
        dpi = QUALITY_DPI.get(self.settings.get("quality") or "high")
        if self.settings.get("dpi") and self.settings.get("quality") == "custom":
            dpi = int(self.settings["dpi"])
        if dpi:
            for page in (self.project.get("template") or {}).get("pages") or []:
                for el in page.get("elements", []):
                    if el.get("type") == "image":
                        el["maxDpi"] = dpi

    def _run(self) -> None:
        self.status = "running"
        mode = self.settings.get("mode", "single")
        out_dir = Path(self.settings.get("outputDir") or output_dir())
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.status, self.error = "failed", f"Cannot write to the output folder: {out_dir}"
            log.error("output dir error: %s", exc)
            self.finished = time.time()
            return
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        base = sanitize_filename(self.settings.get("outputName") or f"Certificates_{self.project.get('name') or 'export'}_{stamp}",
                                 fallback=f"Certificates_{stamp}")
        self._apply_quality()
        renderer = Renderer(self.dir, self.project)
        names = build_filenames(self.project, self.indices, self.settings.get("filenamePattern", "{NAME}_{ID_NUMBER}"))
        tmp_path = None
        try:
            if mode == "zip":
                final = out_dir / (base + ".zip")
                tmp_path = out_dir / (base + ".zip.part")
                total_pages = 0
                with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as z:
                    for idx in self.indices:
                        if self._cancel.is_set():
                            break
                        self.current = self.project["participants"][idx].get("name") or f"#{idx + 1}"
                        try:
                            doc = self._render_one(renderer, idx)
                            doc.set_metadata({**self._metadata(), "title": f"Certificate – {self.current}"})
                            with PDF_LOCK:
                                if self.settings.get("embedFonts", True):
                                    try:
                                        doc.subset_fonts()
                                    except Exception as exc:
                                        log.debug("subset skipped: %s", exc)
                                data = doc.tobytes(garbage=3, deflate=True)
                            total_pages += doc.page_count
                            z.writestr(names[idx], data)
                        except Exception as exc:
                            log.exception("certificate %s failed", idx)
                            self.failed.append({"index": idx, "name": self.current, "error": getattr(exc, "message", str(exc))})
                        self.done += 1
            else:
                final = out_dir / (base + ".pdf")
                tmp_path = out_dir / (base + ".pdf.part")
                out = fitz.open()
                for idx in self.indices:
                    if self._cancel.is_set():
                        break
                    self.current = self.project["participants"][idx].get("name") or f"#{idx + 1}"
                    start_pages = out.page_count
                    warns: list[str] = []
                    try:
                        with PDF_LOCK:
                            # render straight into the output so backgrounds, images and fonts are shared
                            renderer.render_certificate(out, self.project["participants"][idx], idx, warns)
                        if warns:
                            self.warnings[idx] = sorted(set(warns))
                    except Exception as exc:
                        log.exception("certificate %s failed", idx)
                        with PDF_LOCK:
                            if out.page_count > start_pages:
                                out.delete_pages(from_page=start_pages, to_page=out.page_count - 1)
                        self.failed.append({"index": idx, "name": self.current, "error": getattr(exc, "message", str(exc))})
                    self.done += 1
                if not self._cancel.is_set():
                    self.current = "Saving PDF…"
                    with PDF_LOCK:
                        target = self._target_size()
                        if target and out.page_count:
                            resized = fitz.open()
                            for pg in out:
                                np_ = resized.new_page(width=target[0], height=target[1])
                                np_.show_pdf_page(np_.rect, out, pg.number, keep_proportion=True)
                            out = resized
                        out.set_metadata(self._metadata())
                        if out.page_count == 0:
                            raise UserError("No certificates could be generated.")
                        if self.settings.get("embedFonts", True):
                            try:
                                out.subset_fonts()
                            except Exception as exc:
                                log.warning("font subsetting skipped: %s", exc)
                        out.save(tmp_path, garbage=3, deflate=True)
                    total_pages = out.page_count
            if self._cancel.is_set():
                self.status = "cancelled"
                if tmp_path and tmp_path.exists():
                    tmp_path.unlink()
                return
            if final.exists():
                final = final.with_name(final.stem + "_" + new_id()[:4] + final.suffix)
            os.replace(tmp_path, final)
            ok_indices = [i for i in self.indices if i not in {f["index"] for f in self.failed}]
            try:
                registered = append_verification(self.project, ok_indices, final.name)
            except Exception as exc:
                log.warning("verification register failed: %s", exc)
                registered = 0
            self.result = {"path": str(final), "filename": final.name, "folder": str(final.parent), "mode": mode,
                           "certificates": len(ok_indices), "pages": total_pages, "size": final.stat().st_size,
                           "pagesPerCertificate": len((self.project.get("template") or {}).get("pages") or []),
                           "registered": registered}
            self.status = "done" if not self.failed else "done_with_errors"
        except OSError as exc:
            self.status = "failed"
            self.error = ("Not enough disk space to save the certificates." if getattr(exc, "errno", None) == 28
                          else f"Could not save the output file: {exc}")
            log.exception("export failed")
        except UserError as exc:
            self.status, self.error = "failed", exc.message
        except Exception as exc:
            self.status, self.error = "failed", f"Export failed: {exc}"
            log.exception("export failed")
        finally:
            self.finished = time.time()
            self.current = ""
            if self.status in ("failed", "cancelled") and tmp_path and tmp_path.exists():
                try:
                    tmp_path.unlink()
                except OSError:
                    pass


def start_job(project_dir: Path, project: dict[str, Any], settings: dict[str, Any], indices: list[int]) -> ExportJob:
    parts = project.get("participants") or []
    indices = [i for i in indices if 0 <= i < len(parts)]
    if not indices:
        raise UserError("No participants selected for export.")
    if not (project.get("template") or {}).get("pages"):
        raise UserError("The certificate template has no pages.")
    job = ExportJob(project_dir, json.loads(json.dumps(project)), settings, indices)
    with _jobs_lock:
        _jobs[job.id] = job
    job.thread.start()
    return job


def get_job(jid: str) -> ExportJob:
    j = _jobs.get(jid)
    if not j:
        raise UserError("Export job not found.", jid, 404)
    return j


def open_folder(path: str) -> None:
    p = Path(path)
    if p.is_file():
        p = p.parent
    if not p.exists():
        raise UserError("The output folder no longer exists.")
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(p))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(p)])
        else:
            subprocess.Popen(["xdg-open", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as exc:
        raise UserError(f"Could not open the folder automatically. It is located at: {p}", str(exc))


def any_running() -> bool:
    return any(j.status in ("queued", "running") for j in list(_jobs.values()))
