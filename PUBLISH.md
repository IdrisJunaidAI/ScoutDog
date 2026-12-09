# Maintaining this repository

This is the existing group repository at https://github.com/IdrisJunaidAI/ScoutDog. Keep changes reviewable, preserve team contributions, and review the current remote branch before pushing. Do not create a replacement repository when updating the project.

The actual application lives in `src/scoutdog_dashboard`. Reports and presentation files live in `docs`. Keep the application folder structure intact and use its `RUNNING.txt` instructions. Run `python3 scripts/check_repository.py` for documentation links and ledger integrity, then run the application tests from the application directory.

Exclude passwords, keys, `.env` files, machine-specific SSH details, private session logs, build caches, and unreviewed personal media. Third-party components retain their own licenses; this project does not assign a new license on their behalf. Review the contents of any video or photograph before publishing it.

A commit records project artifacts. The [deliverable status](docs/RELEASE_CHECKLIST.md) separately tracks the demonstration and live examination requirements.
