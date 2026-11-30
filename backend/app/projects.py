"""Project storage (autosave workspace), portable .certproj bundles and the template library."""
from __future__ import annotations

import datetime
import io
import json
import os
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any

import threading

from .config import LEGACY_PROJECTS_DIR, LIBRARY_DIR, MAX_PROJECT_BYTES, PROJECTS_DIR, load_settings
from .util import UserError, check_id, log, new_id, read_project_id, safe_join, sanitize_filename

BUNDLE_VERSION = 1
_ALLOWED_MEMBER = re.compile(r"^(project\.json|source\.pdf|template\.pdf|analysis\.json|thumb\.png|"
                             r"assets/[A-Za-z0-9_-]{1,40}\.(png|jpg|jpeg|webp|gif|bmp)|fonts/[A-Za-z0-9_.-]{1,80}\.(ttf|otf))$")


def now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def new_project_data(pid: str, name: str = "Untitled certificate") -> dict[str, Any]:
    return {
        "version": BUNDLE_VERSION, "id": pid, "name": name, "createdAt": now(), "updatedAt": now(),
        "source": None, "arrangement": [], "template": {"pages": []}, "projectFontIds": [],
        "analysisReport": None,
        "globals": [
            {"key": "COURSE_NAME", "label": "Course / workshop name", "value": ""},
            {"key": "DATE", "label": "Date", "value": ""},
            {"key": "VENUE", "label": "Venue", "value": ""},
            {"key": "TRAINER", "label": "Trainer", "value": ""},
        ],
        "participants": [],
        "dataOptions": {"uppercase": True, "idFormat": "mykad", "customPattern": "######-##-####"},
        "certNumber": {"enabled": False, "format": "CERT-{YYYY}-{SEQ}", "start": 1, "digits": 4, "year": datetime.date.today().year, "prefix": ""},
        "exportSettings": {"mode": "single", "filenamePattern": "{NAME}_{ID_NUMBER}", "range": "all", "rangeFrom": 1,
                           "rangeTo": 0, "quality": "high", "dpi": 300, "embedFonts": True, "title": "", "author": "",
                           "subject": "Certificates", "outputName": ""},
        "step": 1,
    }


# ----------------------------------------------------------------------------- project folders
# Each project is a folder inside PROJECTS_DIR (by default <app folder>/projects), named after the
# project, e.g. projects/Robotics_Workshop_2026/. A hidden ".csproject" file holds the project id.
_index: dict[str, Path] = {}
_index_lock = threading.RLock()
MARKER = ".csproject"


def _scan() -> None:
    with _index_lock:
        _index.clear()
        if not PROJECTS_DIR.exists():
            return
        for d in PROJECTS_DIR.iterdir():
            if not d.is_dir():
                continue
            if (d / MARKER).exists():
                _index[read_project_id(d)] = d
            elif (d / "project.json").exists():
                try:
                    pid = json.loads((d / "project.json").read_text("utf-8")).get("id") or d.name
                except Exception:
                    pid = d.name
                if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", pid):
                    try:
                        (d / MARKER).write_text(pid, "utf-8")
                    except OSError:
                        pass
                    _index[pid] = d


def folder_name_for(name: str, exclude: Path | None = None) -> str:
    base = sanitize_filename(name or "Untitled certificate", max_len=60, fallback="Untitled_certificate")
    cand, n = base, 2
    while (PROJECTS_DIR / cand).exists() and (exclude is None or (PROJECTS_DIR / cand).resolve() != exclude.resolve()):
        cand = f"{base}_{n}"
        n += 1
    return cand


def _new_project_folder(pid: str, name: str) -> Path:
    d = safe_join(PROJECTS_DIR, folder_name_for(name))
    d.mkdir(parents=True, exist_ok=False)
    (d / MARKER).write_text(pid, "utf-8")
    with _index_lock:
        _index[pid] = d
    return d


def project_dir(pid: str) -> Path:
    check_id(pid, "project id")
    with _index_lock:
        d = _index.get(pid)
        if d is None or not d.exists():
            _scan()
            d = _index.get(pid)
    if d is None:
        return safe_join(PROJECTS_DIR, pid)          # not created yet / unknown -> callers check existence
    return d


def _maybe_rename(pid: str, name: str) -> Path:
    """Keep the folder name in step with the project name (skipped while an export is running)."""
    d = project_dir(pid)
    want = sanitize_filename(name or "", max_len=60, fallback="")
    if not want or d.name == want or re.fullmatch(re.escape(want) + r"_\d+", d.name):
        return d
    try:
        from .export import any_running
        if any_running():
            return d
        from .util import PDF_LOCK
        with PDF_LOCK:                # don't move files while a PDF operation is reading them
            target = PROJECTS_DIR / folder_name_for(name, exclude=d)
            os.rename(d, target)
    except OSError as exc:            # e.g. a file inside is open in another program on Windows
        log.info("project folder not renamed (%s); will retry on next save", exc)
        return d
    with _index_lock:
        _index[pid] = target
    log.info("project folder renamed to %s", target.name)
    return target


