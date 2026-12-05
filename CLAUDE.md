# KokoAssistant: guide for Claude Code

Koko is a desktop voice assistant for Windows that lives in a **Dynamic Island** at the top of the screen.
The UI is in Spanish (and so are the user's messages). Code comments are in English; UI text stays in Spanish.
For the roadmap and how to continue, read [`docs/ROADMAP.md`](docs/ROADMAP.md). For product vision, read [`docs/PLAN_KOKO_2.md`](docs/PLAN_KOKO_2.md).

## Architecture (3 processes)

```
Tauri 2 (Rust, src-tauri/)  ──spawns──▶  Python daemon (src/koko, 127.0.0.1:8765)
   │ "island" window (only one)                │ orchestrator → NLU → tools → TTS/STT
   └── WebView: React + Vite (ui/) ──HTTP+token──┘
```

- **Rust** (`src-tauri/src/`):
  - `main.rs`: launches the daemon, global shortcuts, commands.
  - `island.rs`: position, focus, and the **hit-test thread** (click-through outside the island).
  - `media.rs`: Windows music (GSMTC) and system volume (Core Audio).
- **UI** (`ui/src/island/`): the whole app is the island.
  - `IslandApp.tsx`: state machine and shape (spring + `clip-path`).
  - `views.tsx`: one view per state.
  - `panel.tsx`: settings, history, sessions and plugins.
  - `runtime.ts`: prefs in localStorage, TTS, daemon polling, music.
  - `Eyes.tsx`, `ClaudeMascot.tsx`, `Markdown.tsx`.
  - Vendored React Bits components live in `ui/src/components/reactbits/` (MIT + Commons Clause; see its README).
- **Python** (`src/koko/`):
  - `service/ipc_server.py`: the daemon (hand-written HTTP).
  - `service/ipc_auth.py`: token + Origin/Host checks.
  - `pipeline/orchestrator.py`: main flow.
  - `tools/`: each tool is a `BaseTool`, registered in `tools/registry.py` or the orchestrator.
  - `extensions/`: plugins with `config_fields` that the UI renders on its own.
  - `security/confirmation.py`: dangerous actions.
  - `integrations/claude_code.py`
  - `providers/`: TTS router (ElevenLabs → Edge → pyttsx3), cloud models in `providers/models.py` + `config.yaml → models:`.

### Island states (`islandState.ts → IslandState`)
`idle` (hidden or mini) · `compose` (type/talk) · `listening` · `thinking` (also Claude Code with `background`) · `answer` (Markdown) · `music` · `done` · `danger` (confirmation) · `quick` · `panel` · `sleep`.
Each one has its size in `sizeFor()`. The background is Aurora (or Gradient ASCII with the album color while music is playing).

## How to run

```powershell
npm run tauri:dev          # from the root (NOT "npm --prefix ui run tauri dev": it doesn't find src-tauri)
```
- UI in the browser (no Tauri, with a demo bar): `npm --prefix ui run dev` → http://localhost:5173.
- Python tests: `$env:PYTHONPATH='src'; .\.venv\Scripts\python.exe -m pytest tests -q`.
- Checks: `npx tsc --noEmit` (in `ui/`) and `cargo check` (in `src-tauri/`).

Shortcuts:
- `Ctrl+Shift+K`: type (toggle).
- `Ctrl+Shift+M`: talk (opens already listening).
- `Ctrl+Shift+X`: shut Koko up.
- `Ctrl+Alt+I`: demo states.

## Rules you must not break

1. **Daemon security**: every action except `ping` requires the token (`~/.koko/ipc_token`, read by the UI via the Tauri `ipc_token` command). Never bring back `Access-Control-Allow-Origin: *`.
2. **Dangerous actions** (commands, deleting/moving, shutdown, git push, WhatsApp/email, Claude Code) go through `security/confirmation.classify()`. They are confirmed in the island (`confirm_action`) and **never** "always allowed". When you add a tool with side effects, add it to `classify()`.
3. **Never invent data**: an integration that doesn't exist answers "no está conectado" (not connected), not a mock.
4. **Click-through**: only the hit-test thread in `island.rs` calls `set_ignore_cursor_events`. If another place changes it, the transparent area blocks clicks (a bug we already had).
5. Secrets (API keys) never go in the repo. `.env` and `config.yaml` are ignored. Ideally they'd go to the Credential Manager (not done yet: extensions still save them in `~/.koko/extensions.json`).

## Known pitfalls

- **CRLF**: many files use CRLF. A PowerShell `.Replace("…\`n…")` doesn't match on them. Use the Edit tool, or Python scripts that normalise `\r\n`.
- **The Bash tool fails** on commands containing `(`/heredocs (a hook in the environment). Use PowerShell, or write a `.py` script to the scratchpad and run it with `.venv\Scripts\python.exe -I`.
- **Tests that touch real files**: anything that persists `config.yaml` must use `monkeypatch.chdir(tmp_path)`. A test once changed the user's language to `fr`.
- **edge-tts ≥ 7.4.2**: older versions get a 403 from Microsoft and Koko falls back to the robotic pyttsx3 voice without saying anything.
- **Retired Gemini models**: if the NLU fails with a 404, update `config.py → ModelsConfig`.
- **ElevenLabs free plan**: library voices (Rachel, Aria) return 402. Use `PREMADE_VOICES`. Test with a real synthesis, not `/voices` (restricted keys don't have `voices_read`).
- **Browser preview**: if the pane is in the background, `document.hidden` is true and WebGL animations (Aurora) and springs freeze. Don't conclude it's broken because of that.
- Known failing tests that **don't depend on the code**:
  - `test_base_mode_cooperative_questions` needs Anthropic credit.
  - `test_case5_open_kokomusic_in_kokoworks_repo` and `test_open_special_folder_documentos` depend on the user's folders.

## Conventions

- One new feature = a pure piece (Python module or TS component) + its tests + wiring.
- New tools: `BaseTool` in `tools/` + `IntentType` in `nlu/schemas.py` + register + `classify()` if it has risk.
- New integrations with credentials: an `extensions/<name>_extension.py` with `config_fields` (UI generated automatically) + `test_connection()` that makes a real, minimal call.
- New island states: type in `IslandState`, size in `sizeFor`, view in `views.tsx`, case in the `switch` of `IslandApp.tsx`, and a button in `demoSteps` so it can be tested in the browser.
- Git: work on a branch (`koko-2-island` is the current one) and PR to `main`. The GitHub account is `LuisHerra` (`gh auth switch --user LuisHerra`).
