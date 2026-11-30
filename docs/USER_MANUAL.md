# Certificate Studio – User Manual

## Starting and stopping

* **Start:** double-click `start_certificate_studio.bat` (Windows) or `start_certificate_studio.sh` (Linux). A small window
  shows the status and your browser opens `http://127.0.0.1:8765/` (another port is chosen automatically if 8765 is busy).
  Keep that window open while you work.
* **Stop:** simply **close the browser tab** – Certificate Studio saves your work and stops itself about 10 seconds later
  (a page refresh does not stop it, and a running export is always allowed to finish). Shutting down the computer also ends it.
  You can also use *Menu → Stop server* or close the launcher window. Turn automatic stopping off in
  *Settings → Output & saving* if you prefer to keep the server running.
* **Start screen:** create a new project, try the sample, open a template from your library or a `.certproj` file,
  or resume a recent project (projects are recovered automatically after a crash or power cut).

## Step 1 – Template setup

1. Drag your PDF onto the upload area. Any page size, portrait or landscape, single or multi-page.
2. **Certificate pages:** each card is a page of *one* certificate.
   * Rename pages (e.g. *Front*, *Back*), change their order with ← →, rotate with ⟲ ⟳, remove pages you don't need.
   * Pages of the PDF that are not used appear faded; click *Add to certificate* to include them.
   * *Add blank page* adds an empty back side (useful for double-sided printing).
   * Click a thumbnail to zoom.
3. **Analyse template**
   * *Preserve original design* (recommended): the original page is kept exactly as designed; fields are placed on top.
   * *Fully editable*: every text, image and shape becomes its own object (fonts are matched to installed fonts).
   * *Recognise text in scanned pages (OCR)* needs Tesseract (see Troubleshooting).
   * *Ask local AI model* uses Ollama on your computer to label text (optional).
   * Click **AI Analyse Template**, or **Manual editing** to place all fields yourself.
4. **Detected elements:** purple boxes are participant-specific fields. For each element you can rename it, change its type
   (Participant Name, ID Number, Date, Logo…), switch **Static/Dynamic**, tick **Editable** (turns it into a separate editable
   object and removes it from the original background) or delete it. *Add name field / Add ID field / Add text* create new fields.

**Certificate ID:** labels such as *Certificate ID*, *Cert ID*, *Cert Number*, *Certificate No.*, *Certificate Registration
Number*, *Cert Record Number*, *Serial No.*, *Credential ID*, *Reference No.* or *No. Sijil* are recognised. If the template shows
an example value (e.g. `Certificate ID: CERT-2026-0001` or `CERT-XXXX`) it becomes the numbering pattern; if the label is followed
by empty space or a line, a field is placed right next to it. Use *Add certificate ID field* if your template has none.

**How fields are found:** placeholders like `{NAME}`, `{{name}}`, `<<NAME>>`, `[NAME]`, `{IC_NUMBER}`; sample text such as
“Participant Name”, “John Doe”, “XXXXXX-XX-XXXX”; a larger/script line right after “This certificate is awarded to”; or an empty
area (often with a line) after such a sentence.

## Step 2 – Participant data

* **Paste text** – almost any format works, including:
  `John Doe (123456789012)`, `John Doe, 123456789012`, `John Doe - 123456789012`, `John Doe: 123456789012`,
  name and ID on separate lines, numbered/bulleted lists, WhatsApp copies, tables copied from Excel, ASCII and Markdown tables.
  Lines that cannot be understood are listed so you can add them by hand. Click **Parse data**.
* **CSV / Excel** – choose the worksheet, check the automatic column mapping (Participant name / ID number / Certificate number /
  Custom field / Ignore) and click *Import*. Custom fields become tokens such as `{COMPANY}`.
* **Google Sheets** – paste the link of a sheet shared as *Anyone with the link can view* (or published to the web).
  Private sheets cannot be read – download them as CSV/Excel instead.
* **Certificate ID** (shown when the template has a certificate ID field): type the **first certificate ID** (e.g. `CYT-2026-0101`)
  or just the **start number**. Every participant gets the next number in list order – with 50 participants that is
  `CYT-2026-0101` … `CYT-2026-0150`. With *Number participants automatically* on, the IDs stay in sequence when you add, remove,
  sort or reorder people; turn it off to type IDs by hand or to keep IDs imported from a spreadsheet column.
* **Replace list / Add to list** decides what happens to existing participants.
* **Options:** convert names to UPPERCASE; ID formatting: *Malaysian IC* (12 digits → `XXXXXX-XX-XXXX`), *No formatting*,
  *Custom pattern* (`#` = one character, e.g. `####-####-####`) or *Preserve original input*.
  IDs that are not 12 digits are kept exactly as typed and flagged. 11-digit IDs are flagged because Excel often drops the
  first zero – click **Restore leading zero** to fix them.