def migrate_legacy_projects() -> int:
    """Move projects autosaved by older versions (user data folder) into PROJECTS_DIR."""
    if LEGACY_PROJECTS_DIR.resolve() == PROJECTS_DIR.resolve() or not LEGACY_PROJECTS_DIR.exists():
        return 0
    moved = 0
    for d in list(LEGACY_PROJECTS_DIR.iterdir()):
        f = d / "project.json"
        if not d.is_dir() or not f.exists():
            continue
        try:
            data = json.loads(f.read_text("utf-8"))
            pid = data.get("id") or d.name
            target = PROJECTS_DIR / folder_name_for(data.get("name") or d.name)
            shutil.move(str(d), str(target))
            (target / MARKER).write_text(pid, "utf-8")
            moved += 1
        except Exception as exc:
            log.warning("could not move old project %s: %s", d, exc)
    if moved:
        log.info("moved %d project(s) from %s to %s", moved, LEGACY_PROJECTS_DIR, PROJECTS_DIR)
        _scan()
    return moved


def project_location(pid: str) -> dict[str, str]:
    d = project_dir(pid)
    try:
        from .config import APP_ROOT
        rel = str(d.relative_to(APP_ROOT)).replace("\\", "/")
    except ValueError:
        rel = str(d)
    return {"folder": str(d), "relative": rel}


def create_project(name: str = "Untitled certificate") -> dict[str, Any]:
    pid = new_id("p")
    d = _new_project_folder(pid, name)
    (d / "assets").mkdir(parents=True, exist_ok=True)
    (d / "fonts").mkdir(exist_ok=True)
    data = new_project_data(pid, name)
    save_project(pid, data)
    return data


def load_project(pid: str) -> dict[str, Any]:
    f = project_dir(pid) / "project.json"
    if not f.exists():
        raise UserError("Project not found. It may have been deleted.", pid, 404)
    try:
        return json.loads(f.read_text("utf-8"))
    except Exception as exc:
        bak = f.with_suffix(".bak")
        if bak.exists():
            log.warning("project.json corrupt, recovering from backup: %s", exc)
            return json.loads(bak.read_text("utf-8"))
        raise UserError("The project file is damaged and could not be opened.", str(exc))


def save_project(pid: str, data: dict[str, Any], from_autosave: bool = False) -> dict[str, Any]:
    d = project_dir(pid)
    if not d.exists():
        d = _new_project_folder(pid, data.get("name") or "")
    else:
        d = _maybe_rename(pid, data.get("name") or "")
    data = dict(data)
    data["id"] = pid
    data["updatedAt"] = now()
    to_disk = data
    if from_autosave and not load_settings().get("autosaveParticipants", True):
        to_disk = {**data, "participants": [], "participantsNotSaved": True}
    f = d / "project.json"
    tmp = d / "project.json.tmp"
    tmp.write_text(json.dumps(to_disk, ensure_ascii=False), "utf-8")
    if f.exists():
        try:
            shutil.copyfile(f, d / "project.json.bak")
        except OSError:
            pass
    os.replace(tmp, f)
    return data


def list_projects() -> list[dict[str, Any]]:
    out = []
    _scan()
    for pid0, d in list(_index.items()):
        f = d / "project.json"
        if not f.is_file():
            continue
        try:
            data = json.loads(f.read_text("utf-8"))
        except Exception:
            continue
        out.append({"id": pid0, "name": data.get("name"), "updatedAt": data.get("updatedAt"), "folder": d.name,
                    "participants": len(data.get("participants") or []), "pages": len((data.get("template") or {}).get("pages") or []),
                    "hasTemplate": (d / "template.pdf").exists()})
    out.sort(key=lambda x: x.get("updatedAt") or "", reverse=True)
    return out


def delete_project(pid: str) -> None:
    d = project_dir(pid)
    if d.exists() and ((d / MARKER).exists() or (d / "project.json").exists()):
        shutil.rmtree(d, ignore_errors=True)
    with _index_lock:
        _index.pop(pid, None)


def clear_participants(pid: str) -> dict[str, Any]:
    data = load_project(pid)
    data["participants"] = []
    return save_project(pid, data)


def cleanup_cache(pid: str) -> None:
    shutil.rmtree(project_dir(pid) / "cache", ignore_errors=True)


# ----------------------------------------------------------------------------- bundles
def _write_bundle(src_dir: Path, data: dict[str, Any], include_participants: bool) -> bytes:
    data = dict(data)
    if not include_participants:
        data["participants"] = []
    data["bundleVersion"] = BUNDLE_VERSION
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.json", json.dumps(data, ensure_ascii=False, indent=1))
        for name in ("source.pdf", "template.pdf", "analysis.json", "thumb.png"):
            p = src_dir / name
            if p.exists():
                z.write(p, name)
        for sub in ("assets", "fonts"):
            sd = src_dir / sub
            if sd.exists():
                for p in sd.iterdir():
                    arc = f"{sub}/{p.name}"
                    if p.is_file() and _ALLOWED_MEMBER.match(arc):
                        z.write(p, arc)
    return buf.getvalue()


def export_bundle(pid: str, data: dict[str, Any] | None = None, include_participants: bool = True) -> bytes:
    if data is None:
        data = load_project(pid)
    return _write_bundle(project_dir(pid), data, include_participants)


