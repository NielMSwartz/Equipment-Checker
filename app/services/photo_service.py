"""Photograph persistence helpers."""
from __future__ import annotations

from flask import current_app
from flask_login import current_user

from ..extensions import db
from ..models import Equipment, Inspection, Photo, Site
from .storage import delete_photo_files, store_photo


class PhotoBatchError(Exception):
    """Raised when one or more images in a batch cannot be accepted."""


def add_photos(
    files,
    *,
    site: Site,
    equipment: Equipment | None = None,
    inspection: Inspection | None = None,
    caption: str | None = None,
    uploaded_by=None,
) -> list[Photo]:
    """Validate, optimise and attach a batch of photographs.

    If any file fails, files already written to storage are removed and the
    caller is expected to roll back the transaction.
    """
    selected = [file for file in (files or []) if file and file.filename]
    if not selected:
        return []
    if len(selected) > 12:
        raise PhotoBatchError("Upload at most 12 photographs at a time.")

    created: list[Photo] = []
    stored_keys: list[str] = []
    try:
        for file in selected:
            stored = store_photo(file, site.id, equipment.id if equipment else None)
            stored_keys.extend([stored.storage_key, stored.thumbnail_key])
            photo = Photo(
                site_id=site.id,
                equipment_id=equipment.id if equipment else None,
                inspection_id=inspection.id if inspection else None,
                storage_key=stored.storage_key,
                thumbnail_key=stored.thumbnail_key,
                caption=(caption or "").strip()[:300] or None,
                original_filename=(file.filename or "")[:255] or None,
                content_type=stored.content_type,
                size_bytes=stored.size_bytes,
                width=stored.width,
                height=stored.height,
                uploaded_by_id=getattr(uploaded_by or current_user, "id", None),
            )
            db.session.add(photo)
            created.append(photo)
        db.session.flush()
        return created
    except Exception as exc:
        for key in stored_keys:
            try:
                from .storage import get_storage

                get_storage().delete(key)
            except Exception:  # pragma: no cover
                current_app.logger.warning("Failed cleaning up uploaded photo %s", key, exc_info=True)
        if isinstance(exc, PhotoBatchError):
            raise
        raise PhotoBatchError(str(exc) or "One of the photographs could not be processed.") from exc


def remove_photo(photo: Photo) -> None:
    """Remove a photo row and its stored files."""
    delete_photo_files(photo.storage_key, photo.thumbnail_key)
    db.session.delete(photo)
