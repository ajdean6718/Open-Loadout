# OVERWATCH

Your "man in the chair" for GTA 6. OVERWATCH runs on an always-on Mac at home, watches your PS5 picture, and helps on a second screen and in your ear:

- **Talks to you** like a tactical handler: short callouts, only when they matter.
- **Tracks your run**: wanted heat, unbanked cash, what the cops have on you, what is in each trunk, and a 100% checklist.
- **Clips the moment**: the last 60 seconds are always in a rolling buffer. Say "clip that".
- **Runs the room**: Philips Hue lights follow the game (chase, night cruise, pause, mission passed).

Everything runs on your own Mac. The only cloud piece is the voice (Google Gemini Live), and the app still works without it.

## Start it

```bash
./start.sh
```

Then open `http://localhost:8000` on the Mac, or the address it prints on any phone, iPad or laptop on the same Wi-Fi.

The first run sets everything up by itself and takes a few minutes. After that it starts in seconds. The full first-evening checklist is in [HOME_SETUP.md](HOME_SETUP.md).

You do not need the PS5 on to try it. Out of the box the app plays built-in **mock frames**: a fake HUD that drives the whole system (zones, wanted stars, cash, a mission, a pause) so you can see every feature working.

## The four screens

| Screen | What it is for |
| --- | --- |
| **Deck** | The live view. Where you are, your wanted level, unbanked cash, what the handler is saying, your criminal profile and trunk stashes, and unchecked collectibles nearby. |
| **Tracker** | The 100% checklist and the knowledge base. Filter by region and type, search everything, and drag in map exports or wiki notes. |
| **Vault** | Your saved clips. Watch, rename, download or delete. |
| **Setup** | Four steps: pick the video source, line the boxes up with the HUD, pair the lights, connect the voice. |

The strip under the top bar always shows the four links: PS5 feed, Gemini Live comms, Hue bridge, GPS / OCR engine.

## How the handler decides when to speak

You are driving, so the app is careful with your attention.

- **Urgent** (you just picked up heat): said at once.
- **Useful** (unbanked cash, mission prep, "you're clean"): held until a quiet moment.
- **Optional** (a collectible nearby): only offered in a lull, once, and dropped if you drive on.
- Say or type **"not now"** and routine tips are held for 10 minutes. Urgent ones still come through.

The big line on the Deck shows what needs you right now. When nothing does, it says **CHANNEL CLEAR**.

## Things you can say or type

These work with or without the cloud voice.

| Say | What happens |
| --- | --- |
| "clip that" | Saves the last 60 seconds to the Vault |
| "sitrep" | Where you are, heat, cash, what is on file |
| "they got my plate and my jacket" | Marks vehicle and outfit as identified |
| "I swapped cars" / "I changed clothes" | Clears that flag |
| "I have 7400 on me" / "banked it" | Updates unbanked cash |
| "stash a rifle and armor in the Cavalcade" | Logs a trunk stash |
| "what's in the trunk" | Reads your stashes back |
| "what's nearby" | Closest unchecked item |
| "found it" | Checks off the item it just mentioned |
| "brief me on (mission name)" | Prep only: weapons, partner, vehicle, things you can miss. Never story. |
| "lights night cruise" / "lights auto" | Sets or releases a room scene |
| "not now" | Holds routine tips for 10 minutes |

Keys on the Deck: hold **Space** to talk, **/** to type a command, **C** to clip.

With a Gemini key the handler also answers open questions by voice and can look things up in your knowledge base.

## Video sources

Pick one on the Setup screen or in Settings. If the one you pick is not available, the app says why and keeps running on mock frames.

| Source | What you need |
| --- | --- |
| **HDMI capture card** | PS5 HDMI into a USB capture card on the Mac. Best picture, lowest delay. Turn off HDCP on the PS5 first. |
| **Remote Play window** | chiaki-ng running on the Mac. No extra hardware. Needs Screen Recording permission. |
| **Mock / replay** | Nothing. Built-in mock frames, or upload a recording to rehearse with. |

## Filling the knowledge base

The app ships with a small set of **starter samples** so every feature works on day one. They are labeled SAMPLE on screen and their positions are not real. Replace them with real data once guides and maps exist:

- Drag files onto the Tracker screen, or
- run `make ingest FILES="my-markers.json wiki-folder/"`

It accepts map marker exports (JSON, GeoJSON, CSV) and folders of Markdown notes. Column names are matched loosely (name or title, lat or y, and so on). A Markdown file in a `missions` folder, or with mission fields at the top, becomes a mission briefing:

```markdown
---
mission: Dock Job
weapons: SMG, pistol
companion: Lucia
missable: The crate in the office is gone after this mission.
---
Bring armor. Park facing the exit.
```

For exact "one block ahead on your right" callouts, add a full map image on the Setup screen (step 2). Without one, the app uses the zone name on screen, which is still enough for the tracker and tips.

## What is in the box

```
backend/
  main.py        web server: pages, API, live sockets
  runtime.py     the loop that ties everything together
  config.py      settings (.env plus what you change in the browser)
  ingest/        video sources: capture card, Remote Play window, mock/replay
  vision/        reads the HUD on the Mac: stars, pause, banners, zone, cash, minimap GPS
  agent/         the handler: Gemini Live link, tools, callout timing, offline commands
  kb/            the Leonida database (SQLite with full text search) and importer
  smarthome/     Philips Hue and Home Assistant, with anti-flicker rules
  clipper/       rolling 60 second buffer and instant clips (ffmpeg)
frontend/        the screens (React, TypeScript, Tailwind)
scripts/         ingest_kb.py and pair_hue.py for the terminal
config/          rois.default.json: where the HUD elements sit on screen
tests/           automated checks
data/            your database, clips, map and saved keys (never committed)
```

## Handy commands

| Command | What it does |
| --- | --- |
| `./start.sh` | Set up if needed and start |
| `./start.sh --https` | Same, over https, so microphones work on phones and tablets |
| `make test` | Run every automated check, then build the screen |
| `make dev` | Developer mode with live reload |
| `make ingest FILES="..."` | Import markers and notes |
| `make pair-hue` | Pair the Hue bridge from the terminal |

## Good to know

- **Sample data.** Until you import real markers, collectible positions are placeholders.
- **HUD boxes.** The default boxes are a best guess at the GTA 6 HUD. Line them up once on the Setup screen with the real game on screen. It takes about a minute.
- **Microphone on other devices.** Browsers only allow the mic over https. Use `./start.sh --https`, or turn on the Mac's own mic and speakers in Setup.
- **Home network only.** There is no login. Anyone on your Wi-Fi can open the screen. Do not forward the port to the internet.
- **Keys stay home.** Your Gemini key and Hue key are saved in `data/` on the Mac. They are never shown again in the browser and never committed.
- **If a part is missing, the rest keeps going.** No key, no lights, no map, no ffmpeg: each one switches itself off with a clear status and nothing else breaks.

## License

MIT. See [LICENSE](LICENSE).
