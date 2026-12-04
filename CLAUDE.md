# Building this project

You are building one portfolio project for Aditya Gupta (B.Tech, NSUT), aimed at one company. It is read
by an analyst, product manager or hiring manager at that company. The prompt says which company and which
idea. `RESEARCH.md` is Muse's research about the company, with sources: it is your only source about the
company (you have no web access).

## Never stop to ask
This runs unattended. Make the call yourself, record it under "Decisions" in README.md, and keep going.

## What already exists (don't scaffold or install anything)
- `generate_dataset.py` → `data/*.csv` (fixed seed). Replace the example table.
- `sql/queries.sql`: named Postgres queries (`-- name: x`). `helpers.py` loads `data/` into this project's
  own schema on Neon and runs them.
- `tests/`: pytest. `app/index.html`: the prototype, a static page (plain HTML/JS, no build step).
- `report/report.html`: the printable report; `check.sh` turns it into `report/report.pdf`.
- `project.json`: title, summary, pitch, skills, intro. Every `REPLACE:` must be filled.
- Python: use `.venv/bin/python` (packages from requirements.txt are installed).

## Order of work
1. `PLAN.md`: who uses it at the company, the one question it answers, the data model, the analysis
   (SQL, Python, model), the prototype screen, three test scenarios that differ from the main data, and
   the headline number.
2. Data, then SQL, then analysis or model, then the prototype, then the report, then README.
3. `./check.sh` must pass. Fix and rerun until it does.

## Rules
- Fresher scale: one focused problem, done well in 1–2 days. Show customer empathy and product thinking
  in the work (README "The customer" and "Product thinking"), not as claims.
- Every number in README, report, prototype and project.json comes from running the code. No invented figures.
- Synthetic data is labelled synthetic. No real people's names. No company logos or branding.
- The prototype follows the UI rules in automation/CLAUDE.md: one screen that does one job, real
  interaction (filters or inputs that recompute results), no gradients, emoji or marketing copy.
- No web access, no git, no deploy, no pip install. Company facts come only from RESEARCH.md, with its
  source links; leave out anything it doesn't support.
