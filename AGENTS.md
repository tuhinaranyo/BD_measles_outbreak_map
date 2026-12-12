# bd_measles_outbreak_map

## Project

This Streamlit project tracks reported measles cases in Bangladesh.
`app.py` is the entry point. `pages/` provides the dashboard and admin screens.
Shared database, extraction and display logic lives in `measles_dashboard/`.

## Install, run and test

Create a Python virtual environment and run `python -m pip install -r requirements.txt`.
Start the app with `python -m streamlit run app.py`.
Use `python update_data.py --local-only` for a local-only update on disposable data.
Check the dashboard and admin pages, including seeded startup and any changed filters.

## Configuration and data

Runtime data includes `data/measles.db` and `data/last_update.json`.
`data/seed_data.json` initializes an empty hosted database. Regenerate it with `python export_seed.py` when needed.
Streamlit settings live in `.streamlit/config.toml`. Use the secrets example and keep actual admin credentials private.

## Deployment

See `docs/DEPLOYMENT.md` for Streamlit Community Cloud and container hosting.
For a Compose host, build and start with `docker compose up -d --build`.
Check that the dashboard loads, the admin page is protected and the host preserves required data.

## Hard rules

Never print, type or commit secrets, including .env contents, credentials, keys and tokens.
Back up files and data before risky edits. A clean Git tree is enough for tracked files it can restore.
Commit and push only when working in a Git repo with a remote and the owner asked or the project notes direct it.
Check the repository root and remote before staging anything. Keep private data out of diffs and logs.
