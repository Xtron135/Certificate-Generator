"""Write frontend/src/lib/__fixtures__/layout.json: Python layout results used by the
frontend unit test to prove the editor and the PDF renderer lay out text identically."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app import fonts  # noqa: E402
from app.textlayout import Measurer, layout_text  # noqa: E402

cases = []
for fam, bold in (("Open Sans", False), ("Playfair Display", True), ("Great Vibes", False)):
    fid, _ = fonts.resolve(fam, bold, False)
    metrics = fonts.font_metrics(fid)
    m = Measurer(metrics)
    for text, el in [
        ("NUR AISYAH BINTI MUHAMMAD HAFIZUDDIN ABDULLAH", {"width": 300, "height": 40, "fontSize": 30, "autoFit": True, "minFontSize": 8, "wrap": False, "align": "center", "vAlign": "middle"}),
        ("This certificate is proudly presented to the participant for outstanding effort", {"width": 220, "height": 120, "fontSize": 14, "wrap": True, "align": "justify", "lineHeight": 1.3}),
        ("Line one\nLine two is longer\n", {"width": 400, "height": 80, "fontSize": 18, "wrap": False, "align": "right", "vAlign": "bottom", "letterSpacing": 1.5}),
        ("Supercalifragilisticexpialidocious", {"width": 90, "height": 200, "fontSize": 16, "wrap": True, "align": "left"}),
        ("In recognition of NUR AISYAH BINTI MUHAMMAD HAFIZUDDIN ABDULLAH's successful completion of this workshop", {"width": 260, "height": 18, "fontSize": 12, "wrap": True, "align": "justify", "vAlign": "top"}),
        ("IC No: 010203-04-5678", {"width": 200, "height": 20, "fontSize": 12, "wrap": False, "align": "center", "vAlign": "top"}),
    ]:
        lay = layout_text(el, text, m)
        cases.append({"metrics": metrics, "el": el, "text": text, "expected": {
            "fontSize": lay.font_size, "overflow": lay.overflow,
            "lines": [{"text": l.text, "x": l.x, "baseline": l.baseline, "width": l.width, "gap": l.gap} for l in lay.lines]}})
out = ROOT / "frontend" / "src" / "lib" / "__fixtures__" / "layout.json"
out.write_text(json.dumps(cases))
print("wrote", out, len(cases), "cases")
