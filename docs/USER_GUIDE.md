# LexiTrace User Guide (`Version 2`)

Welcome to **LexiTrace**, an academic lecture-to-study-notes workspace designed to help you turn recorded lectures into structured, verifiable, diagram-supported study notes and handwritten-style PDF packets.

---

## 1. Getting Started

### System Requirements
- **Python:** `3.11+`
- **Media Extraction (Optional for non-WAV uploads / URLs):** `ffmpeg` available on system `PATH`
- **PDF Rendering:** Microsoft Edge, Google Chrome, or Chromium (bundled in Docker; WeasyPrint supported as fallback)
- **Inference Hardware (Choose One):**
  - External LLM API key (e.g., Google Gemini, Anthropic Claude, or OpenAI) for fast study-note synthesis, paired with local or Colab T4 Whisper ASR.
  - CUDA GPU (`>= 6 GiB` VRAM) or remote Google Colab T4 session via [`app/colab_worker/LexiTrace_Colab_T4_Worker_v2.ipynb`](../app/colab_worker/LexiTrace_Colab_T4_Worker_v2.ipynb).
  - Offline `Interactive Demo Mode` (`sample_stub`) for exploring the workspace or testing without downloading weights.

### Installation & Environment Setup
1. Clone the repository and install application dependencies:
   ```bash
   git clone https://github.com/syed102003/LexiTrace.git
   cd LexiTrace
   pip install -r app/requirements.txt
   ```
   *(Optional, only if running local Whisper/Qwen/NLLB ML models on your machine:)*
   ```bash
   pip install -r app/requirements-ml.txt
   ```
2. Copy `app/.env.example` to `.env` in the repository root and set `LEXITRACE_APPDATA_DIR` to the folder where LexiTrace should store your SQLite database, uploaded recordings, pasted images, and logs:
   ```bash
   cp app/.env.example .env
   ```
   Key environment variables:
   - `LEXITRACE_APPDATA_DIR`: Persistent storage path (defaults to `D:\LexiTrace\AppData` on Windows when unset; `/data/AppData` in Docker).
   - `LEXITRACE_BACKEND_MODE`: `auto`, `local_gpu`, `local_cpu`, `remote_worker`, `colab_remote`, or `sample_stub`.
   - `LEXITRACE_SECRET_KEY`: Random production secret key.
   - `LEXITRACE_LLM_PROVIDER`, `LEXITRACE_LLM_MODEL`, `LEXITRACE_LLM_API_KEY`: Optional default LLM provider configuration.

### Starting, Opening, Stopping & Restarting
- **Start locally:**
  ```bash
  python app/run.py
  ```
- **Start with production WSGI (Windows):**
  ```bash
  waitress-serve --listen=127.0.0.1:5000 app.wsgi:application
  ```
- **Start with production WSGI (Linux/macOS):**
  ```bash
  gunicorn --bind 0.0.0.0:5000 --workers 1 --threads 8 --timeout 300 app.wsgi:application
  ```
- **Open in Browser:** Navigate to `http://127.0.0.1:5000`.
- **Stop & Restart:** Press `Ctrl+C` in the terminal to stop the server. All saved notes, diagrams, images, and lectures persist in SQLite (`<LEXITRACE_APPDATA_DIR>/db/lexitrace.db`). If the server stops while a job is processing, restarting LexiTrace automatically marks that job as `interrupted` so you can click **Retry** safely.

---

## 2. Lecture Processing

![LexiTrace Lecture Intake Screen](assets/01_intake_screen.png)

### Step 1 of 2 — Choose Recording or Link
Click **+ New Lecture** in the top navigation bar (or click **Load Sample Lecture** to test the workspace immediately).

- **Upload Audio / Video:**
  1. Enter an optional **Lecture Title** and **Subject / Course** (e.g., `ECE-301` or `CS-301`).
  2. Drag and drop a lecture recording into the upload area or click **Choose File**.
  3. Supported formats: `.mp4`, `.mkv`, `.webm`, `.mov`, `.wav`, `.mp3`, `.m4a`, `.ogg`, `.flac`, `.aac`.
  4. Click **Continue to Note Settings ->**.
- **Lecture URL:**
  1. Switch to the **Lecture URL** tab and paste a public YouTube, MIT OpenCourseWare, Google Drive, or direct media URL.
  2. Click **Check Link** to verify public access before processing. Private, login-protected, expired, or DRM-restricted URLs are explicitly rejected.
  3. Click **Continue to Note Settings ->**.

