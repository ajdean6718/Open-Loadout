# Home setup: 5 minutes

Do this once on the Mac that stays on. You need the Mac, your PS5, and your phone or iPad on the same Wi-Fi.

## 1. Install the three helpers (2 minutes)

Open Terminal on the Mac and paste:

```bash
brew install python@3.12 node ffmpeg
```

No Homebrew yet? Get it from https://brew.sh first, then run the line above.

## 2. Start OVERWATCH (2 minutes the first time)

In Terminal, go to this folder and run:

```bash
./start.sh
```

It sets itself up, then prints two addresses. Open the first one on the Mac. Open the second one on your phone or iPad.

You should see the Deck with a fake HUD playing. That is mock mode. Everything works here already, so you can click around before the PS5 is even on.

## 3. Walk through the Setup screen (1 minute each)

Open **Setup** in the top bar. There are four steps.

- [ ] **Video source.** Choose how the Mac sees the game, press **Test**, then **Use this**.
  - Capture card: on the PS5 go to Settings, System, HDMI, and turn off **Enable HDCP**. The Mac asks for Camera permission the first time. Say yes.
  - Remote Play: open chiaki-ng and connect to the PS5. The Mac asks for Screen Recording permission. Say yes, then run `./start.sh` again.
- [ ] **Calibrate HUD.** With the game on screen, drag each colored box so it sits tight around its HUD element: minimap, wanted stars, street and zone name, notification banner, cash. Press **Save calibration**. The readings on the right should match the game.
- [ ] **Room lights.** Press **Find my bridge**, press the round button on the Hue bridge, press **Pair now**, choose the room with the TV. Try the test scenes. Skip this step if you have no Hue lights.
- [ ] **Voice.** Paste a Gemini API key from https://aistudio.google.com/apikey and press **Save and verify**. Then press **Play test tone** and **Start mic check**.

## 4. Play

- Leave the Deck open on the second screen.
- Hold **Space** (or the **Hold to talk** button) and say "sitrep".
- Say "clip that" after something worth keeping. It lands in the **Vault**.

## If something is off

| What you see | What to do |
| --- | --- |
| **PS5 feed: Mock frames** | The real source is not connected yet. Finish step 1 of Setup. |
| **PS5 feed: Replay fallback** | The source you chose is not reachable, so the app fell back to mock frames. Hover the status for the reason. |
| **PS5 feed: No picture** | Check the HDMI cable, that HDCP is off, or that the Remote Play window is open. |
| **Gemini Live comms: Local only** | No key yet, or no internet. Typed commands and callouts on screen still work. |
| **Hue bridge: Log only** | No bridge paired. Scenes are only written to the log. |
| **GPS / OCR engine: Zone names only** | Normal without a map image. Add one in Setup step 2 for exact directions. |
| The mic button does nothing on a phone or iPad | Stop the app and start it with `./start.sh --https`. Accept the one-time privacy warning in the browser. |
| Wrong zone or cash readings | Redo **Calibrate HUD**. The boxes must sit tight around the text. |
| Clips are off | ffmpeg is missing. Run `brew install ffmpeg`, then `./start.sh` again. |

## Keeping it running

- To stop: press Control-C in Terminal.
- To start again: `./start.sh`.
- To keep the Mac awake: System Settings, Battery or Energy, turn on "Prevent automatic sleeping when the display is off".
- Your database, clips and keys live in the `data` folder. Back that folder up if you care about your checklist.