def _extract_bundle(blob: bytes, target: Path) -> dict[str, Any]:
    if len(blob) > MAX_PROJECT_BYTES:
        raise UserError("The project file is too large.")
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        raise UserError("This is not a valid Certificate Studio project (.certproj) file.")
    total = 0
    names = z.namelist()
    if "project.json" not in names:
        raise UserError("This file does not contain a Certificate Studio project.")
    target.mkdir(parents=True, exist_ok=True)
    for info in z.infolist():
        if info.is_dir():
            continue
        if not _ALLOWED_MEMBER.match(info.filename):
            log.warning("skipping unexpected bundle member %r", info.filename)
            continue
        total += info.file_size
        if total > MAX_PROJECT_BYTES * 2:
            raise UserError("The project file expands to an unsafe size.")
        dest = safe_join(target, *info.filename.split("/"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        with z.open(info) as src, open(dest, "wb") as out:
            shutil.copyfileobj(src, out)
    try:
        return json.loads((target / "project.json").read_text("utf-8"))
    except Exception as exc:
        raise UserError("The project data inside this file is damaged.", str(exc))


def import_bundle(blob: bytes) -> dict[str, Any]:
    pid = new_id("p")
    target = _new_project_folder(pid, "Imported project")
    try:
        data = _extract_bundle(blob, target)
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        with _index_lock:
            _index.pop(pid, None)
        raise
    data["id"] = pid
    register_existing_fonts(target, data)
    return save_project(pid, data)


def register_existing_fonts(target: Path, data: dict[str, Any]) -> None:
    """(Re-)register fonts extracted from the template PDF for a project directory."""
    from . import fonts as fontreg
    try:
        an = json.loads((target / "analysis.json").read_text("utf-8"))
    except Exception:
        return
    emb = an.get("embeddedFonts", {})
    changed = False
    ids = []
    for base, info in emb.items():
        fname = info.get("file") or ""
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", fname):
            continue
        path = target / "fonts" / fname
        if not path.exists():
            continue
        e = fontreg.register_project_font(path, info["family"], key=f"{data.get('id') or read_project_id(target)}/{fname}")
        if e:
            if e["id"] != info.get("fontId"):
                info["fontId"] = e["id"]
                changed = True
            ids.append(e["id"])
    if changed:
        (target / "analysis.json").write_text(json.dumps(an), "utf-8")
    data["projectFontIds"] = ids


# ----------------------------------------------------------------------------- library
def library_list() -> list[dict[str, Any]]:
    out = []
    for d in LIBRARY_DIR.iterdir():
        f = d / "project.json"
        if not f.is_file():
            continue
        try:
            data = json.loads(f.read_text("utf-8"))
        except Exception:
            continue
        out.append({"id": d.name, "name": data.get("libraryName") or data.get("name"), "savedAt": data.get("updatedAt"),
                    "pages": len((data.get("template") or {}).get("pages") or []), "hasThumb": (d / "thumb.png").exists()})
    out.sort(key=lambda x: x.get("savedAt") or "", reverse=True)
    return out


def library_dir(lid: str) -> Path:
    check_id(lid, "template id")
    return safe_join(LIBRARY_DIR, lid)


def save_to_library(pid: str, data: dict[str, Any], name: str) -> dict[str, Any]:
    lid = new_id("t")
    blob = export_bundle(pid, data, include_participants=False)
    target = library_dir(lid)
    d2 = _extract_bundle(blob, target)
    d2["libraryName"] = (name or data.get("name") or "Template").strip()[:120]
    d2["participants"] = []
    (target / "project.json").write_text(json.dumps(d2, ensure_ascii=False), "utf-8")
    try:
        from .render import Renderer
        import pymupdf as fitz
        doc = fitz.open()
        Renderer(target, d2).render_page(doc, d2["template"]["pages"][0], None, 0)
        doc[0].get_pixmap(matrix=fitz.Matrix(0.4, 0.4)).save(str(target / "thumb.png"))
    except Exception as exc:
        log.warning("library thumbnail failed: %s", exc)
    return {"id": lid, "name": d2["libraryName"]}


def project_from_library(lid: str) -> dict[str, Any]:
    src = library_dir(lid)
    if not (src / "project.json").exists():
        raise UserError("Template not found in the library.", lid, 404)
    pid = new_id("p")
    meta = json.loads((src / "project.json").read_text("utf-8"))
    target = PROJECTS_DIR / folder_name_for(meta.get("libraryName") or meta.get("name") or "Template")
    shutil.copytree(src, target, ignore=shutil.ignore_patterns("cache", "thumb.png"))
    (target / MARKER).write_text(pid, "utf-8")
    with _index_lock:
        _index[pid] = target
    data = json.loads((target / "project.json").read_text("utf-8"))
    data["id"] = pid
    data["name"] = data.get("libraryName") or data.get("name")
    data["participants"] = []
    register_existing_fonts(target, data)
    return save_project(pid, data)


def delete_library(lid: str) -> None:
    shutil.rmtree(library_dir(lid), ignore_errors=True)
