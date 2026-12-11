"""Uploaded pictures are decoded and re-encoded, so only clean WebP files are ever stored or served."""

import io
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import get_settings
from app.core.security import new_token

MAX_UPLOAD_BYTES = 3 * 1024 * 1024
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP", "GIF"}


class ImageError(ValueError):
    pass


def save_image(raw: bytes, folder: str, prefix: str, size: int, square: bool, fmt: str = "WEBP") -> str:
    """Returns the stored path relative to the uploads dir, e.g. avatars/12_xxx.webp. Email pictures are PNG
    (fmt="PNG"): Outlook does not show WebP."""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImageError("file_too_large")
    try:
        img = Image.open(io.BytesIO(raw))
        img.verify()
        img = Image.open(io.BytesIO(raw))
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ImageError("not_an_image") from exc
    if img.format not in ALLOWED_FORMATS:
        raise ImageError("not_an_image")
    img = ImageOps.exif_transpose(img).convert("RGBA")
    if square:
        img = ImageOps.fit(img, (size, size), Image.LANCZOS)
    else:
        img.thumbnail((size, size), Image.LANCZOS)
    target_dir = get_settings().uploads_dir / folder
    target_dir.mkdir(parents=True, exist_ok=True)
    name = f"{prefix}_{new_token(12)}.{'png' if fmt == 'PNG' else 'webp'}"
    if fmt == "PNG":
        img.save(target_dir / name, "PNG", optimize=True)
    else:
        img.save(target_dir / name, "WEBP", quality=88)
    return f"{folder}/{name}"


def delete_upload(rel_path: str | None) -> None:
    if not rel_path:
        return
    path = (get_settings().uploads_dir / rel_path).resolve()
    if get_settings().uploads_dir.resolve() in path.parents and path.exists():
        path.unlink()


def upload_url(rel_path: str | None) -> str | None:
    return f"/api/v1/files/{rel_path}" if rel_path else None


def uploads_root() -> Path:
    root = get_settings().uploads_dir
    root.mkdir(parents=True, exist_ok=True)
    return root
