# LexiTrace Version History

## `Version 2` (`v2.0.0`) — Study-Note Synthesis, Persistent Diagram Studio, Embedded Fonts & Verifiable Examples

- **Study-Note Engine & Research Provenance:**
  - Adaptive topic clustering (`Auto (Optimal Topics)` or explicit counts `1–50`), external LLM synthesis integration (`Gemini`, `Claude`, `OpenAI`) skipping redundant local `Qwen` calls when configured, and upgraded local academic fallback.
  - Explicit visual and markdown separation between lecture material (`Worked Lecture Example (From Transcript)`), `AI Academic Clarification:`, `Worked Practice Example (AI-Generated):`, `Scientific Correction:`, and `Note on ASR Uncertainty:`.
  - Deterministic Python `ast` calculation verification (`_verify_worked_example_calculations`) catching arithmetic errors and preventing forced toy arithmetic on non-quantitative conceptual lectures.
- **Interactive Diagram Studio & Lecture Timestamps:**
  - Persistent drawing tool selection across consecutive shapes (`Arrow`, `Rectangle`, `Diamond`, `Freehand`, `Connect A -> B`, etc.), active tool indicator badge, object moving without tool drop, and `Escape` / explicit **Deselect Tool**.
  - SQLite `lecture_diagrams` schema migration adding `timestamp_sec` and `timestamp_label`, `Time: MM:SS` input + **Sync** button from audio playback, duplicate-save debouncing, clickable `@ MM:SS` timestamp seeking, and standalone/attached diagram export inclusion.
- **Embedded Handwriting PDF Export & Images:**
  - Bundled SIL-OFL `Caveat-Variable.ttf`, `Kalam-Regular.ttf`, and `Kalam-Bold.ttf` fonts embedded directly via base64 `@font-face` into HTML/PDF (`/FontFile2` verified), paired with monospace `Consolas` math blocks, Devanagari rendering, and Urdu RTL (`dir="rtl"`) layout.
  - Inline image clipboard paste (`Ctrl+V`) and file upload with resize/alignment/reorder controls and self-contained PDF embedding.
- **Production Hardening & Documentation:**
  - Enabled SQLite `WAL` mode + `busy_timeout`, startup job recovery (`recover_interrupted_jobs`), single-worker multi-threaded Gunicorn configuration binding `$PORT` in `app/Dockerfile`, `render.yaml` Blueprint with Persistent Disk specification, research-oriented `README.md`, and complete [`docs/USER_GUIDE.md`](USER_GUIDE.md).

---

## `v0.0.1` — Version Zero (Initial Public Repository & Application Foundation)

Early working research-to-application release establishing the repository structure, empirical research phases (`Phase1_Baseline/`, `Phase2_Pilot/`, `Phase2_Calibration/`, `Phase2_StageB/`, `Phase2_StageC/`), frozen research specification (`app/services/frozen_spec.py`), initial note-by-note Flask workspace, Colab T4 HTTP worker (`LexiTrace_Colab_T4_Worker_v2.ipynb`), and 6-language export foundation.
