"""Spain: fuel price service of the Ministry for the Ecological Transition (MITECO).

Every station must report its prices. One request returns all stations (about 12 MB of
JSON), updated every half hour. There are no per-price timestamps or self/attended
distinction. The server sometimes drops connections, so a failed download is retried once.

The live list can be empty for days while the service still answers "OK" (December 2026).
The same service also has one file per past day, so without live prices the plugin uses
the latest of those: prices a day old instead of none.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

from fuelprice.core.models import Dataset
from fuelprice.core.plugin import CountryPlugin
from fuelprice.plugins.spain.parser import build_dataset

BASE_URL = "https://energia.serviciosmin.gob.es/ServiciosRESTCarburantes/PreciosCarburantes"
DATA_URL = f"{BASE_URL}/EstacionesTerrestres/"
HISTORY_URL = f"{BASE_URL}/EstacionesTerrestresHist/{{date}}"  # dd-mm-yyyy, yesterday at the latest
HISTORY_DAYS = 2  # yesterday's file may not be there yet just after midnight
MADRID = ZoneInfo("Europe/Madrid")
ATTEMPTS = 2
RETRY_DELAY = 5.0
log = logging.getLogger(__name__)


class SpainPlugin(CountryPlugin):
    code = "es"
    name = "España"
    currency = "EUR"
    center = (40.2, -3.7)
    zoom = 6
    has_service_modes = False
    # Discount chains (Ballenoil, Alcampo, bonÀrea, Plenergy...) sell 12-25% below
    # their neighbours: with the default 12% margin about 220 real prices were hidden.
    outlier_low = 0.25

    async def _download(self, client: httpx.AsyncClient, url: str) -> bytes:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                resp = await client.get(
                    url, headers={"Accept": "application/json"}, timeout=180, follow_redirects=True
                )
                resp.raise_for_status()
                return resp.content
            except httpx.TransportError:
                if attempt == ATTEMPTS:
                    raise
                log.warning("[es] download failed (attempt %d), retrying", attempt, exc_info=True)
                await asyncio.sleep(RETRY_DELAY)
        raise AssertionError("unreachable")

    async def _load(self, client: httpx.AsyncClient, url: str) -> Dataset:
        content = await self._download(client, url)
        # json.loads on bytes also accepts a UTF-8 byte-order mark.
        dataset = await asyncio.to_thread(lambda: build_dataset(json.loads(content)))
        if not dataset.stations:
            raise ValueError("no stations in the response")
        return dataset

    async def fetch(self, client: httpx.AsyncClient) -> Dataset:
        today = datetime.now(MADRID)
        past = [f"{today - timedelta(days=d):%d-%m-%Y}" for d in range(1, HISTORY_DAYS + 1)]
        errors: list[str] = []
        for name, url in [("live", DATA_URL), *((d, HISTORY_URL.format(date=d)) for d in past)]:
            try:
                dataset = await self._load(client, url)
            except (httpx.HTTPError, ValueError) as exc:
                log.warning("[es] %s prices unavailable: %s", name, exc)
                errors.append(f"{name}: {str(exc).splitlines()[0] if str(exc) else type(exc).__name__}")
                continue
            if name != "live":
                log.warning("[es] no live prices, using the daily file of %s", name)
            return dataset
        raise RuntimeError("; ".join(errors))
