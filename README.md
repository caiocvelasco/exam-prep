# ExamPrep

**Practice. Simulate. Improve.**

[Live demonstration](https://caiocvelasco-exam-prep.share.connect.posit.cloud/)

A Python/Shiny/DuckDB portfolio application for reasoning practice and short timed assessments. Independent and not affiliated with an examination authority.

## Features
- Learning Centre with seven original, general-purpose, educational pages.
- Study mode with immediate feedback, unseen-first prioritisation and availability warnings.
- Browser-side countdown with server-enforced deadlines, answer revision, skipping and deferred feedback.
- Three question selection policies and availability counts.
- Separate study analytics, distinct-question coverage and simulation history, latest and best scores.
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

## Learning Centre
The public Learning Centre is shipped as prebuilt static HTML in `learning/_site/` with editable Quarto sources in `learning/`. Posit runs the site without Quarto as a runtime dependency. Rebuild with `quarto render learning` after editing sources and review the generated HTML before release. Unlike the private application, this site contains no competition-specific guidance, paid course content or third-party question banks.

The Learning Centre includes original worked examples, institutional learning references and publisher-hosted institutional video players. External video playback depends on the publisher and browser; no video files are copied. The checked-in lightweight static HTML is a deployment equivalent of the Quarto sources, not an identical Quarto build.
