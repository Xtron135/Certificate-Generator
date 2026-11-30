# Certificate Studio — Local Certificate Generator

Generate personalised certificates for workshops, training, seminars, competitions and academic programmes —
**on your own computer**. Upload a PDF template, add participants (paste a list, CSV, Excel or Google Sheets),
fine-tune the layout in a visual editor and export one combined PDF or a ZIP with one PDF per participant.

* 100 % local: the web interface runs at `http://127.0.0.1` and nothing is uploaded anywhere.
* Smart template analysis: finds the name / IC fields (placeholders such as `{NAME}`, sample names, or blank space after
  “This certificate is awarded to”), titles, dates, logos, signatures, borders and shapes. Scanned PDFs are read with OCR.
* Pixel-perfect output: the original page is kept as a vector background; any element can be turned into an editable object.
* Malaysian IC numbers are recognised and formatted automatically (`010203045678` → `010203-04-5678`, leading zeros kept).
* Double-sided / multi-page certificates: every participant’s pages always stay together and in order.

## Quick start

| | Windows | Linux |
|---|---|---|
| 1 | Install **Python 3.9+** from [python.org](https://www.python.org/downloads/) (tick *Add python.exe to PATH*). The start script can also install it for you with `winget`. | `sudo apt install python3 python3-venv` (Debian/Ubuntu) |
| 2 | Double-click **`start_certificate_studio.bat`** | Double-click **`start_certificate_studio.sh`** (choose *Run in Terminal*) or run `./start_certificate_studio.sh` |
| 3 | Your browser opens Certificate Studio automatically. | same |
| Stop | **Automatic:** just close the browser tab (or shut down the PC) – the app stops itself ~10 s later. Or use *Menu → Stop server*, or close the black window. | Same: close the tab, *Menu → Stop server*, or `Ctrl+C` in the terminal. |

The first start creates a private Python environment in `.venv` and downloads the required components (internet needed once,
about 2 minutes). Later starts take a few seconds. Starting it again while it is already running just opens the browser.

On Linux you may need to make the scripts executable once: `chmod +x *.sh "Certificate Studio.desktop"`.
`Certificate Studio.desktop` can be copied to the desktop or `~/.local/share/applications` for a menu entry.

**Optional extras**

* **OCR for scanned certificates** – install Tesseract: Windows: [UB-Mannheim build](https://github.com/UB-Mannheim/tesseract/wiki); Linux: `sudo apt install tesseract-ocr`.
* **Local AI assistance** – install [Ollama](https://ollama.com), run `ollama pull llama3.2`, then choose it in *Menu → Settings → AI*.
  The built-in rule-based parser works without AI.

## The four steps

1. **Template Setup** – upload the PDF, choose/arrange/rotate the pages that form one certificate (e.g. *Front → Back*), then
   click **AI Analyse Template** (or **Manual editing**). Review the detected elements, rename them, change their type,
   mark them static/dynamic, add missing fields.
2. **Participant Data** – paste text in almost any format, upload CSV/Excel (pick the worksheet and map columns) or paste a
   Google Sheets link. Names are converted to UPPERCASE (optional); IDs are validated and formatted; problems are flagged, never silently dropped.
3. **Review & Edit** – a Canva-style editor: text, shapes, images, logos, signatures, QR codes, barcodes, dynamic fields,
   layers, grouping, alignment guides, grid, rulers, undo/redo, multi-page editing, participant preview and per-participant
   overrides. **Check all** runs a quality check over every certificate (overflow, duplicates, missing data, fonts…).
4. **Export** – one combined PDF or individual PDFs in a ZIP (custom file-name pattern), with range selection, progress,
   cancel, retry of failed certificates and an export summary.

Projects are autosaved. Use *Menu → Download project file (.certproj)* to keep or move a project, and
*Save template to library* to reuse a design for future events.

## Where your projects and certificates are saved

Both folders are created automatically **inside the Certificate Studio (GitHub) folder**:

```
Certificate-Generator/
├── projects/                         ← your saved projects, one folder per project
│   ├── Robotics_Workshop_2026/       (template PDF, layout, participant data, images, fonts)
│   └── IRIV_PiControl_Training/
└── exports/                          ← generated certificates, one folder per project
    ├── Robotics_Workshop_2026/
    │   ├── Certificates_Robotics_Workshop_2026_20261130_101500.pdf
    │   └── Certificates_Robotics_Workshop_2026_20261130_103000.zip
    └── IRIV_PiControl_Training/
```

* **`projects/`** – every project is saved automatically (and with *Menu → Save project* / `Ctrl+S`) in its own folder named
  after the project. Renaming the project renames its folder. *Menu → Open project folder* opens it. Projects from older
  versions (stored in your user profile) are moved here automatically the first time you start this version.
* **`exports/`** – each export goes into a sub-folder named after the project. Files are never overwritten (each export has a
  date/time in its name). You can choose another folder per export, or change the default in *Menu → Settings*.
* **Not uploaded to GitHub:** both folders are listed in `.gitignore`, so `git add`, `git commit` and `git push` never include
  your projects, participant names/IC numbers or generated certificates. Pulling updates from GitHub doesn't touch them either.
* **Back-ups / moving to another PC:** copy the `projects` folder (or use *Menu → Download project file (.certproj)*), because
  these folders are not on GitHub. Deleting the Certificate Studio folder deletes them too.
* If the application folder is read-only (e.g. installed under *Program Files*), Certificate Studio falls back to your user
  profile folder and shows the location in *Menu → Settings*.

## Documentation

* [User manual](docs/USER_MANUAL.md)
* [Troubleshooting](docs/TROUBLESHOOTING.md)
* [Architecture & requirement checklist](docs/ARCHITECTURE.md)

## Samples

`samples/` contains example templates (with placeholders, with a blank name area, with a sample name, and a scanned copy),
participant lists (`.txt`, `.csv`, `.xlsx`) and example output in `samples/output/`. On the start screen choose **Try the sample**.

## Folder structure

```
backend/            Python FastAPI server (PDF analysis, OCR, parsing, rendering, export)
  app/              application modules
  tests/            automated tests (pytest)
  launcher.py       single-instance launcher (used by the start scripts)
  stop.py           stops a running instance (advanced: `.venv\Scripts\python backend\stop.py`)
frontend/           React + TypeScript + Konva editor
  dist/             pre-built web app (served by the backend – no Node.js needed)
fonts/              open-licence fonts bundled with the app (see fonts/README.md)
samples/            sample templates, data and generated certificates
projects/           your projects (created automatically, git-ignored)
exports/            generated certificates (created automatically, git-ignored)
docs/               user manual, troubleshooting, architecture
tools/              developer scripts (sample generation, test fixtures)
```

## Development

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m pytest backend/tests                       # backend tests
cd frontend && npm install && npm test && npm run build   # frontend tests + rebuild dist/
python backend/launcher.py                           # run (or: npm run dev with the backend on port 8765)
```

## Privacy

Participant data is processed locally. There is no telemetry or analytics. Cloud AI is off by default and, if you enable it,
the app asks for confirmation before each transfer. Projects and certificates are stored only in the `projects/` and `exports/`
folders described above (both git-ignored); settings, logs, your template library and added fonts are kept in
`%LOCALAPPDATA%\CertificateStudio` (Windows) or `~/.local/share/certificate-studio` (Linux). Use *Menu → Clear participant
data* or *Delete project* to remove personal data.
