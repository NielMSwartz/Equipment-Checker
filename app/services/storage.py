"""Image validation, optimisation and pluggable object storage.

Local storage is the default for development and tests. Set
``STORAGE_BACKEND=s3`` plus the S3_* environment variables for S3-compatible
cloud storage in production.
"""
from __future__ import annotations

import io
import uuid
from dataclasses import dataclass
from pathlib import Path

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.datastructures import FileStorage

# Reject decompression bombs while allowing modern high-resolution phone photos.
Image.MAX_IMAGE_PIXELS = 60_000_000

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


class ImageValidationError(ValueError):
    """Raised when an upload is not a safe, supported image."""


@dataclass
class ProcessedImage:
    main: bytes
    thumbnail: bytes
    width: int
    height: int
    content_type: str = "image/jpeg"
    extension: str = "jpg"


@dataclass
class StoredPhoto:
    storage_key: str
    thumbnail_key: str
    width: int
    height: int
    size_bytes: int
    content_type: str


def _file_size(file: FileStorage) -> int:
    position = file.stream.tell()
    file.stream.seek(0, io.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(position)
    return size


def process_image(file: FileStorage) -> ProcessedImage:
    """Validate and optimise an uploaded image.

    - verifies the bytes are a real JPEG/PNG/WebP image,
    - applies EXIF orientation,
    - flattens transparency onto white,
    - limits dimensions for storage/performance while keeping defect detail,
    - produces a gallery thumbnail.
    """
    if file is None or not file.filename:
        raise ImageValidationError("Choose a photograph to upload.")

    extension = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if extension not in ALLOWED_EXTENSIONS:
        raise ImageValidationError("Only JPG, PNG and WebP images are accepted.")

    size = _file_size(file)
    if size <= 0:
        raise ImageValidationError("The uploaded file is empty.")
    if size > current_app.config["MAX_PHOTO_BYTES"]:
        limit_mb = current_app.config["MAX_PHOTO_BYTES"] / (1024 * 1024)
        raise ImageValidationError(f"Each photograph must be smaller than {limit_mb:.0f} MB.")

    try:
        file.stream.seek(0)
        with Image.open(file.stream) as probe:
            probe.verify()
        file.stream.seek(0)
        with Image.open(file.stream) as image:
            if image.format not in ALLOWED_FORMATS:
                raise ImageValidationError("Only JPG, PNG and WebP images are accepted.")
            image = ImageOps.exif_transpose(image)
            width, height = image.size
            if width < 40 or height < 40:
                raise ImageValidationError("The image is too small to be useful evidence.")

            if image.mode in {"RGBA", "LA"}:
                background = Image.new("RGB", image.size, (255, 255, 255))
                alpha = image.getchannel("A") if image.mode == "RGBA" else image.getchannel("LA").getchannel("A")
                background.paste(image.convert("RGB"), mask=alpha)
                image = background
            elif image.mode != "RGB":
                image = image.convert("RGB")

            max_dimension = current_app.config["MAX_IMAGE_DIMENSION"]
            image.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)

            main_buffer = io.BytesIO()
            image.save(main_buffer, format="JPEG", quality=85, optimize=True, progressive=True)

            thumb = image.copy()
            thumb.thumbnail(
                (current_app.config["THUMBNAIL_DIMENSION"], current_app.config["THUMBNAIL_DIMENSION"]),
                Image.Resampling.LANCZOS,
            )
            thumb_buffer = io.BytesIO()
            thumb.save(thumb_buffer, format="JPEG", quality=80, optimize=True, progressive=True)

            return ProcessedImage(
                main=main_buffer.getvalue(),
                thumbnail=thumb_buffer.getvalue(),
                width=image.width,
                height=image.height,
            )
    except ImageValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageValidationError("The file is not a valid or readable image.") from exc


