"""Vista HTTP autenticata che restituisce il rendiconto PDF di una fattura.

URL: /api/unipol_move/rendiconto/<numero fattura | da_addebitare>[?download=1]
Serve solo a utenti già autenticati su Home Assistant (requires_auth = True).
Il PDF viene generato dal sito ("stampa movimenti") con i transiti di quella fattura.
I rendiconti delle fatture già emesse restano in cache in /config/unipol_move/rendiconti/.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from aiohttp import web

from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.http import KEY_HASS

from .api import UnipolMoveApiError
from .const import CONF_HOLDER, DOMAIN

_LOGGER = logging.getLogger(__name__)
_SAFE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
PENDING = "da_addebitare"


def cache_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(DOMAIN, "rendiconti"))


class UnipolMoveReportView(HomeAssistantView):
    url = "/api/unipol_move/rendiconto/{number}"
    name = "api:unipol_move:rendiconto"
    requires_auth = True

    async def get(self, request: web.Request, number: str) -> web.StreamResponse:
        hass: HomeAssistant = request.app[KEY_HASS]
        if not _SAFE.match(number):
            return web.Response(status=400, text="Numero fattura non valido")

        # Cerca la fattura tra i contratti configurati
        found = None
        for entry in hass.config_entries.async_entries(DOMAIN):
            if entry.state is not ConfigEntryState.LOADED or not entry.runtime_data.data:
                continue
            raw = entry.runtime_data.data.raw_for_invoice(number)
            if raw:
                found = (entry, raw)
                break
        if not found:
            return web.Response(status=404, text="Fattura non trovata o nessun movimento")
        entry, raw = found
        coordinator = entry.runtime_data
        invoice = next((i for i in coordinator.data.invoices() if i["numero"] == number), None)

        year = (invoice["competenza"][:4] if invoice else "") or "altro"
        path = cache_dir(hass) / year / f"{number}.pdf"
        cacheable = number != PENDING  # i movimenti da addebitare cambiano ancora

        def _read() -> bytes | None:
            return path.read_bytes() if cacheable and path.is_file() else None

        def _write(data: bytes) -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)

        pdf = await hass.async_add_executor_job(_read)
        if pdf is None:
            try:
                pdf = await coordinator.api.get_report_pdf(raw, entry.options.get(CONF_HOLDER, ""))
            except UnipolMoveApiError as err:
                _LOGGER.warning("Rendiconto %s non disponibile: %s", number, err)
                return web.Response(status=502, text=f"PDF non disponibile: {err}")
            if cacheable:
                await hass.async_add_executor_job(_write, pdf)

        label = f"{invoice['competenza']}_{number}" if invoice and invoice["competenza"] else number
        filename = re.sub(r"[^A-Za-z0-9_.-]", "", f"UnipolMove_{label}") + ".pdf"
        disposition = "attachment" if request.query.get("download") == "1" else "inline"
        return web.Response(
            body=pdf,
            content_type="application/pdf",
            headers={
                "Content-Disposition": f'{disposition}; filename="{filename}"',
                "Cache-Control": "private, max-age=600",
            },
        )
