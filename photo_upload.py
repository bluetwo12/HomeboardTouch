"""Validate and normalize mobile uploads into local slideshow images."""
import hashlib
import io
import os
import tempfile
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PIXELS = 40_000_000
MAX_EDGE = 3840
FORMATS = ["JPEG", "PNG", "WEBP"]


def normalize_photo(data, max_edge=MAX_EDGE):
    """Decode a bounded image and return normalized JPEG bytes without metadata."""
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            width, height = image.size
            if width * height > MAX_PIXELS or max(width, height) > 12_000:
                raise ValueError("Photo is too large to process. Resize it and try again.")
            if getattr(image, "is_animated", False):
                raise ValueError("Animated images are not supported.")
            image.verify()
        with Image.open(io.BytesIO(data), formats=FORMATS) as image:
            # Correct phone orientation before resizing; remove metadata on export.
            image = ImageOps.exif_transpose(image)
            image.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
            if "A" in image.getbands() or "transparency" in image.info:
                rgba = image.convert("RGBA")
                rgb = Image.new("RGB", rgba.size, "black")
                rgb.paste(rgba, mask=rgba.getchannel("A"))
            else:
                rgb = image.convert("RGB")
            rgb.info.clear()
            result = io.BytesIO()
            rgb.save(result, format="JPEG", quality=88, optimize=True)
            return result.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError) as exc:
        raise ValueError("Unsupported or damaged image. Use JPEG, PNG or WebP.") from exc



def store_photo(directory, data):
    """Store sanitized JPEG, deduplicate by normalized bytes; never keep original metadata."""
    content = normalize_photo(data)
    directory = Path(directory)
    if directory.is_symlink():
        raise ValueError("Photo folder cannot be a symbolic link.")
    directory.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(content).hexdigest() + ".jpg"
    target = directory / name
    if target.is_symlink():
        raise ValueError("Photo destination is invalid.")
    if target.is_file():
        return name, True
    fd, temp = tempfile.mkstemp(prefix=".homeboard-photo-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    return name, False
