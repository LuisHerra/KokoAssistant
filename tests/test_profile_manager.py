import pytest
import tempfile
from pathlib import Path
from koko.core.profile_manager import ProfileManager, UserProfile


def test_profile_manager_defaults():
    with tempfile.TemporaryDirectory() as tmpdir:
        f = Path(tmpdir) / "profiles.json"
        pm = ProfileManager(filepath=f)
        profs = pm.list_profiles()
        assert len(profs) >= 2
        active = pm.get_active_profile()
        assert active is not None
        assert active.id in ("koko", "jarvis")


def test_profile_manager_switch_profile():
    with tempfile.TemporaryDirectory() as tmpdir:
        f = Path(tmpdir) / "profiles.json"
        pm = ProfileManager(filepath=f)
        pm.set_active_profile("jarvis")
        active = pm.get_active_profile()
        assert active.id == "jarvis"
        assert active.is_active is True

        pm.set_active_profile("koko")
        active2 = pm.get_active_profile()
        assert active2.id == "koko"
        assert active2.is_active is True


def test_profile_manager_save_and_delete():
    with tempfile.TemporaryDirectory() as tmpdir:
        f = Path(tmpdir) / "profiles.json"
        pm = ProfileManager(filepath=f)
        new_prof = pm.save_profile({
            "name": "Estudio",
            "icon": "📚",
            "description": "Modo de concentración académica",
            "system_prompt": "Eres un tutor académico conciso.",
            "voice_id": "es-ES-ElviraNeural",
            "core_memory": "Estudiante de ingeniería informática.",
        })
        assert new_prof.id == "estudio"
        assert len(pm.list_profiles()) == 3

        # Update it
        updated = pm.save_profile({
            "id": "estudio",
            "description": "Modo de concentración avanzada",
        })
        assert updated.description == "Modo de concentración avanzada"

        # Delete it
        ok = pm.delete_profile("estudio")
        assert ok is True
        assert len(pm.list_profiles()) == 2
