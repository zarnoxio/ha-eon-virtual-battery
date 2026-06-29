import logging
from dataclasses import dataclass
from typing import Optional, List, Dict, Any
import asyncio

import requests
from datetime import datetime
import holidays
from custom_components.eon_vb.distribuce24.exceptions import AuthenticationError, ApiError
from homeassistant.core import HomeAssistant
from zoneinfo import ZoneInfo

_LOGGER = logging.getLogger(__name__)

CZ_TZ = ZoneInfo("Europe/Prague")

class Distribuce24Client:
    TOKEN_URL = "https://idm.distribuce24.cz/oauth/token"
    DATA_URL = "https://data.distribuce24.cz/rest/spotreby"

    def __init__(
        self,
        hass: HomeAssistant,
        client_id: str,
        client_secret: str,
        scope: str = "namerena_data_openapi",
        timeout: int = 30,
    ):
        self.hass = hass
        self._token_type = None
        self.client_id = client_id
        self.client_secret = client_secret
        self.scope = scope
        self.timeout = timeout

        self._access_token: str | None = None

    # -------------------------
    # OAuth2
    # -------------------------

    async def async_authenticate(self) -> None:
        from custom_components.eon_vb.utils.download import Download
        from homeassistant.helpers.aiohttp_client import async_get_clientsession
        
        data = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
            "scope": self.scope,
        }

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        }

        session = async_get_clientsession(self.hass)
        try:
            async with asyncio.timeout(self.timeout):
                async with session.post(self.TOKEN_URL, data=data, headers=headers) as r:
                    if r.status != 200:
                        text = await r.text()
                        raise AuthenticationError(f"Token request failed ({r.status}): {text}")
                    j = await r.json()
                    self._access_token = j.get("access_token")
                    self._token_type = j.get("token_type", "Bearer")
        except Exception as e:
            raise AuthenticationError(f"Authentication failed: {e}")

        if not self._access_token:
            raise AuthenticationError("No access_token in response")

    async def async_login(self) -> bool:
        """Alias for compatibility with coordinator login check"""
        try:
             await self.async_authenticate()
             return True
        except Exception:
             return False

    async def _async_get_auth_headers(self) -> dict:
        if not self._access_token:
            await self.async_authenticate()

        # according to documentation it must be "Bearer" with capital B
        token_type = "Bearer" if self._token_type.lower() == "bearer" else self._token_type
        return {
            "Authorization": f"{token_type} {self._access_token}",
            "Accept": "application/json",
        }

    # -------------------------
    # API calls
    # -------------------------

    async def async_get_spotreby(
        self,
        ean: str,
        profile: str,
        date_from: datetime,
        date_to: datetime,
    ) -> list[dict]:
        """
        Stiahne všetky spotreby pre zadaný rozsah (predpokladá sa, že rozsah je jeden mesiac).
        """
        from custom_components.eon_vb.utils.download import Download
        
        # Convert local time to UTC for API parameters
        date_from_utc = date_from.astimezone(ZoneInfo("UTC"))
        date_to_utc = date_to.astimezone(ZoneInfo("UTC"))
        
        params = {
            "ean": ean,
            "profile": profile,
            "from": date_from_utc.strftime("%Y-%m-%dT%H:%M:00.000Z"),
            "to": date_to_utc.strftime("%Y-%m-%dT%H:%M:00.000Z"),
        }
        _LOGGER.debug(f"DEBUG: async_get_spotreby params before Download.get_json: {params}") # Added debug log

        headers = await self._async_get_auth_headers()
        
        d_from_str = date_from_utc.strftime("%Y%m%d")
        d_to_str = date_to_utc.strftime("%Y%m%d")
        filename = f"spotreba_{ean}_{profile}_{d_from_str}_{d_to_str}"
        
        data = await Download.get_json(self.hass, self.DATA_URL, filename, headers=headers, params=params)
        
        if data is None:
            _LOGGER.debug("Data is None, trying to re-authenticate and fetch again.")
            self._access_token = None
            headers = await self._async_get_auth_headers()
            data = await Download.get_json(self.hass, self.DATA_URL, filename, headers=headers, params=params)

        if data is None:
             _LOGGER.warning(f"Consumption request failed or no data available for profile {profile} (from {d_from_str} to {d_to_str}). Ignoring missing data.")
             return []

        # The logic to handle data structure is moved to _extract_intervals in logic.py
        # This function should just return the raw data received from the API/cache
        return data


