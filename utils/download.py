import json
import os
import asyncio
import logging
from pathlib import Path
from typing import Any, Optional, Dict

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)


class Download:
    """Utilita pre asynchrónne sťahovanie JSON dát s automatickou cache."""

    @staticmethod
    def _get_cache_dir(hass: HomeAssistant) -> Path:
        """Vráti cestu do cache priečinka v rámci integrácie."""
        path = Path(hass.config.path("custom_components", "eon_vb", "cache"))
        return path

    @staticmethod
    async def get_json(
            hass: HomeAssistant,
            url: str,
            filename: str,
            headers: Optional[Dict[str, str]] = None,
            params: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """
        Stiahne JSON z URL a uloží ho do cache.
        Ak sťahovanie zlyhá, pokúsi sa načítať dáta z lokálneho disku.
        """
        cache_dir = await hass.async_add_executor_job(Download._get_cache_dir, hass)
        cache_file = cache_dir / f"{filename}.json"
        session = async_get_clientsession(hass)

        def _save_to_disk(data: Any):
            """Synchrónna časť ukladania na disk (atomický zápis)."""
            cache_dir.mkdir(parents=True, exist_ok=True)
            temp_file = cache_file.with_suffix(".tmp")
            try:
                with open(temp_file, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
                os.replace(temp_file, cache_file)
            except Exception as e:
                _LOGGER.error("Chyba pri zápise cache súboru %s: %s", filename, e)

        def _load_from_disk() -> Any:
            """Synchrónna časť načítania z disku."""
            if not cache_file.exists():
                return None
            try:
                return json.loads(cache_file.read_text(encoding="utf-8"))
            except Exception as e:
                _LOGGER.error("Chyba pri čítaní cache súboru %s: %s", filename, e)
                return None

        try:
            _LOGGER.debug("Sťahujem dáta z URL: %s", url)
            async with asyncio.timeout(30):
                async with session.get(url, headers=headers, params=params) as response:
                    response.raise_for_status()
                    data = await response.json()

                    # Úspešne stiahnuté -> aktualizujeme cache
                    await hass.async_add_executor_job(_save_to_disk, data)
                    return data

        except Exception as err:
            _LOGGER.warning(
                "Sťahovanie z %s zlyhalo (%s). Skúšam načítať lokálnu cache.",
                url, err
            )
            cached_data = await hass.async_add_executor_job(_load_from_disk)
            if cached_data:
                return cached_data

            _LOGGER.error("Dáta nie sú dostupné v API ani v cache.")
            return None
