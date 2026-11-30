"""Generate samples/output/* (example generated certificates) from the bundled sample template and data."""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("CS_DATA_DIR", tempfile.mkdtemp(prefix="cs-sample-"))
sys.path.insert(0, str(ROOT / "backend"))

from app import export, pdf_engine, projects  # noqa: E402
from app.fields import format_cert_number  # noqa: E402
from app.participants import parse_text, validate  # noqa: E402

out_dir = ROOT / "samples" / "output"
shutil.rmtree(out_dir, ignore_errors=True)
out_dir.mkdir(parents=True)

p = projects.create_project("Sample workshop")
d = projects.project_dir(p["id"])
data = (ROOT / "samples" / "sample_certificate.pdf").read_bytes()
(d / "source.pdf").write_bytes(data)
pdf_engine.build_template(pdf_engine.open_pdf_bytes(data), [{"source": 0}, {"source": 1}]).save(d / "template.pdf")
res = pdf_engine.analyze(d, use_ocr=False)
p["template"] = {"pages": res["pages"]}
p["globals"] = [{"key": k, "label": k, "value": v} for k, v in res["globals"].items()]
recs = validate(parse_text((ROOT / "samples" / "sample_participants.txt").read_text("utf-8"))["records"])
recs = [r for r in recs if r["idNumber"]]
for i, r in enumerate(recs):
    r["certNo"] = format_cert_number("CERT-{YYYY}-{SEQ}", i + 1, 4, 2026)
p["participants"] = recs


def run(settings, idx):
    job = export.start_job(d, p, {**settings, "outputDir": str(out_dir)}, idx)
    while job.status in ("queued", "running"):
        time.sleep(0.05)
    assert job.status == "done", job.error
    return job.result


r1 = run({"mode": "single", "outputName": "sample_certificates_combined"}, list(range(len(recs))))
r2 = run({"mode": "zip", "outputName": "sample_certificates_individual", "filenamePattern": "{NAME}_{ID_NUMBER}"}, list(range(3)))
print(r1["filename"], r1["pages"], "pages;", r2["filename"])
