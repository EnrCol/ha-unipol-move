"""Diagnostica: mostra la STRUTTURA delle risposte del portale, senza dati personali.

Serve per adattare l'integrazione se Unipol Move usa nomi di campo diversi.
"""

from __future__ import annotations

import re
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import UnipolMoveConfigEntry

_SENSITIVE = re.compile(
    r"targa|plate|dispositivo|device|obu|seriale|serial|codice|contratt|contract|nome|cognome|name|"
    r"email|mail|tel|phone|iban|fiscal|indirizzo|address|token|session|cliente|customer|pan|carta|fattura",
    re.IGNORECASE,
)


def _shape(obj: Any, key: str = "", depth: int = 0) -> Any:
    if depth > 8:
        return "…"
    if isinstance(obj, dict):
        return {k: _shape(v, k, depth + 1) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_shape(x, key, depth + 1) for x in obj[:3]] + ([f"... ({len(obj)} elementi)"] if len(obj) > 3 else [])
    if key and _SENSITIVE.search(key) and obj not in (None, ""):
        return f"<{type(obj).__name__} oscurato>"
    return obj


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: UnipolMoveConfigEntry) -> dict[str, Any]:
    data = entry.runtime_data.data
    sample = dict(data.raw_sample)
    if isinstance(sample.get("dispositivi"), list):
        sample["dispositivi"] = [f"<dispositivo {i + 1} oscurato>" for i in range(len(sample["dispositivi"]))]
    return {
        "risposta_movimenti": _shape(sample),
        "movimenti": len(data.movements),
        "da_addebitare": len(data.to_be_charged),
        "targhe": len(data.plates),
        "targhe_aggiunte_a_mano": len(data.extra_plates),
        "dispositivi": len(data.devices),
        "fatture_ufficiali": len(data.official),
        "fatture_con_pedaggi_noti": sum(1 for i in data.invoices() if i["pedaggi"] is not None),
        "campi_riconosciuti": {
            "con_data": sum(1 for m in data.movements if m["data"]),
            "con_importo": sum(1 for m in data.movements if m["importo"] is not None),
            "con_tratta": sum(1 for m in data.movements if m["da"] or m["a"]),
            "con_targa": sum(1 for m in data.movements if m["targa"]),
        },
    }
