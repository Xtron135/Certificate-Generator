# Architecture

```
Browser (React + TypeScript + Konva)  ──HTTP (127.0.0.1 only)──>  FastAPI (Python)
  Step 1 Template / Step 2 Data /                                   ├─ pdf_engine.py   open/validate, page previews, page arrangement,
  Step 3 Editor / Step 4 Export                                     │                  element analysis, background cleaning
  lib/textLayout.ts  ═══ same algorithm ═══                          ├─ textlayout.py   deterministic text layout (mirrors the editor)
  lib/fonts.ts  (loads the same font files + metrics)               ├─ render.py       document model → PDF (PyMuPDF)
                                                                    ├─ fonts.py        bundled/system/user/PDF-embedded fonts, Google Fonts
                                                                    ├─ ocr.py          Tesseract (optional)
                                                                    ├─ participants.py rule-based parsing, IC formatting, validation
                                                                    ├─ importers.py    CSV / Excel / Google Sheets + column mapping
                                                                    ├─ ai.py           optional Ollama / OpenAI-compatible helper
                                                                    ├─ qc.py           batch quality control
                                                                    ├─ export.py       background export jobs, ZIP, verification register
                                                                    └─ projects.py     autosave, .certproj bundles, template library
```

## Document model

A project (`project.json`) contains the page arrangement, a list of template **pages** (each = one page of every certificate)
and **participants**. A page has a size in PDF points, a background and an ordered list of **elements**
(`text`, `image`, `rect`, `ellipse`, `line`, `arrow`, `polygon`, `vector`, `qr`, `barcode`). Coordinates are points with a
top-left origin; an element is positioned by its top-left corner and rotated clockwise around it (same as Konva).

Text content may contain tokens (`{NAME}`, `{ID_NUMBER}`, `{CERTIFICATE_NUMBER}`, `{COURSE_NAME}`, custom globals, imported
columns). An element whose content contains a token is *dynamic*. Participants can carry per-element **overrides** that are merged
only for that participant.

## Template reconstruction (“preserve original design”)

1. `build_template` copies the chosen PDF pages into `template.pdf`, baking any rotation into the content.
2. `analyze` extracts native text (grouped into lines/paragraphs with font, size, colour, alignment, letter spacing, rotation),
   embedded images (with transform → position/rotation/flip), and vector drawings (clustered into editable path groups).
   Scanned pages are rendered and passed to Tesseract; graphic regions are found by connected-component analysis.
3. Heuristics classify roles (title, participant name, ID, course, date, venue, signature, logo, QR, border, …) and detect fields:
   placeholders, sample names, ID patterns, labels, and blank space after phrases such as “awarded to”.
4. Each detected element keeps an `origin` record in `analysis.json`. The page background is the original vector page; when an
   element is *detached* (made editable) or deleted, `clean_background` removes it from the background copy using PDF
   redaction (text only / covered vector art only), image deletion by xref, or a colour-matched cover for raster pages.
5. Fonts: PDF fonts are matched to installed/bundled families by name; embedded TrueType/OpenType fonts are extracted and used
   when no installed match exists and they contain the needed glyphs.

## WYSIWYG text

The editor never relies on the browser's text layout. Both sides use the same font file (served by the backend), the same advance
width table (`/api/fonts/metrics/{id}`) and the same layout algorithm (wrapping, auto-fit binary search, alignment, baseline).
The editor draws glyph by glyph at the computed positions. `frontend/src/lib/textLayout.test.ts` checks the TypeScript results
against fixtures produced by the Python implementation (`tools/make_layout_fixture.py`).

## Export pipeline

Elements of a page are split into consecutive static/dynamic runs. Static runs (including the cleaned background) are rendered
once into a one-page PDF and placed with `show_pdf_page`, so a 1 000-page PDF shares a single copy of backgrounds, images and fonts.
Dynamic elements are drawn per participant. Single-PDF exports render straight into the output document (500 two-page certificates:
~2 s, ~1 MB); ZIP exports render one document per participant. Jobs run in a background thread with progress, ETA, cancellation
(partial files removed), per-certificate error capture and retry. MuPDF calls are serialised with a global lock.

## Automatic shutdown

Each open tab posts `/api/heartbeat` every 10 s and sends `/api/bye` with `navigator.sendBeacon` on `pagehide`.
`lifecycle.Watchdog` stops uvicorn when no tab is left for 10 s (covers reloads), when no heartbeat arrived for 10 min
(crashed browser / discarded tab – generous because background tabs are throttled), or 15 min after start if no tab ever
connected. It never stops while an export job is running. Unsaved edits are flushed with a `keepalive` request on `pagehide`.

## Security & privacy

* Server binds to `127.0.0.1`; requests with another `Host` header or a foreign `Origin` are rejected (DNS-rebinding / CSRF guard).
* IDs and paths are validated; every file path is resolved inside its base folder; uploaded ZIP bundles are extracted with a
  whitelist of member names; file names are sanitised (including Windows reserved names).
