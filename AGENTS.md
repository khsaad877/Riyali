# Riyali Project Instructions

- **Issue Tracker:** Local markdown under `.scratch/` (`status` field: `ready-for-agent`, `in-progress`, `done`).
- **Domain Glossary:** `GLOSSARY.md` (use exact glossary terms across specs, code, UI labels, and tests).
- **Architecture Decisions:** `docs/adr/`.
- **Tech Stack:** Python 3.9 standard library HTTP server + SQLite + vanilla HTML/CSS/JS PWA (no Node/npm/external pip packages required).
- **Coding Standards:**
  - Store money as integer `halalas` (`1 SAR = 100 halalas`) in the database and domain logic.
  - Keep modules deep with clear seams; isolate SQLite persistence and HTTP handling cleanly.
  - Write tests using Python's built-in `unittest` module against the application/HTTP API seam with temporary SQLite databases.
  - Enforce strict user isolation (`user_id` scoping on all queries and receipt file access).
