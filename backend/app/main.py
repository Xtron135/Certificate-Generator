"""FastAPI application: REST API + static frontend. Bound to 127.0.0.1 only."""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import threading
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pymupdf as fitz
from fastapi import Body, FastAPI, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import ai, codes, export, fonts, importers, ocr, participants, pdf_engine, projects, qc
from .config import (APP_ID, APP_NAME, APP_VERSION, FRONTEND_DIST, LOG_DIR, MAX_FONT_BYTES, MAX_IMAGE_BYTES,
                     MAX_PDF_BYTES, MAX_PROJECT_BYTES, MAX_SHEET_BYTES, SAMPLES_DIR, load_settings, save_settings)
from .render import Renderer
from .util import PDF_LOCK, UserError, check_id, log, safe_join, sanitize_filename

app = FastAPI(title=APP_NAME, version=APP_VERSION, docs_url=None, redoc_url=None, openapi_url=None)
app.state.server = None

ALLOWED_HOSTS = {"127.0.0.1", "localhost", "[::1]", "testserver"}


# ----------------------------------------------------------------------------- security & errors
@app.middleware("http")
async def local_only(request: Request, call_next):
    host = (request.headers.get("host") or "").rsplit(":", 1)[0] if not (request.headers.get("host") or "").startswith("[") else "[::1]"
    if host not in ALLOWED_HOSTS:
        return JSONResponse({"error": "Forbidden host."}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        if origin and origin != "null":
            oh = urlparse(origin).hostname or ""
            if oh not in ("127.0.0.1", "localhost", "::1"):
                return JSONResponse({"error": "Cross-site request blocked."}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(UserError)
async def user_error_handler(_request: Request, exc: UserError):
    if exc.detail:
        log.info("user error: %s | %s", exc.message, exc.detail)
    return JSONResponse({"error": exc.message, "detail": exc.detail}, status_code=exc.status)


@app.exception_handler(Exception)
async def generic_handler(_request: Request, exc: Exception):
    log.exception("unhandled error")
    return JSONResponse({"error": "Something went wrong. Details were written to the log file.", "detail": f"{type(exc).__name__}: {exc}"},
                        status_code=500)


async def _read_upload(f: UploadFile, limit: int, what: str) -> bytes:
    data = await f.read(limit + 1)
    if len(data) > limit:
        raise UserError(f"The {what} is too large (limit {limit // (1024 * 1024)} MB).")
    if not data:
        raise UserError(f"The {what} is empty.")
    return data


def _pdir(pid: str) -> Path:
    d = projects.project_dir(pid)
    if not d.exists():
        raise UserError("Project not found.", pid, 404)
    return d


# ----------------------------------------------------------------------------- system
@app.get("/api/health")
def health():
    return {"app": APP_ID, "name": APP_NAME, "version": APP_VERSION, "pid": os.getpid()}


@app.post("/api/shutdown")
def shutdown():
    srv = app.state.server
    log.info("shutdown requested from the app")
    if srv is not None:
        threading.Timer(0.3, lambda: setattr(srv, "should_exit", True)).start()
        return {"ok": True}
    return {"ok": False, "message": "Server was not started by the launcher."}


@app.post("/api/heartbeat")
async def heartbeat(request: Request):
    from . import lifecycle
    try:
        body = json.loads((await request.body())[:2000] or b"{}")
    except Exception:
        body = {}
    cid = str(body.get("clientId") or "anon")
    if lifecycle.watchdog:
        lifecycle.watchdog.heartbeat(cid)
    return {"ok": True, "autoStop": bool(lifecycle.watchdog and lifecycle.watchdog._is_enabled())}


@app.post("/api/bye")
async def bye(request: Request):
    """Called with navigator.sendBeacon when a tab is closed (body is a JSON string as text/plain)."""
    from . import lifecycle
    try:
        data = json.loads((await request.body())[:2000] or b"{}")
    except Exception:
        data = {}
    if lifecycle.watchdog:
        lifecycle.watchdog.bye(str(data.get("clientId") or "anon"))
    return {"ok": True}


@app.get("/api/logs")
def logs(lines: int = 300):
    f = LOG_DIR / "app.log"
    if not f.exists():
        return {"lines": []}
    content = f.read_text("utf-8", errors="replace").splitlines()
    return {"lines": content[-max(10, min(lines, 2000)):], "path": str(f)}


@app.get("/api/settings")
def get_settings():
    s = load_settings()
    if s.get("ai", {}).get("cloudApiKey"):
        s["ai"]["cloudApiKey"] = "••••••••"
    return s


@app.put("/api/settings")
def put_settings(body: dict = Body(...)):
    cur = load_settings()
    if body.get("ai", {}).get("cloudApiKey") == "••••••••":
        body["ai"]["cloudApiKey"] = cur.get("ai", {}).get("cloudApiKey", "")
    s = save_settings({**cur, **body})
    if s.get("ai", {}).get("cloudApiKey"):
        s["ai"]["cloudApiKey"] = "••••••••"
    return s


@app.get("/api/status")
def status():
    ok, msg = ocr.available()
    from .config import PROJECTS_DIR
    return {"ocr": {"available": ok, "message": None if ok else msg, "languages": ocr.languages() if ok else []},
            "ai": ai.status(), "outputDir": load_settings().get("outputDir"), "projectsDir": str(PROJECTS_DIR)}


# ----------------------------------------------------------------------------- projects
@app.get("/api/projects")
def list_projects():
    return projects.list_projects()


@app.post("/api/projects")
def create_project(body: dict = Body(default={})):
    return projects.create_project(body.get("name") or "Untitled certificate")


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    data = projects.load_project(pid)
    projects.register_existing_fonts(_pdir(pid), data)
    return data


@app.put("/api/projects/{pid}")
def put_project(pid: str, body: dict = Body(...), autosave: bool = False):
    _pdir(pid)
    projects.save_project(pid, body, from_autosave=autosave)
    return {"ok": True, "updatedAt": projects.now(), **projects.project_location(pid)}


@app.get("/api/projects/{pid}/location")
def project_location(pid: str):
    _pdir(pid)
    return projects.project_location(pid)


@app.post("/api/projects/{pid}/open-folder")
def open_project_folder(pid: str):
    export.open_folder(str(_pdir(pid)))
    return {"ok": True}


@app.delete("/api/projects/{pid}")
def delete_project(pid: str):
    projects.delete_project(pid)
    return {"ok": True}


@app.post("/api/projects/{pid}/save-as")
def save_as(pid: str, body: dict = Body(...)):
    data = body.get("project") or projects.load_project(pid)
    blob = projects.export_bundle(pid, data, include_participants=True)
    new = projects.import_bundle(blob)
    new["name"] = (body.get("name") or (data.get("name", "") + " (copy)")).strip()[:150]
    return projects.save_project(new["id"], new)


@app.get("/api/projects/{pid}/bundle")
def bundle(pid: str, participants_: int = Query(1, alias="participants")):
    data = projects.load_project(pid)
    blob = projects.export_bundle(pid, data, include_participants=bool(participants_))
    fname = sanitize_filename(data.get("name") or "project") + ".certproj"
    return Response(blob, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@app.post("/api/projects/import")
async def import_project(file: UploadFile = File(...)):
    blob = await _read_upload(file, MAX_PROJECT_BYTES, "project file")
    with PDF_LOCK:
        return projects.import_bundle(blob)


@app.post("/api/projects/{pid}/clear-participants")
def clear_participants(pid: str):
    return projects.clear_participants(pid)


# ----------------------------------------------------------------------------- template
def _default_arrangement(info: list[dict]) -> list[dict]:
    names = ["Front", "Back"] if len(info) == 2 else [f"Page {i + 1}" for i in range(len(info))]
    if len(info) == 1:
        names = ["Certificate"]
    return [{"source": p["index"], "rotation": 0, "name": names[i]} for i, p in enumerate(info)]


@app.post("/api/projects/{pid}/template")
async def upload_template(pid: str, file: UploadFile = File(...)):
    d = _pdir(pid)
    data = await _read_upload(file, MAX_PDF_BYTES, "PDF")
    with PDF_LOCK:
        doc = pdf_engine.open_pdf_bytes(data)
        info = pdf_engine.source_info(doc)
        (d / "source.pdf").write_bytes(data)
        arrangement = _default_arrangement(info)
        tpl = pdf_engine.build_template(doc, arrangement)
        tpl.save(d / "template.pdf", garbage=3, deflate=True)
        shutil.rmtree(d / "cache", ignore_errors=True)
    src = {"filename": sanitize_filename(file.filename or "template.pdf"), "pages": info, "size": len(data)}
    return {"source": src, "arrangement": arrangement}


@app.post("/api/projects/{pid}/sample-template")
def use_sample_template(pid: str, name: str = "sample_certificate.pdf"):
    d = _pdir(pid)
    p = safe_join(SAMPLES_DIR, name)
    if not p.exists() or p.suffix.lower() != ".pdf":
        raise UserError("Sample template not found.")
    data = p.read_bytes()
    with PDF_LOCK:
        doc = pdf_engine.open_pdf_bytes(data)
        info = pdf_engine.source_info(doc)
        (d / "source.pdf").write_bytes(data)
        arrangement = _default_arrangement(info)
        pdf_engine.build_template(doc, arrangement).save(d / "template.pdf", garbage=3, deflate=True)
        shutil.rmtree(d / "cache", ignore_errors=True)
    return {"source": {"filename": name, "pages": info, "size": len(data)}, "arrangement": arrangement}


@app.get("/api/projects/{pid}/source/{index}.png")
def source_png(pid: str, index: int, zoom: float = 0.4, rot: int = 0):
    d = _pdir(pid)
    with PDF_LOCK:
        doc = fitz.open(d / "source.pdf")
        if index < 0 or index >= doc.page_count:
            raise UserError("Page not found.", status=404)
        png = pdf_engine.render_page_png(doc, index, zoom, rot)
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@app.post("/api/projects/{pid}/arrange")
def arrange(pid: str, body: dict = Body(...)):
    d = _pdir(pid)
    arrangement = body.get("arrangement") or []
    if not arrangement:
        raise UserError("Select at least one page for the certificate.")
    with PDF_LOCK:
        src = fitz.open(d / "source.pdf")
        tpl = pdf_engine.build_template(src, arrangement)
        tpl.save(d / "template.pdf", garbage=3, deflate=True)
        sizes = [{"width": round(p.rect.width, 2), "height": round(p.rect.height, 2)} for p in tpl]
        shutil.rmtree(d / "cache", ignore_errors=True)
    return {"ok": True, "pages": sizes}


@app.post("/api/projects/{pid}/analyze")
def analyze(pid: str, body: dict = Body(default={})):
    d = _pdir(pid)
    s = load_settings()
    with PDF_LOCK:
        res = pdf_engine.analyze(d, use_ocr=bool(body.get("ocr", True)), mode=body.get("mode", "hybrid"),
                                 ocr_lang=(s.get("ocr") or {}).get("languages") or "eng")
    if body.get("useAi"):
        items = [e for p in res["pages"] for e in p["elements"] if e["type"] == "text"]
        roles = ai.suggest_roles(items)
        for k, role in roles.items():
            try:
                el = items[int(k)]
            except (ValueError, IndexError):
                continue
            if el["role"] in ("text", "label") and role in pdf_engine.ROLE_LABELS and role not in ("name", "id"):
                el["role"] = role
                el.setdefault("origin", {})["aiRole"] = role
        res["aiUsed"] = bool(roles)
    names = body.get("names") or []
    for i, p in enumerate(res["pages"]):
        p["name"] = names[i] if i < len(names) and names[i] else f"Page {i + 1}"
    return res


@app.post("/api/projects/{pid}/manual")
def manual_pages(pid: str):
    d = _pdir(pid)
    with PDF_LOCK:
        return {"pages": pdf_engine.blank_pages(d)}


@app.get("/api/projects/{pid}/background/{page}.png")
def background_png(pid: str, page: int, scale: float = 1.5, removed: str = ""):
    d = _pdir(pid)
    rem = [r for r in removed.split(",") if re.fullmatch(r"[A-Za-z0-9_-]{1,40}", r)]
    scale = max(0.2, min(scale, 4.0))
    with PDF_LOCK:
        doc = pdf_engine.clean_background(d, page, rem)
        pix = doc[0].get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
        png = pix.tobytes("png")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@app.get("/api/projects/{pid}/template/{page}.png")
def template_png(pid: str, page: int, zoom: float = 0.3):
    d = _pdir(pid)
    with PDF_LOCK:
        doc = fitz.open(d / "template.pdf")
        if page < 0 or page >= doc.page_count:
            raise UserError("Page not found.", status=404)
        png = pdf_engine.render_page_png(doc, page, zoom)
    return Response(png, media_type="image/png")


@app.post("/api/projects/{pid}/extract-region")
def extract_region(pid: str, body: dict = Body(...)):
    """Crop a region of a template page into a new image asset (e.g. logo on a scanned page)."""
    d = _pdir(pid)
    bbox = body.get("bbox")
    if not bbox or len(bbox) != 4:
        raise UserError("Select an area first.")
    with PDF_LOCK:
        doc = pdf_engine.clean_background(d, int(body.get("sourcePage", 0)), list(body.get("removed") or []))
        clip = fitz.Rect(bbox) & doc[0].rect
        if clip.is_empty:
            raise UserError("The selected area is outside the page.")
        pix = doc[0].get_pixmap(clip=clip, dpi=300, alpha=False)
        data = pix.tobytes("png")
    aid = pdf_engine._save_asset(d, data, "png")
    return {"assetId": aid, "width": pix.width, "height": pix.height}


@app.post("/api/projects/{pid}/assets")
async def upload_asset(pid: str, file: UploadFile = File(...)):
    d = _pdir(pid)
    data = await _read_upload(file, MAX_IMAGE_BYTES, "image")
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception:
        raise UserError("This image file could not be read. Use PNG, JPG, GIF, BMP or WEBP.")
    if im.format == "JPEG" and im.mode in ("RGB", "L"):
        ext, out = "jpg", data
    else:
        if im.mode not in ("RGB", "RGBA", "L", "LA"):
            im = im.convert("RGBA")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        ext, out = "png", buf.getvalue()
    aid = pdf_engine._save_asset(d, out, ext)
    return {"assetId": aid, "width": im.width, "height": im.height}


@app.get("/api/projects/{pid}/assets/{aid}")
def get_asset(pid: str, aid: str):
    d = _pdir(pid)
    check_id(aid, "asset")
    for ext, mt in (("png", "image/png"), ("jpg", "image/jpeg"), ("jpeg", "image/jpeg")):
        p = safe_join(d / "assets", f"{aid}.{ext}")
        if p.exists():
            return FileResponse(p, media_type=mt, headers={"Cache-Control": "private, max-age=86400"})
    raise UserError("Image not found.", aid, 404)


@app.post("/api/projects/{pid}/preview")
def preview(pid: str, body: dict = Body(...)):
    d = _pdir(pid)
    project = body.get("project") or projects.load_project(pid)
    idx = int(body.get("index", 0))
    parts = project.get("participants") or []
    part = parts[idx] if 0 <= idx < len(parts) else None
    with PDF_LOCK:
        doc = fitz.open()
        warns: list[str] = []
        Renderer(d, project).render_certificate(doc, part, idx, warns)
        if body.get("format") == "png":
            pg = int(body.get("page", 0))
            png = doc[pg].get_pixmap(matrix=fitz.Matrix(float(body.get("scale", 1.5)), float(body.get("scale", 1.5)))).tobytes("png")
            return Response(png, media_type="image/png")
        data = doc.tobytes(garbage=3, deflate=True)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": 'inline; filename="preview.pdf"'})


@app.post("/api/projects/{pid}/qc")
def run_qc(pid: str, body: dict = Body(...)):
    d = _pdir(pid)
    project = body.get("project") or projects.load_project(pid)
    with PDF_LOCK:
        return qc.run_qc(d, project, body.get("indices"))


# ----------------------------------------------------------------------------- export
@app.post("/api/projects/{pid}/export")
def start_export(pid: str, body: dict = Body(...)):
    _pdir(pid)
    project = body.get("project") or projects.load_project(pid)
    projects.save_project(pid, project, from_autosave=True)
    d = _pdir(pid)                       # saving may have renamed the project folder
    settings = body.get("settings") or {}
    if not settings.get("outputDir"):
        # default: one sub-folder per project inside the export folder (<app>/exports/<Project>)
        from .config import output_dir
        settings["outputDir"] = str(output_dir() / sanitize_filename(project.get("name") or "Certificates", max_len=60))
    indices = body.get("indices")
    if indices is None:
        indices = list(range(len(project.get("participants") or [])))
    job = export.start_job(d, project, settings, [int(i) for i in indices])
    return job.to_dict()


@app.get("/api/jobs/{jid}")
def job_status(jid: str):
    return export.get_job(jid).to_dict()


@app.post("/api/jobs/{jid}/cancel")
def job_cancel(jid: str):
    j = export.get_job(jid)
    j.cancel()
    return j.to_dict()


@app.post("/api/jobs/{jid}/retry")
def job_retry(jid: str):
    j = export.get_job(jid)
    idx = [f["index"] for f in j.failed]
    if not idx:
        raise UserError("There are no failed certificates to retry.")
    settings = {**j.settings, "outputName": (j.settings.get("outputName") or "Certificates") + "_retry"}
    nj = export.start_job(j.dir, j.project, settings, idx)
    return nj.to_dict()


@app.get("/api/jobs/{jid}/download")
def job_download(jid: str):
    j = export.get_job(jid)
    if not j.result:
        raise UserError("The export is not finished yet.")
    p = Path(j.result["path"])
    if not p.exists():
        raise UserError("The output file was moved or deleted.")
    mt = "application/zip" if p.suffix == ".zip" else "application/pdf"
    return FileResponse(p, media_type=mt, filename=p.name)


@app.post("/api/jobs/{jid}/open-folder")
def job_open_folder(jid: str):
    j = export.get_job(jid)
    if not j.result:
        raise UserError("The export is not finished yet.")
    export.open_folder(j.result["path"])
    return {"ok": True}


@app.post("/api/open-output-folder")
def open_output_folder():
    p = Path(load_settings().get("outputDir"))
    p.mkdir(parents=True, exist_ok=True)
    export.open_folder(str(p))
    return {"ok": True}


@app.get("/api/verify")
def verify(q: str = ""):
    return {"results": export.verify(q)}


# ----------------------------------------------------------------------------- participants
@app.post("/api/participants/parse")
def parse_participants(body: dict = Body(...)):
    opts = body.get("options") or {}
    res = participants.parse_text(body.get("text") or "", opts)
    participants.validate(res["records"], opts)
    return res


@app.post("/api/participants/ai-parse")
def ai_parse(body: dict = Body(...)):
    return ai.parse_participants(body.get("text") or "", body.get("options") or {}, bool(body.get("cloudConfirmed")))


@app.post("/api/participants/validate")
def validate_participants(body: dict = Body(...)):
    recs = body.get("records") or []
    participants.validate(recs, body.get("options") or {})
    return {"records": recs}


@app.post("/api/participants/normalize")
def normalize_participants(body: dict = Body(...)):
    """Re-apply name/ID formatting options to existing records (keeps originals)."""
    opts = body.get("options") or {}
    out = []
    for r in body.get("records") or []:
        nr = participants.make_record(r.get("originalName") or r.get("name") or "", r.get("originalId") or r.get("idNumber") or "",
                                      opts, r.get("confidence", 1.0), r.get("source", ""), r.get("extra") or {})
        nr["uid"] = r.get("uid") or nr["uid"]
        nr["certNo"] = r.get("certNo", "")
        nr["overrides"] = r.get("overrides") or {}
        out.append(nr)
    participants.validate(out, opts)
    return {"records": out}


@app.post("/api/participants/import")
async def import_sheet(file: UploadFile = File(...)):
    data = await _read_upload(file, MAX_SHEET_BYTES, "spreadsheet")
    return importers.read_file(file.filename or "data.csv", data)


@app.post("/api/participants/gsheet")
def import_gsheet(body: dict = Body(...)):
    return importers.fetch_google_sheet(body.get("url") or "")


@app.post("/api/participants/from-mapping")
def from_mapping(body: dict = Body(...)):
    opts = body.get("options") or {}
    recs = participants.records_from_mapping(body.get("rows") or [], body.get("header") or [], body.get("mapping") or {}, opts)
    participants.validate(recs, opts)
    return {"records": recs}


# ----------------------------------------------------------------------------- fonts & codes
@app.get("/api/fonts")
def list_fonts(project: str = ""):
    ids: list[str] = []
    if project:
        try:
            data = projects.load_project(project)
            projects.register_existing_fonts(_pdir(project), data)
            ids = data.get("projectFontIds") or []
        except UserError:
            ids = []
    return {"families": fonts.families(ids), "default": fonts.DEFAULT_FAMILY}


@app.get("/api/fonts/file/{fid}")
def font_file(fid: str):
    check_id(fid, "font")
    e = fonts.get_entry(fid)
    mt = "font/otf" if e["path"].lower().endswith(".otf") else "font/ttf"
    return FileResponse(e["path"], media_type=mt, headers={"Cache-Control": "private, max-age=604800"})


@app.get("/api/fonts/metrics/{fid}")
def font_metrics(fid: str):
    check_id(fid, "font")
    with PDF_LOCK:
        return fonts.font_metrics(fid)


@app.post("/api/fonts/upload")
async def font_upload(file: UploadFile = File(...)):
    data = await _read_upload(file, MAX_FONT_BYTES, "font file")
    return {"added": fonts.add_user_font(file.filename or "font.ttf", data)}


@app.post("/api/fonts/google")
def font_google(body: dict = Body(...)):
    return {"added": fonts.download_google_font(body.get("family") or "")}


@app.post("/api/fonts/rescan")
def font_rescan():
    fonts.scan(force=True)
    return {"ok": True}


@app.get("/api/codes/qr")
def qr(text: str = "", ecc: str = "M", margin: int = 2):
    if ecc.upper() not in ("L", "M", "Q", "H"):
        ecc = "M"
    return {"matrix": codes.qr_matrix(text[:2000], ecc.upper(), max(0, min(margin, 8)))}


@app.get("/api/codes/barcode")
def barcode(text: str = ""):
    return codes.code128_bars(text[:200])


# ----------------------------------------------------------------------------- library & samples
@app.get("/api/library")
def library():
    return projects.library_list()


@app.post("/api/library")
def library_save(body: dict = Body(...)):
    pid = body.get("projectId") or ""
    data = body.get("project") or projects.load_project(pid)
    with PDF_LOCK:
        return projects.save_to_library(pid, data, body.get("name") or data.get("name"))


@app.post("/api/library/{lid}/use")
def library_use(lid: str):
    with PDF_LOCK:
        return projects.project_from_library(lid)


@app.delete("/api/library/{lid}")
def library_delete(lid: str):
    projects.delete_library(lid)
    return {"ok": True}


@app.get("/api/library/{lid}/thumb.png")
def library_thumb(lid: str):
    p = projects.library_dir(lid) / "thumb.png"
    if not p.exists():
        raise UserError("No preview.", status=404)
    return FileResponse(p, media_type="image/png")


@app.get("/api/samples")
def samples():
    if not SAMPLES_DIR.exists():
        return []
    return [{"name": p.name, "size": p.stat().st_size} for p in sorted(SAMPLES_DIR.iterdir())
            if p.is_file() and p.suffix.lower() in (".pdf", ".csv", ".xlsx", ".txt")]


@app.get("/api/samples/{name}")
def sample_file(name: str):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", name):
        raise UserError("Invalid sample name.")
    p = safe_join(SAMPLES_DIR, name)
    if not p.is_file():
        raise UserError("Sample not found.", status=404)
    return FileResponse(p, filename=name)


# ----------------------------------------------------------------------------- frontend
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets") if (FRONTEND_DIST / "assets").exists() else None

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise UserError("Not found.", status=404)
        if path:
            try:
                f = safe_join(FRONTEND_DIST, path)
                if f.is_file():
                    return FileResponse(f)
            except UserError:
                pass
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})
else:
    @app.get("/", include_in_schema=False)
    def no_frontend():
        return HTMLResponse("<h2>Certificate Studio</h2><p>The frontend has not been built. Run <code>npm run build</code> "
                            "in the <code>frontend</code> folder (developers only).</p>")
