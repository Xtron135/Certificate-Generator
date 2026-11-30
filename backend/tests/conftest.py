import os
import sys
import tempfile
from pathlib import Path

# Isolate all app data in a temporary directory BEFORE the app modules are imported.
_TMP = Path(tempfile.mkdtemp(prefix="cs-test-"))
os.environ["CS_DATA_DIR"] = str(_TMP / "data")
os.environ["CS_OUTPUT_DIR"] = str(_TMP / "out")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SAMPLES = ROOT / "samples"


@pytest.fixture(scope="session")
def tmp_root() -> Path:
    return _TMP


@pytest.fixture(scope="session", autouse=True)
def ensure_samples():
    if not (SAMPLES / "sample_certificate.pdf").exists():
        import runpy
        runpy.run_path(str(SAMPLES / "make_samples.py"), run_name="__main__")
    yield


def make_project_from_pdf(pdf_bytes: bytes, arrangement=None, analyze=True, ocr=False, mode="hybrid"):
    from app import pdf_engine, projects
    p = projects.create_project("test")
    d = projects.project_dir(p["id"])
    doc = pdf_engine.open_pdf_bytes(pdf_bytes)
    (d / "source.pdf").write_bytes(pdf_bytes)
    arr = arrangement or [{"source": i, "rotation": 0} for i in range(doc.page_count)]
    pdf_engine.build_template(doc, arr).save(d / "template.pdf")
    if analyze:
        res = pdf_engine.analyze(d, use_ocr=ocr, mode=mode)
        p["template"] = {"pages": res["pages"]}
        p["globals"] = [{"key": k, "label": k, "value": v} for k, v in res["globals"].items()]
        p["_report"] = res["report"]
    return p, d
