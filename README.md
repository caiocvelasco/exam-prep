# ExamPrep

**Practice. Simulate. Improve.**

[Live demonstration](https://caiocvelasco-exam-prep.share.connect.posit.cloud/)

A Python/Shiny/DuckDB portfolio application for reasoning practice and short timed assessments. Independent and not affiliated with an examination authority.

## Features
- Study mode with immediate feedback.
- Browser-side countdown with server-enforced deadlines, answer revision, skipping and deferred feedback.
- Three question selection policies and availability counts.
- Separate study analytics and simulation history, latest and best scores.
- Confirmed visitor-only progress reset, blocked during active sessions.
- 21 unique synthetic exercises represented by 42 mode-specific records; not calibrated to official examination difficulty.

## Architecture
Each Shiny session owns a temporary DuckDB database; no shared visitor history, permanent backups or user accounts. Progress is discarded at session end. Demonstrations use three objective questions in five minutes, or one manually reviewed written prompt. See [architecture](architecture.qmd).

## Local development
```bash
pip install -r requirements.txt
python -m unittest discover -s tests -v
shiny run app.py
```

Optional documentation: `quarto render architecture.qmd`. Deployment: Posit Connect Cloud, main branch, app.py entrypoint. The private study system is separate and its materials and history are not distributed here.
