# Troubleshooting

Technical details of every error are written to the log file, also visible in *Menu → Troubleshooting log*:

* Windows: `%LOCALAPPDATA%\CertificateStudio\logs\app.log`
* Linux: `~/.local/share/certificate-studio/logs/app.log`

| Problem | Solution |
|---|---|
| **“Python 3.9 or newer is required”** | Install Python from python.org and tick *Add python.exe to PATH* (or let the script install it with winget). Linux: `sudo apt install python3 python3-venv`. |
| **“Could not create a Python virtual environment”** (Linux) | `sudo apt install python3-venv`, then start again. |
| **Installing components fails** | The first start needs internet to download packages (PyMuPDF, FastAPI…). Check proxy/firewall. Behind a proxy set `HTTPS_PROXY` before starting. Delete the `.venv` folder to force a clean reinstall. |
| **Browser doesn't open** | Open the address printed in the window (e.g. `http://127.0.0.1:8765/`). |
| **Port already in use** | Handled automatically – another port (8766, 8767…) is chosen and printed. Set `CS_PORT=9000` to choose a port. |
| **“Certificate Studio is not running”** | The app stops automatically when its tab is closed, when the launcher window is closed, or if a tab was left unused so long that the browser suspended it (no signal for 10 minutes). Start it again; your work was autosaved. To keep it running, untick *Settings → Stop automatically when the browser tab is closed*. |
| **Double-clicking the .sh file opens a text editor** | In the file manager enable *Run executable text files* / choose *Run in Terminal*, or run `chmod +x start_certificate_studio.sh` once. |
| **“This PDF is password-protected”** | Open it in a PDF viewer and *Print → Save as PDF* to remove the password, then upload the new file. |
| **“This PDF is damaged”** | Re-export from the design tool (Canva: *Download → PDF Print*). |
| **Scanned PDF: no text found** | Install Tesseract OCR (Windows: UB-Mannheim installer; Linux: `sudo apt install tesseract-ocr`), restart, analyse again. If it is installed in an unusual place, set its path in *Settings → OCR*. You can always add fields manually. |
| **Name field not detected** | Click *Add name field* in Step 1 or insert `{NAME}` with the `{ }` tool in the editor. Tip: put `{NAME}` in your design. |
| **Text looks different from the original after “Make editable”** | The original font was not available. Pick the right font in *Design → Font*, download it from Google Fonts (*More fonts…*), or upload the .ttf/.otf. Leaving the element in the background keeps it pixel-perfect. |
| **Font warning “cannot display …”** | The chosen font lacks some characters (e.g. Chinese/Tamil). Choose a font that supports them (e.g. a Noto font installed on your system). |
| **A sentence with `{NAME}` became tiny** | The element had *Shrink text to fit* on and *Wrap long lines* off. Tick *Wrap long lines* and untick *Shrink text to fit* (done automatically when you edit the text now), or click *Analyse again* in Step 1 – paragraphs are now detected as wrapping, justified text. |
| **Long names don't fit** | Enable *Shrink text to fit the box* (on by default for names), make the box wider, or use *This participant only* to adjust one certificate. *Check all* lists every overflow. |
| **IC numbers lost their leading 0 (Excel)** | Click *Restore leading zero* on the data page, or format the Excel column as Text before typing IDs. |
| **Google Sheet “is private”** | Share → *Anyone with the link* (Viewer), or download as CSV/Excel and upload it. |
| **Ollama not detected** | Install from ollama.com, make sure it is running, pull a model (`ollama pull llama3.2`), then choose the model in Settings. |
| **“Not enough disk space”** | Free space on the drive of the output folder or choose another folder in the export settings. |
| **Export failed for some participants** | Open the summary list for the reason (e.g. missing image), fix it and click *Retry failed*. |
| **Where are my projects / certificates?** | In the `projects` and `exports` folders inside the Certificate Studio folder (one sub-folder per project). They are git-ignored, so they are not on GitHub – back them up yourself. |
| **Project folder name didn't change after renaming** | A file inside it was open in another program (Windows locks it). Close it – the folder is renamed at the next save. |
| **Start fresh** | Stop the app and delete the data folder (above). Projects you downloaded as `.certproj` are unaffected. |

Advanced settings via environment variables: `CS_PORT` (port), `CS_DATA_DIR` (data folder), `CS_PROJECTS_DIR` (projects folder),
`CS_OUTPUT_DIR` (default export folder),
`CS_NO_AUTOSTOP=1` (never stop automatically), `CS_IDLE_GRACE` (seconds to wait after the last tab closes, default 10),
`CS_HEARTBEAT_TIMEOUT` (seconds without any signal from a tab, default 600), `CS_STARTUP_GRACE` (seconds to wait for the first tab, default 900).
