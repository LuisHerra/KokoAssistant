from koko.extensions.manager import ExtensionManager
from koko.extensions.google_maps_extension import GoogleMapsExtension
from koko.extensions.spotify_extension import SpotifyExtension
from koko.extensions.finance_extension import FinanceCryptoExtension
from koko.extensions.translate_extension import GoogleTranslateExtension
from koko.pipeline.orchestrator import KokoOrchestrator
from koko.core.profile_manager import ProfileManager


def test_extension_manager_includes_new_extensions():
    em = ExtensionManager()
    all_exts = em.list_extensions()
    ids = [e["metadata"]["id"] for e in all_exts]
    assert "google_maps" in ids
    assert "spotify" in ids
    assert "finance_crypto" in ids
    assert "google_translate" in ids


def test_google_maps_extension():
    ext = GoogleMapsExtension()
    assert ext.is_configured() is True
    res = ext.execute_action("mapa", {"query": "cómo llegar a Puerta del Sol"})
    assert res["success"] is True
    assert "google.com/maps" in res["url"]


def test_spotify_extension():
    ext = SpotifyExtension()
    assert ext.is_configured() is True
    res = ext.execute_action("spotify", {"query": "reproduce Coldplay"})
    assert res["success"] is True
    assert "spotify" in res["url"]


def test_finance_extension():
    ext = FinanceCryptoExtension()
    assert ext.is_configured() is True
    res = ext.execute_action("bitcoin", {"query": "cuánto vale el bitcoin"})
    assert res["success"] is True

    # Test Nvidia stock quote
    res_nvda = ext.execute_action("nvidia", {"query": "cuánto vale una acción de nvidia"})
    assert res_nvda["success"] is True
    assert res_nvda.get("ticker") == "NVDA"

    # Test in-depth analysis bypass
    res_analysis = ext.execute_action("analisis", {"query": "análisis de acción de nvidia"})
    assert res_analysis.get("bypass") is True


def test_extension_manager_trigger_boundaries():
    em = ExtensionManager()
    em.toggle_extension("finance_crypto", True)
    # "análisis de acción de nvidia" should NOT be intercepted by finance_crypto quick quote extension
    match = em.find_extension_for_trigger("análisis de acción de nvidia")
    assert match is None

    # "precio de las acciones de nvidia" should match finance_crypto
    match_stock = em.find_extension_for_trigger("precio de las acciones de nvidia")
    assert match_stock is not None
    assert match_stock[0].id == "finance_crypto"


def test_google_translate_extension():
    ext = GoogleTranslateExtension()
    assert ext.is_configured() is True
    res = ext.execute_action("traduce", {"query": "traduce al inglés hola buenos días"})
    assert res["success"] is True
    assert "translated_text" in res
    assert res["target_lang"] == "en"


def test_profile_voice_connect_and_hangup():
    pm = ProfileManager()
    all_prof = pm.list_profiles()
    assert len(all_prof) >= 2
    # Verify JARVIS profile exists
    jarvis = next((p for p in all_prof if p.id == "jarvis"), None)
    assert jarvis is not None