class BaseStorage:
    def save(self, key: str, data: bytes, content_type: str = "image/jpeg") -> None:
        raise NotImplementedError

    def read(self, key: str) -> bytes:
        raise NotImplementedError

    def delete(self, key: str) -> None:
        raise NotImplementedError

    def url(self, key: str, expires: int = 3600) -> str | None:
        return None

    def exists(self, key: str) -> bool:
        try:
            self.read(key)
            return True
        except Exception:
            return False


class LocalStorage(BaseStorage):
    def __init__(self, root: str):
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        safe_key = key.replace("\\", "/").lstrip("/")
        target = (self.root / safe_key).resolve()
        if self.root.resolve() not in target.parents and target != self.root.resolve():
            raise ValueError("Invalid storage key")
        return target

    def save(self, key: str, data: bytes, content_type: str = "image/jpeg") -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def read(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            path.unlink()
        # Remove now-empty directories (best effort).
        parent = path.parent
        while parent != self.root and parent.exists():
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent


class S3Storage(BaseStorage):
    def __init__(self, config: dict):
        import boto3
        from botocore.config import Config as BotoConfig

        if not config.get("S3_BUCKET"):
            raise RuntimeError("S3_BUCKET must be configured when STORAGE_BACKEND=s3")
        self.bucket = config["S3_BUCKET"]
        self.public_base_url = (config.get("S3_PUBLIC_BASE_URL") or "").rstrip("/")
        self.client = boto3.client(
            "s3",
            region_name=config.get("S3_REGION") or "auto",
            endpoint_url=config.get("S3_ENDPOINT_URL") or None,
            aws_access_key_id=config.get("S3_ACCESS_KEY_ID") or None,
            aws_secret_access_key=config.get("S3_SECRET_ACCESS_KEY") or None,
            config=BotoConfig(signature_version="s3v4", retries={"max_attempts": 3}),
        )

    def save(self, key: str, data: bytes, content_type: str = "image/jpeg") -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            CacheControl="public, max-age=31536000, immutable",
        )

    def read(self, key: str) -> bytes:
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        return response["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def url(self, key: str, expires: int = 3600) -> str | None:
        if self.public_base_url:
            return f"{self.public_base_url}/{key}"
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires,
        )


def get_storage() -> BaseStorage:
    if "photo_storage" not in current_app.extensions:
        if current_app.config["STORAGE_BACKEND"] == "s3":
            current_app.extensions["photo_storage"] = S3Storage(current_app.config)
        else:
            current_app.extensions["photo_storage"] = LocalStorage(current_app.config["UPLOAD_FOLDER"])
    return current_app.extensions["photo_storage"]


def store_photo(file: FileStorage, site_id: int, equipment_id: int | None = None) -> StoredPhoto:
    processed = process_image(file)
    token = uuid.uuid4().hex
    prefix = f"photos/site-{site_id}"
    if equipment_id:
        prefix += f"/equipment-{equipment_id}"
    key = f"{prefix}/{token}.jpg"
    thumb_key = f"{prefix}/{token}_thumb.jpg"

    storage = get_storage()
    storage.save(key, processed.main, processed.content_type)
    storage.save(thumb_key, processed.thumbnail, processed.content_type)

    return StoredPhoto(
        storage_key=key,
        thumbnail_key=thumb_key,
        width=processed.width,
        height=processed.height,
        size_bytes=len(processed.main),
        content_type=processed.content_type,
    )


def delete_photo_files(storage_key: str | None, thumbnail_key: str | None) -> None:
    storage = get_storage()
    for key in (storage_key, thumbnail_key):
        if key:
            try:
                storage.delete(key)
            except Exception:  # pragma: no cover - storage cleanup is best effort
                current_app.logger.warning("Unable to delete stored file %s", key, exc_info=True)


def store_branding_image(file: FileStorage) -> str:
    """Validate and store an organisation logo. Returns the storage key."""
    processed = process_image(file)
    # Logos are often wide; create a reasonably sized transparent-free JPEG.
    key = f"branding/logo-{uuid.uuid4().hex}.jpg"
    storage = get_storage()
    storage.save(key, processed.main, "image/jpeg")
    return key
