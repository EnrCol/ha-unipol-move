"""Archiviazione delle fatture originali in /media, saltando i PDF già presenti."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

from homeassistant.core import HomeAssistant

from .api import UnipolMoveApiError
from .coordinator import UnipolMoveCoordinator

_LOGGER = logging.getLogger(__name__)
_SAFE = re.compile(r"[^A-Za-z0-9_-]")


def archive_root(hass: HomeAssistant) -> Path:
    """Cartella media locale di Home Assistant (/media su HA OS)."""
    media = hass.config.media_dirs.get("local") or hass.config.path("media")
    return Path(media) / "unipol_move" / "fatture"


def invoice_path(root: Path, contract: str, invoice: dict) -> Path:
    """<radice>/<contratto>/<anno>/UnipolMove_Fattura_<numero>.pdf"""
    year = str(invoice["data"].year) if invoice.get("data") else "senza_data"
    number = _SAFE.sub("_", invoice["numero"])
    return root / _SAFE.sub("_", contract) / year / f"UnipolMove_Fattura_{number}.pdf"


def _exists(path: Path) -> bool:
    return path.is_file() and path.stat().st_size > 0


def _write(path: Path, pdf: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(pdf)
    os.replace(tmp, path)


async def async_archive_invoices(
    hass: HomeAssistant, coordinator: UnipolMoveCoordinator, number: str, counts: dict[str, int]
) -> bool:
    """Scarica le fatture mancanti del contratto. False se il numero non esiste."""
    invoices = [i for i in coordinator.data.official if i.get("numero") and i.get("id_documento")]
    if number:
        invoices = [i for i in invoices if i["numero"] == number]
        if not invoices:
            return False
    root = archive_root(hass)
    contract = coordinator.api.contract_id
    for invoice in invoices:
        path = invoice_path(root, contract, invoice)
        if await hass.async_add_executor_job(_exists, path):
            counts["present"] += 1
            continue
        try:
            pdf = await coordinator.api.get_invoice_pdf(invoice["id_documento"])
            await hass.async_add_executor_job(_write, path, pdf)
        except (UnipolMoveApiError, OSError) as err:
            _LOGGER.warning("Fattura %s non archiviata: %s", invoice["numero"], err)
            counts["failed"] += 1
            continue
        counts["saved"] += 1
    return True
