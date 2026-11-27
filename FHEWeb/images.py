"""Upload validation and ciphertext visualisation. Pillow only."""

import io
import os
import re

from PIL import Image, UnidentifiedImageError

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
ALLOWED_FORMATS = {"PNG", "JPEG", "BMP", "WEBP"}
ALLOWED_MODES = {"1", "L", "LA", "P", "PA", "RGB", "RGBA", "CMYK"}
IMAGE_SIDE = 32
Image.MAX_IMAGE_PIXELS = 4_000_000          # decompression-bomb guard

SAMPLE_PATTERN = re.compile(r"^(Handgun|Knife)/[A-Za-z0-9_.-]{1,64}\.png$")


class UploadError(ValueError):
    """The uploaded file cannot be used. The message is shown to the user as is."""


def to_rgb(image):
    if image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(background, rgba).convert("RGB")
    return image.convert("RGB")


def load_upload(data):
    """Returns a 32x32 RGB image or raises UploadError."""
    if not data:
        raise UploadError("Không nhận được dữ liệu ảnh.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise UploadError("Ảnh lớn hơn 2 MB.")
    try:
        image = Image.open(io.BytesIO(data))
        image_format, size, mode = image.format, image.size, image.mode
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise UploadError("Tệp không phải ảnh hợp lệ. Chỉ nhận PNG, JPEG, BMP hoặc WebP.")
    if image_format not in ALLOWED_FORMATS:
        raise UploadError("Định dạng không được hỗ trợ. Chỉ nhận PNG, JPEG, BMP hoặc WebP.")
    if size != (IMAGE_SIDE, IMAGE_SIDE):
        raise UploadError(f"Ảnh phải đúng {IMAGE_SIDE}×{IMAGE_SIDE} điểm ảnh, ảnh của bạn là {size[0]}×{size[1]}.")
    if mode not in ALLOWED_MODES:
        raise UploadError(f"Chế độ màu {mode} không được hỗ trợ.")
    try:
        image.load()
    except (OSError, ValueError):
        raise UploadError("Ảnh bị hỏng, không đọc được hết dữ liệu.")
    return to_rgb(image)


def cipher_to_png(source, destination, side=256):
    """Draws real ciphertext bytes as a side x side greyscale image.

    A CKKS coefficient is a 64-bit word that uses about 52 bits. The padding bytes are left out so
    that the picture shows the random bytes and not the padding. The window starts a
    quarter of the way into the file, well after the serialisation header.
    """
    need = side * side
    raw_length = need // 5 * 8 + 64
    total = os.path.getsize(source)
    start = (total // 4) // 8 * 8
    with open(source, "rb") as handle:
        handle.seek(start)
        window = handle.read(raw_length)
    words = len(window) // 8
    columns = [window[i::8][:words] for i in range(8)]
    # A coefficient is below 2^52, so some of its 8 bytes are padding (all zero or only 4 random bits).
    keep = [i for i in range(8) if columns[i] and sum(columns[i]) / len(columns[i]) > 64] or list(range(8))
    out = bytearray(words * len(keep))
    for k, i in enumerate(keep):
        out[k::len(keep)] = columns[i]
    data = bytes(out[:need]).ljust(need, b"\0")
    Image.frombytes("L", (side, side), data).save(destination, format="PNG")
    return {"file_bytes": total, "drawn_bytes": min(need, len(out)), "padding_bytes_skipped": 8 - len(keep)}
