# OVERWATCH

## Purpose

OVERWATCH is a locally hosted "man in the chair" co-pilot for GTA 6. It runs on an always-on Apple Silicon Mac, watches the PS5 picture, talks to the player through Gemini Live, tracks their run in a local database, saves clips, and drives the room lights. One web server on port 8000 serves the screen to any device on the home network.

Read `README.md` for what it does and `HOME_SETUP.md` for the first-evening checklist.

## Audience

Anthony is the owner and is not a programmer. Explain things in plain language. If a step needs a terminal, give the exact command.

## Core rules

- Never commit secrets or personal information. Keys live in `.env` or `data/settings.json`, and both are ignored by git. The API must never send a saved key back to the browser.
- Never commit or push directly to main. Always work on a branch and open a pull request.
- Plain language, no jargon, no em dashes or en dashes anywhere in our own files. Hyphens only.
- Keep it simple. Build the smallest thing that works. Do not add features, folders, or files that were not asked for.
- Every optional part must fail soft. No Gemini key, no Hue bridge, no map image, no ffmpeg, no capture card: the app shows a clear status and everything else keeps working.
- Game data that has not been checked against the real game is labeled as a sample (`source = "starter"`, `verified = 0`). Never present it as fact.
- The handler never spoils the story. Mission help is prep only.
- Use the official `google-genai` package (`from google import genai`). Never the old `google-generativeai` package.

## Folder map

- `backend/main.py` - web server: pages, API, live sockets.
- `backend/runtime.py` - the loop that ties video, vision, callouts, lights and clips together.
- `backend/config.py` - settings from `.env`, plus changes saved from the browser.
- `backend/ingest/` - video sources: capture card, Remote Play window, mock and replay.
- `backend/vision/` - local HUD reading: wanted stars, pause, banners, zone, cash, minimap GPS.
- `backend/agent/` - Gemini Live link, tools, callout timing (`director.py`), offline commands.
- `backend/kb/` - SQLite and FTS5 knowledge base, starter data, bulk importer.
- `backend/smarthome/` - Philips Hue and Home Assistant, with the anti-flicker scene engine.
- `backend/clipper/` - rolling ffmpeg buffer and instant clips.
- `frontend/` - the screens: React, Vite, TypeScript, Tailwind.
- `scripts/` - `ingest_kb.py` and `pair_hue.py`.
- `config/rois.default.json` - default HUD boxes. A calibrated copy is saved to `config/rois.json` (ignored by git).
- `tests/` - pytest suite. Runs fully in mock mode, with no hardware and no network.
- `data/` - database, clips, map and saved keys. Ignored by git.

## Working on it

- `./start.sh` sets up and starts the app. `make dev` runs it with live reload.
- Run `make test` before every pull request. It runs pytest and then builds the screen, and both must pass.
- Mock mode (`VIDEO_SOURCE=replay` with no file) draws a fake HUD from `backend/ingest/synthetic.py`. Use it to check changes end to end. `POST /api/dev/scene` holds a scene by hand.
- Design: the screen is a dense, dark dispatch console. Hairlines, not cards. Amber means caution or unbanked cash, crimson means active heat, emerald means clear or synced. Never use color as the only signal. Tokens are at the top of `frontend/src/styles.css`.
- Look at the rendered screen at phone, tablet and desktop widths before calling a visual change done.

## Pull request reviews

- CodeRabbit reviews every pull request automatically. Its settings are in `.coderabbit.yaml`.
- When Anthony asks about a review, a pull request's status, or what to fix, use the `coderabbit-review` skill in `.claude/skills/`.
- Never merge a pull request and never apply a review fix unless Anthony has approved that exact step in the chat.
