import pytest
from unittest.mock import MagicMock, patch
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.service.ipc_server import KokoIPCServer
from koko.providers.groq_provider import GroqSTTProvider
from koko.providers.local_provider import LocalSTTProvider


def test_orchestrator_set_language_and_stt_model():
    orch = KokoOrchestrator(play_audio=False)
    orch.set_language("en")
    assert orch.config.assistant.language == "en"
    assert orch.session_lang == "en"

    orch.set_language("auto")
    assert orch.config.assistant.language == "auto"
    assert orch.session_lang == "auto"

    orch.set_stt_model("small")
    assert orch.config.providers.stt_model == "small"


def test_groq_stt_provider_language_handling():
    mock_client = MagicMock()
    mock_client.audio.transcriptions.create.return_value = "Hello world"

    provider = GroqSTTProvider(api_key="gsk_dummy_test_key")
    provider._client = mock_client

    # 1. Specific language: "es" -> language="es" passed in kwargs
    res_es = provider.transcribe(b"fake_wav_data", language="es")
    assert res_es == "Hello world"
    call_kwargs = mock_client.audio.transcriptions.create.call_args[1]
    assert call_kwargs["language"] == "es"

    # 2. Specific language: "en" -> language="en" passed in kwargs
    res_en = provider.transcribe(b"fake_wav_data", language="en")
    assert res_en == "Hello world"
    call_kwargs = mock_client.audio.transcriptions.create.call_args[1]
    assert call_kwargs["language"] == "en"

    # 3. Auto-detect: "auto" -> "language" omitted from kwargs so Whisper detects automatically
    res_auto = provider.transcribe(b"fake_wav_data", language="auto")
    assert res_auto == "Hello world"
    call_kwargs = mock_client.audio.transcriptions.create.call_args[1]
    assert "language" not in call_kwargs

    # 4. None language -> "language" omitted from kwargs
    res_none = provider.transcribe(b"fake_wav_data", language=None)
    assert res_none == "Hello world"
    call_kwargs = mock_client.audio.transcriptions.create.call_args[1]
    assert "language" not in call_kwargs


def test_ipc_server_update_assistant_config(tmp_path, monkeypatch):
    # update_assistant_config persists to ./config.yaml: we run in a temporary
    # folder so we never overwrite the developer's real config.yaml.
    monkeypatch.chdir(tmp_path)
    orch = KokoOrchestrator(play_audio=False)
    server = KokoIPCServer(orchestrator=orch)

    # Test update language and stt_model via IPC action
    res = server._process_action("update_assistant_config", {
        "language": "fr",
        "stt_model": "large-v3-turbo",
        "verbosity": "detailed",
        "fs_scope": "restricted"
    })

    assert res["status"] == "ok"
    assert res["updated"]["language"] == "fr"
    assert res["updated"]["stt_model"] == "large-v3-turbo"
    assert res["updated"]["verbosity"] == "detailed"
    assert res["updated"]["fs_scope"] == "restricted"

    assert orch.config.assistant.language == "fr"
    assert orch.session_lang == "fr"
    assert orch.config.providers.stt_model == "large-v3-turbo"
    assert orch.config.assistant.verbosity == "detailed"
    assert orch.config.filesystem.scope == "restricted"

    # Test get_status returns updated fields
    status = server._process_action("get_status", {})
    assert status["language"] == "fr"
    assert status["stt_model"] == "large-v3-turbo"
    assert status["verbosity"] == "detailed"
    assert status["fs_scope"] == "restricted"


def test_ipc_server_transcribe_audio_with_language():
    orch = KokoOrchestrator(play_audio=False)
    mock_stt = MagicMock()
    mock_stt.transcribe.return_value = "Bonjour tout le monde"
    orch.active_stt_provider = mock_stt

    server = KokoIPCServer(orchestrator=orch)
    import base64
    fake_audio_b64 = base64.b64encode(b"0" * 200).decode("utf-8")

    res = server._process_action("stt", {
        "audio_base64": fake_audio_b64,
        "language": "fr"
    })

    assert res["status"] == "ok"
    assert res["text"] == "Bonjour tout le monde"
    assert res["language"] == "fr"
    mock_stt.transcribe.assert_called_once()
    assert mock_stt.transcribe.call_args[1].get("language") == "fr"