### Step 2 of 2 — Configure Study Notes & Engine
Before processing starts:
1. Choose **How many study notes should the AI initially create?** (`Auto (Optimal Topics)`, `5 Notes`, `10 Notes`, `15 Notes`, `20 Notes`, or `Custom` `1–50`).
2. Select **Primary Note Language** (`English`, `Hindi`, `Urdu`, `Kannada`, `Tamil`, or `Malayalam`) and **Note Template** (`Auto-Detect Best Structure`, `General Study Notes`, `Detailed Theory Notes`, `Numerical Solutions`, `Algorithm Notes`, `Exam Revision Notes`, `Formula & Concept Sheet`, or `Concept Map / Visual Notes`).
3. Leave **Suggest editable visual diagrams automatically** checked if you want initial flowchart/concept-map drafts generated where appropriate.
4. Click **Confirm & Generate Study Notes**.

### Configuring LLM Provider & Remote Colab T4 Worker
Click **Settings** in the top-right bar to open **Processing & System Preferences**:
- **Processing Mode:** Choose `Automatic (Best Available Hardware)`, `Local CPU`, `Local GPU`, `Remote Inference Server`, `Remote Colab Worker`, or `Offline Demo Mode`.
- **Study-Note LLM Engine:** Select `Google Gemini API`, `Anthropic Claude API`, `OpenAI API`, or `Offline Local Synthesizer (No External API)`, enter the model name (e.g., `gemini-2.5-flash`), and paste your API key.
- API keys and worker Bearer tokens are held **only in server memory** for your active process and are never written to SQLite or browser storage.
- Click **Test Connection** to verify your active LLM provider or remote worker, then click **Save Settings**.

Progress appears in the left sidebar card (`0%` to `100%`) with stage updates; failed or interrupted jobs show an error message and a **Retry** button.

---

## 3. Generating & Editing Study Notes

![LexiTrace Study Notes Workspace](assets/02_study_workspace.png)

Once processing completes, your lecture opens in the three-column workspace:

### Automatic Topic Organisation & Note Structure
- When `Auto (Optimal Topics)` is selected, LexiTrace cleans spoken boilerplate (greetings, channel reminders, announcements), clusters segments by conceptual transitions, and creates dense, cohesive study sections (`Note 1`, `Note 2`, ...).
- Each note card includes:
  - Checkbox to include/exclude that note from PDF export.
  - Note title field (editable).
  - Timestamp badge (`00:00:00-00:01:02`) — click to open the **Transcript & Audio** drawer and jump audio playback.
  - **Provenance Badge:** `Generated Draft` vs `User Edited`.
  - **Provenance Key** bar indicating color coding for `Worked Example`, `AI Academic Clarification`, `Formula / Final Answer`, `ASR Uncertainty / Warning`, and `Scientific / Math Check`.

### Editing, Selecting, Organising & Regenerating Notes
- **Note Rail (Left):** Click `+ New Note` to create a blank note, use the up/down arrows to reorder notes, or check **Show deleted notes** to restore soft-deleted sections.
- **Formatting Toolbar:** Apply `H2`/`H3`/`P`, **B** (`Bold`), *I* (`Italic`), `Highlight`, Bullet/Numbered lists, `+ Table` / `+Row` / `+Col`, `Formula`, `+ Image`, and `+ Callout` presets (`Quick Tip`, `Important`, `Remember`, `Definition`, `Formula`, `Example`, `Warning`, `Exam Tip`, `Key Concept`).
- **Per-Note Actions:** Click **Regenerate** to re-synthesize only the active note from its linked transcript segments, **Duplicate**, **Split**, **Save**, or **Delete**.
- **Transcript Independence:** Click **Transcript & Audio** in the workspace top bar to inspect or edit ASR transcript segments. Editing a transcript marks affected notes `Needs Review` and shows a top banner (**Refresh Unedited Notes**) without overwriting notes you manually edited.

---

## 4. Diagram Studio

![LexiTrace Diagram Studio](assets/03_diagram_studio.png)

Click **+ Create Diagram for Note** inside any note's **Visual Diagrams** section (or **Edit in Studio** on an existing/suggested diagram) to open **Visual Diagram Studio**.

