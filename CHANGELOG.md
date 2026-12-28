# Changelog

## Unreleased

### If you already use the app

- **Copy your data folder before updating**, with the app stopped. The database is converted in place the first time
  the new version starts, and an older version may not be able to read it afterwards.
- **Run setup again after updating**: `./setup.sh` or `.\setup.ps1`. It now needs Node.js 20 or newer. The option to
  install into the system's own Python is gone; use `uv`, `venv` or `conda`.
- **Your data stays where it is** if it is in `data/` of the repository folder. New installations use a per-user
  folder. If you used to start the app from another folder, it no longer opens the `data` folder there. The start-up
  output says so, and `AWSEARCH_DATA_DIR` opens it.
- **A `.env` in a folder that is not the app's is no longer read.** Put it in the repository folder or in the per-user
  folder. The README lists the places.
- **Docker is reachable from your own computer only.** Before, the port was open to the whole network. To open it on
  purpose, change the port in the compose file and set `AWSEARCH_ALLOWED_HOSTS`.
- **Docker images no longer update themselves.** The Watchtower helper is gone. Get the current
  `docker-compose.user.yml` and run `docker compose -f docker-compose.user.yml up -d --remove-orphans` once.
- **The `latest` image is now the newest released version.** The current state of `main` is called `edge`.
- **Opening the app under another name or address** needs `AWSEARCH_ALLOWED_HOSTS`. Otherwise it answers with an error.
- **Roles may use a different model than before.** Saving the settings used to fix all roles to one model without
  saying so. This is undone once; choices that differ between roles are kept. The default cloud models are newer ones.

### New

- Use Claude Code, Codex or OpenCode with your own account instead of an API key, with presets that give each role a
  suitable model. `advanced-web-search doctor` shows what can be used.
- Runs continue in the background when you close the tab. They pause when a usage limit is reached or the app stops,
  and can be resumed, with another provider if you like.
- A second opinion: another model checks the claims of a report.
- Warnings about retracted, corrected and disputed papers.
- Search scope: web or academic only, certain sites, a period.
- An estimate of the model calls before a run.
- Use the app from Claude Code, Codex and OpenCode through MCP.
- A new interface with a light theme that also works on small screens.
- A button that looks for a new version. The app does not look by itself.

### Better

- Reports are written from excerpts of the sources. Before, the model saw only titles and addresses.
- Claims are checked in batches, so a run needs far fewer model calls.
- A site that blocks the link check no longer counts as a dead link and no longer causes a rewrite.
- When a model fails, you see why. Before, a run could look finished although every call had failed.
- Claims are compared with the whole stored text of a source, not only with its beginning.
- Exported web pages are no longer presented as journal articles (`@misc` in BibTeX, and likewise in RIS and CSL-JSON).
  Sources that were kept but not cited are marked in the Markdown and HTML lists.
- The language of a question is recognised more reliably, Turkish in particular.
- Without the local models, sources are ranked by shared words, and a warning says so.
- On a Mac, setup avoids a Python that cannot run the search by meaning (the one of python.org, for example). If there
  is no other, setup and `advanced-web-search doctor` say that sources are searched by words only.
- If you choose another ranking model, the app never falls back to the default one, whose licence is non-commercial.

### Security

- Fixed: the web server could hand out any file on the computer.
- Fixed: a website you visited could use the running app.
- Fixed: links in search results could make the app call addresses in your own network.
- Images from other servers in reports are shown as links.
- A data folder that the app creates can be read by its owner only.
