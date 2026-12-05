from unittest.mock import MagicMock

from koko.providers.tts_router import TTSRouter


def _router(ext):
    mgr = MagicMock()
    mgr.get_extension.return_value = ext
    r = TTSRouter(mgr)
    r.edge = MagicMock()
    r.edge.synthesize.return_value = b"EDGE"
    r.edge.synthesize_stream.return_value = iter([b"EDGE"])
    return r


def _ext(enabled=True, provider=None):
    ext = MagicMock()
    ext.enabled = enabled
    ext.is_configured.return_value = True
    ext.build_provider.return_value = provider
    return ext


def test_uses_elevenlabs_when_enabled():
    el = MagicMock()
    el.synthesize.return_value = b"ELEVEN"
    r = _router(_ext(provider=el))
    assert r.synthesize("hola") == b"ELEVEN"
    assert r.last_engine == "elevenlabs"


def test_disabled_plugin_uses_edge():
    r = _router(_ext(enabled=False))
    assert r.synthesize("hola") == b"EDGE"


def test_falls_back_and_cools_down_on_error():
    el = MagicMock()
    el.synthesize.side_effect = RuntimeError("HTTP 401")
    ext = _ext(provider=el)
    r = _router(ext)
    assert r.synthesize("hola") == b"EDGE"
    assert r.synthesize("adiós") == b"EDGE"
    assert el.synthesize.call_count == 1  # does not retry during the cooldown


def test_stream_fallback():
    el = MagicMock()
    el.synthesize_stream.side_effect = RuntimeError("no network")
    r = _router(_ext(provider=el))
    assert list(r.synthesize_stream("hola. qué tal")) == [b"EDGE"]
