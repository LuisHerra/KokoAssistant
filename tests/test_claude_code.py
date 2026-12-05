import json
import sys
import time
from pathlib import Path

from koko.integrations import claude_code as cc
from koko.security import confirmation


def test_parse_request():
    r = cc.parse_request("Con Claude Code, en el repo KokoMusic arregla el login")
    assert r == {"task": "arregla el login", "project": "KokoMusic"}
    r = cc.parse_request("dile a claude code que revise los tests del proyecto Airme")
    assert r["project"] == "Airme" and "revise los tests" in r["task"]
    assert cc.parse_request("qué tiempo hace") is None


def test_resolve_project(tmp_path):
    (tmp_path / "KokoMusic").mkdir()
    (tmp_path / "KMovies").mkdir()
    assert cc.resolve_project("kokomusic", str(tmp_path)).name == "KokoMusic"
    assert cc.resolve_project("Koko-Music", str(tmp_path)).name == "KokoMusic"
    assert cc.resolve_project("kmovie", str(tmp_path)).name == "KMovies"
    assert cc.resolve_project("noexiste", str(tmp_path)) is None


def test_step_labels():
    assert cc.step_label("Edit", {"file_path": "C:/x/src/app.ts"}) == "Editando app.ts"
    assert cc.step_label("Bash", {"command": "npm test"}).startswith("Ejecutando")
    assert cc.step_label("TodoWrite", {}) is None


def test_claude_code_requires_confirmation():
    info = confirmation.classify("claude_code", {"task": "arregla el login", "project": "KokoMusic"})
    assert info and "KokoMusic" in info["title"]


def _fake_claude(tmp_path: Path) -> str:
    """Fake 'claude': emits stream-json like Claude Code."""
    script = tmp_path / "fake_claude.py"
    events = [
        {"type": "system", "subtype": "init"},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "src/login.ts"}}]}},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": "src/login.ts"}}]}},
        {"type": "result", "subtype": "success", "is_error": False, "result": "Arreglado el login.", "total_cost_usd": 0.02},
    ]
    script.write_text("import json\n" + "".join(f"print(json.dumps({e!r}), flush=True)\n" for e in events), encoding="utf-8")
    if sys.platform == "win32":
        bat = tmp_path / "claude.cmd"
        bat.write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
        return str(bat)
    sh = tmp_path / "claude"
    sh.write_text(f'#!/bin/sh\n"{sys.executable}" "{script}" "$@"\n')
    sh.chmod(0o755)
    return str(sh)


def test_runner_end_to_end(tmp_path):
    claude = _fake_claude(tmp_path)
    runner = cc.ClaudeCodeRunner()
    done = {}
    runner.start("arregla el login", tmp_path, claude_path=claude, on_done=lambda t: done.update(t))
    for _ in range(100):
        if done:
            break
        time.sleep(0.1)
    assert done.get("status") == "done", done
    assert done["result"] == "Arreglado el login."
    assert done["steps"] == ["Leyendo login.ts", "Editando login.ts"]
    assert not runner.busy
