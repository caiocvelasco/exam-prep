# Project state — 2026-12-17
## Implementation
Public ExamPrep is a Python/Shiny/DuckDB portfolio demo deployed on Posit Connect Cloud from main. This synchronization is isolated on a feature branch pending tests and approval.
## Architecture
- Original synthetic-only question bank (21 distinct exercises; 42 mode-specific records).
- Three objective questions/5 minutes per short simulation; written one prompt/5 minutes, manual assessment.
- Temporary visitor-isolated DuckDB, no account, permanent study history or backups.
- Seven-page static Learning Centre, sourced from editable Quarto pages and prebuilt HTML committed for Posit hosting.
## Completed on feature branch
- Learn tab and responsive education site, no private exam content.
- Study mode default exam-style, availability warning, unseen-first/previously-incorrect-first prioritisation.
- Study Dashboard adds unique-question coverage.
- Updated README, architecture docs and public regression tests.
## Publication restrictions
Do not include official/unofficial/private question batches, protected materials, personal history, private Gold database, backups, credentials or local paths. No claims of exam affiliation or calibrated difficulty. Preserve public synthetics, session isolation and existing deployment.
## Pending
Run Python regression tests and Quarto render; confirm local Study, Simulate, Learn navigation, dashboard and two-session isolation. After validation, merge PR and verify Posit automatic deployment. Production main unchanged until merge.
## Known limitations
Links to external educational resources are references only, not endorsements. Video embedding and provider-specific tutorials intentionally excluded. Prebuilt HTML and Quarto output may vary slightly in layout.

## Parity revision
Restored the private learning design, grouped sidebar, detailed institutional lesson cards and three publisher-hosted institutional video embeds. Replaced competition orientation, branded provider lessons and guides with generic equivalents; retained source attribution. Study is again the default navigation tab. The static HTML is a lightweight equivalent of the Quarto source, not a byte-identical Quarto render. Browser and external video playback remain unverified.
