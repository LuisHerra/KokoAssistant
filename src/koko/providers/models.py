"""
Single access point for cloud model IDs.

    from koko.providers.models import models
    client.messages.create(model=models().anthropic_fast, ...)

Values come from `config.yaml → models:` (see koko.config.ModelsConfig) and are
cached on first use. `reload_models()` forces a re-read (e.g. after editing the
settings from the UI).
"""
from __future__ import annotations

import logging
from functools import lru_cache

from koko.config import ModelsConfig, load_config

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def models() -> ModelsConfig:
    try:
        return load_config().models
    except Exception as e:  # corrupt config: use the defaults
        logger.warning(f"[models] Could not read config.yaml ({e}); using default models.")
        return ModelsConfig()


def reload_models() -> ModelsConfig:
    models.cache_clear()
    return models()