* **Table:** edit cells directly, search, filter by status, sort by clicking column titles, reorder (↑ ↓), duplicate, delete,
  select rows (used by *Export → Selected*). **Validate all** re-checks duplicates and missing data. Undo/redo with Ctrl+Z / Ctrl+Y.

## Step 3 – Review & edit

* **Toolbar:** page tabs (Front/Back…), zoom, *Fit*, grid, snapping, rulers, outlines of original elements, **Fields** (show
  `{NAME}` instead of data) and **Preview PDF** (renders the current participant exactly as it will be exported).
* **Tools (left):** select, pan (or hold Space), text, insert field, rectangle, rounded rectangle, ellipse, line, arrow, polygon,
  image, logo, signature image, QR code, barcode.
* **Canvas:** click to select, Shift+click or drag a box for multiple selection, drag to move, handles to resize/rotate,
  pink guides show alignment with the page and other elements. Elements outlined with dashed blue lines belong to the original
  background – select one and click **Make editable** to change it, or **Remove from certificate**.
* **Design tab:** position, size, rotation, opacity, layer order and type-specific settings:
  * Text: content with *Insert dynamic field*, font (bundled, installed, from the PDF, Google Fonts download, or upload .ttf/.otf),
    size, bold/italic/underline, colour, alignment (left/centre/right/**justify**), vertical alignment, line & letter spacing,
    wrap, **Shrink text to fit**, background, outline and shadow.
  * **Fields inside sentences:** you can type a field anywhere in a paragraph, e.g. `In recognition of {NAME}'s successful
    completion…`. Paragraphs keep their font size and wrap onto new lines inside the box width (justified paragraphs stay
    justified). *Shrink text to fit* is meant for single fields such as the name line; if a sentence has it switched on, typing a
    field turns it off automatically so the text wraps instead of shrinking.
  * Images: replace, crop, flip; keep aspect ratio.
  * Shapes: fill, stroke, width, corner radius, dashes. PDF vector shapes can be recoloured.
  * QR/Barcode: content with fields (e.g. a verification URL with `{CERTIFICATE_NUMBER}`), colours, error correction.
* **Layers tab:** order, show/hide, lock. **Pages tab:** add, duplicate, delete, reorder pages; page size, background, page mode
  (participant / static / blank). **Fields tab:** event information (`{COURSE_NAME}`, `{DATE}`, `{VENUE}`, `{TRAINER}`, custom fields)
  and the **certificate number generator** (`CERT-{YYYY}-{SEQ}`, prefix, year, start, digits).
* **Participant bar:** first/previous/next/last, jump to a number, search by name or ID. Changes to the template apply to
  everyone. Tick **This participant only** to adjust one person (e.g. a very long name) – an orange outline marks such
  overrides; *Reset* removes them.
* **Check tab → Check all:** checks every certificate for missing names/IDs, duplicate IDs/names, text overflow, overlapping
  text, missing field values, font problems, missing images, empty pages and page sequence. Click a participant to jump to it;
  tick *navigator: problems only* to step through problem certificates only.

Keyboard: Ctrl+S save · Ctrl+Z/Y undo/redo · Delete · Ctrl+C/V/D copy/paste/duplicate · Ctrl+G / Ctrl+Shift+G group/ungroup ·
Ctrl+A select all · arrows nudge (Shift = 10 pt) · Ctrl+wheel zoom · Space+drag pan · 0 fit · Page Up/Down previous/next participant.

## Step 4 – Export

* **One combined PDF** (Participant 1 Front, Back, Participant 2 Front, Back, …) or **Individual PDFs in a ZIP**
  (each file contains all pages of one participant). File name pattern e.g. `{NAME}_{ID_NUMBER}` – invalid characters are replaced
  and duplicates get `_2`, `_3`.
* **Which participants:** all, selected rows, only those that passed the check, a range, or individually chosen.
* **Quality & page:** image quality (original / 200 dpi / 150 dpi / custom), page size (template, A4, A3, A5, Letter, Legal)
  and orientation, font embedding, PDF metadata. Save your settings as a **preset**.
* **Generate** shows progress, current participant and time left; **Cancel** stops without leaving partial files.
  The summary shows totals, failures (with **Retry failed**), warnings, file size and duration, with *Open output folder*,
  *Download*, *Generate again* and *Return to editor*.
* Output goes to `exports/<Project name>/` inside the Certificate Studio folder (change in Settings or per export).
* Certificates with a certificate number are added to a local register; *Menu → Verify a certificate* looks them up.

## Projects, library and privacy

* Projects are saved in `projects/<Project name>/` inside the Certificate Studio folder (autosave and *Save project*,
  `Ctrl+S`); *Menu → Open project folder* opens it. The `projects` and `exports` folders are git-ignored. *Menu → Download project file* saves a portable `.certproj`
  (with or without participant data); *Open project file* restores it on any computer.
* *Save template to library* stores the design (never participant data) for future events.
* *Clear participant data* removes all names/IDs from a project; *Delete project* removes it completely. In Settings you can turn
  off autosaving participant data.
