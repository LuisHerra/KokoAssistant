# Koko: roadmap and how to continue

> Last update: 2026-12-05 · Working branch: `koko-2-island` (PR pending to `main`)
> Before you start: read `CLAUDE.md` at the root (architecture, rules and pitfalls).

## ✅ Done

| Area | What | Where |
|---|---|---|
| Island | Single window shaped like a Dynamic Island hanging from the top edge, spring animations, hidden by default, "always visible" option (mini) | `ui/src/island/IslandApp.tsx`, `shape.ts` |
| Island | Panel with History · Sessions · Settings (General, Voice, AI, Profiles, Macros) · Plugins. The old window was removed | `panel.tsx` |
| Island | Aurora background (auto/preset/custom color) and Gradient ASCII with the album color | `auroraPalette.ts`, `albumColor.ts` |
| Island | Animated eyes (blink, wink, follow the cursor, color by state) | `Eyes.tsx` |
| Island | Answers in Markdown with copy / listen / follow-up | `Markdown.tsx`, `views.tsx` |
| Voice | Text or voice (`Ctrl+Shift+K` / `Ctrl+Shift+M`), near-streaming transcription, auto-stop on silence | `views.tsx → ComposeView` |
| Voice | TTS router: ElevenLabs (plugin) → Edge TTS → pyttsx3 | `providers/tts_router.py` |
| Music | Real Windows music (GSMTC): title, cover, controls, seek, system volume. Player on hover or pinned | `src-tauri/src/media.rs` |
| Security | Daemon token + Origin/Host, confirmation of dangerous actions in the island, `restricted` scope by default | `service/ipc_auth.py`, `security/confirmation.py` |
| Claude Code | Plugin: Koko hands off tasks to the `claude` CLI in the named repo, live steps + mascot, Stop button | `integrations/claude_code.py` |
| Window | Z-order (on top when opened, behind when focus moves to another app) and click-through fix | `island.rs`, `main.rs` |
| Models | Cloud model IDs configurable in `config.yaml → models:` | `config.py`, `providers/models.py` |
| Maps | Map in the island: places, "near me" and routes (OSM/Nominatim + OSRM, no API key), dark Leaflet map, distance/time, open in Google Maps. "Mapas" plugin with a base location | `integrations/maps.py`, `ui/src/island/MapView.tsx` |

## 🔜 Next steps (in order)

### 1. ~~Map in the island~~ ✅ done (pending: real foot/bike profiles with a routing server of our own, since the OSRM demo is car-only)
**Goal:** "¿cómo llego a Atocha?", "¿dónde hay una farmacia cerca?", "enséñame Madrid" → the island grows with an interactive map.
- **No API key:** MapLibre GL + OpenStreetMap tiles (dark style), routes with OSRM (`router.project-osrm.org`), search with Nominatim (put a reasonable `User-Agent` and respect its limits: 1 req/s).
- **Backend:** `tools/maps_tool.py` (intent `maps`):
  - `search`: places.
  - `route`: origin = approximate location from the IP or from settings → destination.
  - It returns `data.map = {center, zoom, markers[], route?: {geojson, distance_m, duration_s, mode}}`.
- **UI:**
  - New state `{ kind: 'map', map: MapData, query }`, size ~560×380.
  - `MapView` component with the map, a bottom bar (distance · time · mode on foot/car/bike) and an "Open in Google Maps" button.
- **Privacy:** queries go out to OSM/OSRM. Say so in the plugin description and add an option to turn it off.
- **Tests:** parsing "cómo llego a X desde Y", building the Google Maps URL, OSRM/Nominatim responses mocked.

### 2. Live cards (Live Activities)
They stay in the island while they're active, like the music does:
- Timers/alarms with a countdown (`Counter` from React Bits). The tool already exists: `timer_alarm`.
- Weather with an icon and hourly forecast (`get_weather`).
- Progress of downloads and AirMe transfers.
- Mechanism: the daemon exposes `live_activities[]` in `get_status`. The island shows the most important one and the rest as a small "satellite" bubble.

### 3. Claude Code → Koko notifications (hooks)
- A Claude Code hook (`Stop`, `Notification`) that calls the daemon (with the token) → the island shows "Claude Code ha terminado en X" or "Necesita tu aprobación".
- Endpoint `/api/notify` (token required), plus a script in `scripts/claude_hook.py`, plus instructions to register it in `~/.claude/settings.json`.

### 4. Calendar and email
- Google Calendar + Gmail plugin (OAuth). "Meeting in 5 minutes" card, summary of important emails.
- Morning briefing (a routine): weather + agenda + outfit (KOutfit) + music.

### 5. Koko ecosystem (phase 4 in `PLAN_KOKO_2.md`)
- Koko Account (Supabase OAuth PKCE + `koko://auth` deep link, token in the Credential Manager).
- Real connectors:
  - KokoMusic: `/api/playback/command` (it requires adding JWT auth in its repo first).
  - AirMe: `POST /api/airme/items` (drop a file onto the island → to the phone).
  - KOutfit (Supabase RPCs).
  - KMovie (search only).
- Replace `extensions/koko_environment.py` (today it says "no conectado").

### 6. Windows notifications in the island
- Read notifications (`UserNotificationListener`, needs a capability) and show them as cards. Respect "Do not disturb".

### 7. Local/offline base (phase 2 of the plan)
- Local LLM with `llama.cpp` (`llama-server` sidecar, GGUF Small/Standard profiles) + function calling with a GBNF grammar.
- Piper TTS (good Spanish voices offline) as the last link in the TTS router.
- Real streaming STT (faster-whisper with VAD and incremental windows) to replace the current re-transcription every 0.9 s.

### 8. Packaging and quality
- Python embedded as a Tauri sidecar (today it needs the repo's `.venv`).
- Secrets to the Windows Credential Manager (`keyring`) instead of `extensions.json`.
- CI on GitHub Actions (pytest + tsc + cargo check), signed installer, Tauri Updater.
- Daemon: move from hand-written HTTP to FastAPI + WebSocket (it would remove the 400 ms polling).

## How to pick up the work in another session/account

1. `git fetch && git switch koko-2-island` (or `main` if the PR is already merged).
2. Check that everything compiles: `npx tsc --noEmit` in `ui/`, `cargo check` in `src-tauri/`, Python tests.
3. Take the first unfinished step of "Next steps", create a branch from `koko-2-island`, and when it's done update this file (move it to "✅ Done").
4. Try it in the app (`npm run tauri:dev` from the root) and, for pure UI, in the browser with the demo bar (add a button in `demoSteps` for each new state).
