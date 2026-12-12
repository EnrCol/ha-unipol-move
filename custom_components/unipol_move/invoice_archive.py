"""Archive original invoices in an explicitly selected local or mounted directory."""
from __future__ import annotations

import hashlib
import logging
import os
import re
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .api import UnipolMoveApiError
from .const import DOMAIN, MAX_INVOICE_PDF_BYTES

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceResponse
    from .coordinator import UnipolMoveCoordinator

_LOGGER = logging.getLogger(__name__)
_MARKER = ".ha-invoice-archive"


def _check_root(root: Path) -> None:
    # The marker disappears when a NAS mount is absent, even if its mount point remains.
    if not root.is_dir() or root.resolve(strict=True) != root:
        raise ValueError("Invalid archive directory")
    marker = root / _MARKER
    if marker.is_symlink() or marker.read_text(encoding="utf-8").strip() != DOMAIN:
        raise ValueError("Archive marker missing or invalid")


def archive_root(directory: str, media_dirs: list[str]) -> Path:
    requested = Path(directory)
    if not requested.is_absolute() or ".." in requested.parts:
        raise ValueError("Invalid archive directory")
    root = requested.resolve(strict=True)
    bases = [Path("/share"), Path("/media"), *(Path(p) for p in media_dirs)]
    if requested != root or not any(root != base.resolve() and root.is_relative_to(base.resolve()) for base in bases):
        raise ValueError("Archive must be a media/share subdirectory")
    _check_root(root)
    return root


def archive_path(root: Path, contract: str, invoice: dict) -> Path:
    _check_root(root)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", contract):
        raise ValueError("Invalid contract")
    issued = invoice.get("data")
    document = invoice.get("id_documento")
    number = str(invoice.get("numero") or "")
    if not isinstance(issued, date) or not isinstance(document, str) or not document.strip() or not number:
        raise ValueError("Invoice without official document or date")
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", number)[:60]
    key = hashlib.sha256(document.encode()).hexdigest()[:20]
    path = root / contract / str(issued.year) / f"{issued.isoformat()}-unipolmove-fattura-{safe}-{key}.pdf"
    _check_path(root, path)
    return path


def _check_path(root: Path, path: Path) -> None:
    _check_root(root)
    if not path.resolve().is_relative_to(root) or any(p.is_symlink() for p in (path, *path.parents) if p != root and p.is_relative_to(root)):
        raise ValueError("Invalid archive path")


def _validate_pdf(pdf: bytes) -> None:
    if len(pdf) > MAX_INVOICE_PDF_BYTES or not pdf.startswith(b"%PDF-") or b"%%EOF" not in pdf[-2048:]:
        raise ValueError("Invalid or incomplete PDF")


def read_pdf(root: Path, path: Path) -> bytes | None:
    _check_path(root, path)
    try:
        with path.open("rb") as file:
            pdf = file.read(MAX_INVOICE_PDF_BYTES + 1)
    except FileNotFoundError:
        return None
    _validate_pdf(pdf)
    return pdf


def save_pdf(root: Path, path: Path, pdf: bytes) -> bool:
    """Create exclusively, never overwrite even if another writer races us."""
    _validate_pdf(pdf)
    _check_path(root, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _check_path(root, path)
    try:
        file = path.open("xb")
    except FileExistsError:
        if read_pdf(root, path) is None:
            raise ValueError("Archive file disappeared") from None
        return False
    try:
        with file:
            file.write(pdf)
            file.flush()
            os.fsync(file.fileno())
        _check_root(root)
    except BaseException:
        # Only remove the incomplete file just created by this invocation, and only
        # while the original archive is still mounted.
        try:
            _check_path(root, path)
            path.unlink(missing_ok=True)
        except (OSError, ValueError):
            pass
        raise
    return True


async def async_archive_invoices(hass: HomeAssistant, coordinator: UnipolMoveCoordinator, directory: str, number: str | None) -> ServiceResponse:
    """Archive missing official PDFs, returning counts and actual due dates."""
    run = hass.async_add_executor_job
    async with coordinator.invoice_archive_lock:
        if coordinator.data is None:
            raise ServiceValidationError("Storico fatture non disponibile")
        invoices = list(coordinator.data.official)
        if number is not None:
            invoices = [i for i in invoices if i.get("numero") == number]
            if len(invoices) != 1:
                raise ServiceValidationError("Fattura non trovata o ambigua")
        try:
            root = await run(archive_root, directory, list(hass.config.media_dirs.values()))
        except (OSError, ValueError):
            raise HomeAssistantError("Archivio fatture non disponibile: verificare cartella e file di controllo") from None
        result = {"saved": 0, "present": 0, "failed": 0, "skipped": 0, "invoices": []}
        for invoice in invoices:
            if not invoice.get("id_documento") or not invoice.get("data"):
                result["skipped"] += 1
                continue
            try:
                path = await run(archive_path, root, coordinator.api.contract_id, invoice)
                pdf = await run(read_pdf, root, path)
                if pdf is not None:
                    await coordinator.async_read_document_metadata(invoice, pdf)
                    result["present"] += 1
                else:
                    pdf = await coordinator.async_get_invoice_document(invoice)
                    saved = await run(save_pdf, root, path, pdf)
                    result["saved" if saved else "present"] += 1
                result["invoices"].append({"numero": invoice["numero"], "scadenza": invoice.get("scadenza")})
            except (UnipolMoveApiError, OSError, ValueError) as err:
                result["failed"] += 1
                _LOGGER.warning("Archiviazione di una fattura non riuscita (%s)", type(err).__name__)
                # Stop if the mount has disappeared, rather than retrying every invoice.
                try:
                    await run(_check_root, root)
                except (OSError, ValueError):
                    raise HomeAssistantError("Archivio fatture non disponibile") from None
        if result["failed"] and not (result["saved"] or result["present"]):
            raise HomeAssistantError("Nessun PDF archiviato: verificare la disponibilità dei documenti e dell'archivio")
        return result