@dataclass(frozen=True)
class EGDHdoSpecs:
    """Technické parametre pre distribútora E.GD."""
    psc: str
    code_a: str
    code_b: str
    code_dp: str
    sazba: str = "D57d"
    relay: str = "relé1-TAR"  # TAR je kľúčový pre fakturačné meranie
    region: str = "V"

    @property
    def schedule_url(self) -> str:
        return (
            f"https://hdo.distribuce24.cz/casy"
            f"?psc={self.psc}&a={self.code_a}&b={self.code_b}&dp={self.code_dp}&region={self.region}"
        )

class Distribuce24HDOClient:
    """Klient pre sťahovanie a spracovanie HDO dát z Distribuce24 (E.GD)."""

    def __init__(self, hass, specs: EGDHdoSpecs):
        self.hass = hass
        self.specs = specs
        self.data: Optional[List[Dict[str, Any]]] = None
        self.cz_holidays = None

    async def update(self) -> None:
        """Stiahne aktuálne dáta o HDO pomocou Download utility."""
        from custom_components.eon_vb.utils.download import Download
        
        if self.cz_holidays is None:
            self.cz_holidays = await self.hass.async_add_executor_job(holidays.country_holidays, 'CZ')

        try:
            _LOGGER.debug(f"Sťahujem HDO dáta: {self.specs.schedule_url}")
            # Use Download class to handle fetch and cache
            filename = f"hdo_{self.specs.psc}_{self.specs.code_a}_{self.specs.code_b}_{self.specs.code_dp}"
            
            data = await Download.get_json(self.hass, self.specs.schedule_url, filename)
            if data:
                self.data = data
            else:
                _LOGGER.error("Chyba pri sťahovaní HDO dát z distribuce24 (žiadne dáta).")
                self.data = None
        except Exception as e:
            _LOGGER.error(f"Chyba pri sťahovaní HDO dát z distribuce24: {e}")
            self.data = None

    def get_active_schedule(self, dt: datetime) -> Optional[Dict[str, Any]]:
        """Vyfiltruje správne relé a overí platnosť dátumu."""
        if not isinstance(self.data, list):
            return None

        # API returns list of regions/records. Each record has a list of 'sazby'.
        for entry in self.data:
            sazby = entry.get("sazby", [])
            for sazba_item in sazby:
                full_name = sazba_item.get('sazba', '')
                
                if self.specs.sazba.upper() in full_name.upper() and self.specs.relay in full_name:
                    od_dict = entry.get("od")
                    do_dict = entry.get("do")
                    if isinstance(od_dict, dict) and isinstance(do_dict, dict):
                        try:
                            # Dátum z E.GD štruktúry je v 'od' a 'do' root uzlu entry, nie sazba_item
                            valid_from = self._parse_date(od_dict).astimezone(CZ_TZ)
                            valid_to = self._parse_date(do_dict).astimezone(CZ_TZ)
                            
                            # Compare dates (ignore time)
                            dt_date = dt.astimezone(CZ_TZ).date()
                            if valid_from.date() <= dt_date <= valid_to.date():
                                return sazba_item
                        except Exception as e:
                            _LOGGER.debug(f"Chyba pri parsovaní dátumu v stiahnutých dátach: {e}")
                            continue
        return None
        
    async def is_nt_active(self, dt: datetime) -> bool:
        """Zistí, či v danom čase platí nízky tarif (NT)."""
        if self.data is None:
            await self.update()
            
        schedule = self.get_active_schedule(dt)
        if not schedule:
            return False # Fallback to VT

        # Determine day of week or holiday in local time
        dt_local = dt.astimezone(CZ_TZ)
        dt_date = dt_local.date()
        is_holiday = dt_date in self.cz_holidays
        day_of_week = 7 if is_holiday else dt_local.isoweekday()

        # Find times for the day
        dny = schedule.get("dny", [])
        for den in dny:
            if den.get("denVTydnu") == day_of_week:
                casy = den.get("casy", [])
                time_str = dt_local.strftime("%H:%M")
                
                for cas in casy:
                    od_time = cas.get("od")
                    do_time = cas.get("do")
                    if od_time and do_time:
                        if od_time <= time_str < do_time:
                            return True
                break # We checked the day, no need to look further

        return False

    @staticmethod
    def _parse_date(d_dict: Dict[str, str]) -> datetime:
        """Pomocná funkcia na parsovanie dátumu z E.GD štruktúry."""
        # Rok 9999 znamená nekonečnú platnosť
        if not d_dict:
            return datetime.now(tz=CZ_TZ)
            
        year = int(d_dict['rok'])
        if year > 2099:
            year = 2099
        return datetime(year, int(d_dict['mesic']), int(d_dict['den']), tzinfo=CZ_TZ)