* No telemetry, no external calls except: Google Sheets import and Google Fonts download (when the user asks), and cloud AI only
  when configured *and* confirmed per request.

## Requirement checklist

Legend: ✅ implemented and covered by automated tests or end-to-end browser runs · ☑️ implemented, verified manually only ·
⚠️ implemented but not verifiable in the development environment · ❌ not implemented

| Area | Requirement | Status |
|---|---|---|
| Launch | Windows `.bat` launcher (Python detection, optional winget install, venv, dependency install, single instance, browser) | ⚠️ written for Windows, not executed on Windows during development – please test |
| Launch | Linux `.sh` launcher (+ `.desktop` entry, terminal re-spawn) | ✅ fresh install + start tested on Linux |
| Launch | Single instance / port fallback / in-app stop / `backend/stop.py` | ✅ |
| Launch | Automatic stop when the last browser tab closes (heartbeat + close beacon, reload-safe, waits for running exports) | ✅ unit, launcher and real-browser tests |
| Step 1 | Upload, preview, zoom, rotate, reorder, remove, select pages, blank page, page naming | ✅ |
| Step 1 | Portrait / landscape / custom sizes / multi-page | ✅ |
| Step 1 | Native text, image and vector extraction with positions, fonts, colours, rotation | ✅ |
| Step 1 | Placeholder / sample-name / blank-gap / ID-pattern field detection | ✅ |
| Step 1 | Certificate ID section detection (Certificate ID / Cert No / Registration / Record / Serial / Credential / No. Sijil …), sample value → numbering pattern, empty label → field placed beside it | ✅ |
| Step 2 | Certificate ID numbering: first ID / start number → sequential IDs for all participants, automatic re-numbering | ✅ |
| Step 1 | Role classification (title, course, date, venue, trainer, organisation, signature, logo, QR, border, …) | ✅ (heuristic) |
| Step 1 | OCR for scanned PDFs; raster graphic region detection; cover-and-replace | ✅ (Tesseract installed) |
| Step 1 | Confirmation table: rename, change type, static/dynamic, editable, add, delete | ✅ |
| Step 1 | Local AI (Ollama) labelling of template text | ⚠️ implemented, not tested with a live model |
| Step 2 | Plain-text formats A–J, tables, WhatsApp copies, mixed formats, unparsed-line report | ✅ |
| Step 2 | Uppercase option, MyKad formatting, leading zeros, invalid IDs kept & flagged, custom/none/preserve modes | ✅ |
| Step 2 | Editable table: edit, add, delete, duplicate, reorder, search, sort, status, confidence, undo/redo | ✅ |
| Step 2 | CSV (UTF-8, BOM, cp1252, `, ; tab`), XLSX (worksheet choice), column mapping with auto-detection | ✅ |
| Step 2 | Legacy `.xls` via xlrd | ☑️ code path present, no `.xls` test file |
| Step 2 | Google Sheets (public / published links) with clear private-sheet message | ✅ (mocked network) |
| Step 2 | Google OAuth for private sheets | ❌ (optional; users download CSV instead) |
| Step 2 | AI parsing via Ollama / cloud with consent | ⚠️ implemented, not tested with a live model |
| Step 3 | Canvas editor: zoom, pan, fit, grid, rulers, snap, alignment guides, multi-select, marquee, group/ungroup, layers, lock, copy/paste/duplicate, delete, undo/redo | ✅ |
| Step 3 | Text properties incl. auto-fit, wrap, spacing, outline, shadow, background | ✅ |
| Step 3 | Fonts: bundled, system, PDF-embedded, upload, Google Fonts download | ✅ (Google download needs internet) |
| Step 3 | Images: move/resize/rotate/crop/replace/flip/opacity/keep ratio | ✅ |
| Step 3 | Shapes: rect, rounded rect, ellipse, line, arrow, polygon, QR, Code 128 barcode, signature/logo images | ✅ |
| Step 3 | Polygon vertex editing on canvas | ❌ (polygon can be moved/resized/recoloured) |
| Step 3 | Inline text editing on canvas | ☑️ double-click focuses the text box in the side panel |
| Step 3 | Dynamic fields, global fields, custom fields, certificate number generator | ✅ |
| Step 3 | Multi-page editing, page add/delete/duplicate/reorder/resize | ✅ |
| Step 3 | Participant navigation/search/jump, per-participant overrides | ✅ |
| Step 3 | Batch QC (missing, duplicates, overflow, overlap, fonts, images, empty pages) | ✅ |
| Step 4 | Single PDF with correct page pairing; ZIP with one complete PDF per participant | ✅ |
| Step 4 | File-name patterns, sanitising, unique suffixes | ✅ |
| Step 4 | Range: all / selected / passed / range / individual | ✅ |
| Step 4 | Progress, ETA, cancel, retry failed, summary, open folder, download | ✅ |
| Step 4 | Page size / orientation, image quality, font subsetting, metadata, presets | ✅ |
| Extras | Template library, project bundles, autosave & recovery, local verification register, dark mode | ✅ |
| Perf | 500 two-page certificates (single PDF) | ✅ ~2 s |