### Persistent Drawing Tools & Canvas Controls
1. **Select a Tool:** Click `Rectangle`, `Rounded`, `Square`, `Circle`, `Ellipse`, `Diamond`, `Arrow`, `Line`, `Connect A -> B`, `Text Box`, `Label`, `Highlight`, or `Freehand` (or use keyboard shortcuts `R`, `U`, `C`, `E`, `D`, `A`, `L`, `K`, `T`, `F`).
2. **Draw Multiple Shapes Consecutively:** The active tool badge (`Active Tool: ...`) stays locked on your chosen shape/arrow tool across multiple drawings so you can draw flowcharts or concept maps without re-selecting the tool after every stroke.
3. **Move / Edit Without Losing Tool:** Clicking directly on an existing shape lets you drag/move it without leaving your drawing tool (`Shift + drag` draws a new shape even over existing items). Double-click any shape or edit the **Properties** panel on the right to change text, colors, border width, font size, width/height, or rotation.
4. **Deselect / Return to Select Mode:** Press `Esc`, press `V`, click **Select / Move (Esc)**, click the active tool button a second time, or click **Deselect Tool (Return to Select)**. Press `Delete`/`Backspace` to remove the selected shape or `Ctrl+Z` to undo.

### Lecture Timestamps, Saving & Playback Seek
- **Auto-Populated Timestamp:** Opening Diagram Studio for a new diagram pre-fills the `Time:` input (`MM:SS`) from your current lecture audio playback position (or the attached note's start time).
- **Sync & Manual Edit:** Click **Sync** at any time to grab the current audio player timestamp, or type any custom `MM:SS` / `HH:MM:SS` value.
- **Standalone vs Attached Placement:** Use the note selector dropdown next to `Save Diagram` to attach the diagram to a specific note or keep it `Standalone in Document`.
- **Save & Duplicate Guard:** Click **Save Diagram** to persist full editable vector JSON and SVG snapshot into SQLite. Rapid double-clicks are debounced safely.
- **Click-to-Seek & Export:** Saved diagrams (both attached and standalone) display clickable `@ MM:SS` timestamp pills in the workspace and Diagram Studio list — clicking a timestamp jumps the audio player to that moment. Only saved diagrams (never unsaved canvas drafts) are included in Live Preview and PDF exports.

---

## 5. Images in Notes

You can insert lecture slide captures, board photos, or handwritten sketches directly into any note:
- **Paste with `Ctrl+V`:** Focus inside any note editor body and press `Ctrl+V` with an image on your clipboard. LexiTrace automatically uploads the image to `/api/lectures/<id>/images` and inserts it as an editable `<figure>` at your cursor.
- **Upload File:** Click **+ Image** in the formatting toolbar and select a `.png`, `.jpg`, `.webp`, or `.gif` file.
- **Resize, Align, Move, Replace, Delete:** Click any inserted image to open the floating **Image** bar:
  - Drag the **Width** slider (`140px–760px`) or click preset sizes (`25%`, `50%`, `75%`, `100%`).
  - Click **Left**, **Center**, or **Right** alignment.
  - Click **Up** / **Down** to move the image above or below adjacent paragraphs.
  - Click **Replace** to swap the image file, **Delete** to remove it, or **Done** to dismiss the control bar.
- Inserted images are stored safely under `<LEXITRACE_APPDATA_DIR>/images/` and embedded as base64 data URIs when exporting standalone PDFs so no external image links break.

---

## 6. Numerical Examples & Deterministic Calculation Checks

LexiTrace distinguishes lecture-derived math from AI practice supplements:
- **Lecture-Provided Worked Examples (`Worked Lecture Example (From Transcript)`):** When the speaker walks through numbers, equations, or traces, LexiTrace preserves `Problem:`, `Given:`, `Formula:`, `Step-by-Step Solution:`, `Final Answer:`, and `Interpretation:` inside green/blue notebook blocks.
- **ASR Uncertainty Flagging (`Note on ASR Uncertainty:`):** When spoken numbers or symbols come from segments flagged as acoustically/ASR uncertain, LexiTrace adds an amber warning telling you to verify digits against the recording rather than inventing unstated values.
- **Supplementary Practice Examples (`Worked Practice Example (AI-Generated)`):** On quantitative, algorithmic, signal-processing, statistical, or physics topics lacking an explicit worked example, LexiTrace generates a 6-part worked example clearly labeled `AI-Generated`. Purely conceptual/qualitative/ethics topics do not receive forced numerical examples.
- **Deterministic Arithmetic Verification (`Calculation Verification Warning:`):** Every synthesized section passes through Python `ast` arithmetic evaluation (`_verify_worked_example_calculations`). If any claimed equality `lhs = rhs` fails verification beyond tolerance, LexiTrace preserves the warning explicitly with the evaluated result.

---

## 7. Multilingual Notes (`English`, `Hindi`, `Urdu` & More)

- **Viewing & Translating:** Use the **Language** selector in the workspace bar (`English`, `Hindi`, `Urdu`, `Kannada`, `Tamil`, `Malayalam`) and click **Translate** (for all notes) or **Translate Note** / **Force Overwrite** inside individual notes.
- **Right-to-Left (Urdu):** Switching to **Urdu** sets `dir="rtl"`, right-aligns text and tables cleanly, and applies Urdu RTL typography in both the editor and live preview/PDF.
- **Preservation & Stale-State Tracking:** Manual translation edits trigger an **Edited & Protected** badge so automatic retranslation will not overwrite your corrections unless you click **Force Overwrite**. Modifying an English note marks its translations **Outdated — English Edited** (`stale`).

---

## 8. Handwritten Notebook PDF Export

![LexiTrace Handwritten Notebook Preview](assets/04_notebook_preview_en.png)

Click **Export PDF** in the workspace top bar to open **Export Polished Study Document**:
1. Edit the **Document Title**, choose **Export Language**, and toggle **Include selected notes & diagrams only**.
2. Click **Update Title & Preview** to refresh the full document preview (including Table of Contents, ruled notebook margins, green/blue/purple/red provenance blocks, monospace `Consolas` formula cards, embedded vector SVG diagrams with `@ MM:SS` badges, and uploaded/pasted images).
3. Click **Download PDF (.pdf)** for a real PDF rendered with bundled base64-embedded **Caveat** and **Kalam** handwriting fonts (plus **Consolas** math and **Noto / Nirmala** script rendering for Hindi and RTL Urdu), or download **Markdown**, **TXT**, or **JSON**.
4. Server copies of generated exports are also recorded under `<LEXITRACE_APPDATA_DIR>/exports/` and tracked in **Export History**.

---

## 9. Troubleshooting

| Symptom | Cause | Solution |
|---|---|---|
| Startup error or missing dependency | Missing Flask/yt-dlp or wrong Python environment | Run `pip install -r app/requirements.txt` with Python `3.11+` and verify `ffmpeg -version` for audio extraction. |
| **Test Connection** fails for Gemini/Claude/OpenAI | Missing/invalid API key or wrong model name | Re-enter API key in **Settings**, confirm exact model ID (e.g. `gemini-2.5-flash`), and click **Save Settings** before testing. (In multi-worker WSGI configs, always run `--workers 1 --threads 8` so runtime keys stay shared in memory.) |
| Lecture upload / URL processing fails or stalls as `interrupted` | Server restarted mid-job, private/DRM URL, or remote worker disconnected | Click **Check Link** first; ensure Colab worker is running (`worker_server.py`); click **Retry** on interrupted jobs. |
| Diagram doesn't save or timestamps show `00:00` | Invalid timestamp syntax or browser blocked response | Enter `MM:SS`, `HH:MM:SS`, or whole seconds (e.g., `03:45` or `225`), click **Sync** while audio plays, then click **Save Diagram**. |
| Images missing in exported PDF | Image deleted from disk or non-local external URL | Re-insert via `Ctrl+V` or **+ Image** so it uploads into `<LEXITRACE_APPDATA_DIR>/images/`; `pdf_exporter.py` embeds local uploaded images automatically. |
| PDF export fails (`No PDF rendering engine found`) | Headless Chrome/Edge/Chromium missing | Install Edge/Chrome/Chromium or set `LEXITRACE_PDF_BROWSER=/path/to/browser` in `.env`. |
| Hindi/Urdu text renders as boxes on Linux | System script fonts missing on headless Linux container | Install `fonts-noto-core`, `fonts-noto-ui-core`, and `fonts-noto-unhinted` (already included in `app/Dockerfile`). |
| Database locked error | Old SQLite connection outside WAL mode | Ensure only one LexiTrace app instance targets a given `LEXITRACE_APPDATA_DIR`; Version 2 enables SQLite `WAL` mode and `busy_timeout = 5000`. |
