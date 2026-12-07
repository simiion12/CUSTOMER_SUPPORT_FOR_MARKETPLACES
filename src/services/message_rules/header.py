import io

from PIL import Image, ImageOps

from src.core.exceptions import InvalidUploadError

MAX_HEADER_BYTES = 1_000_000


def encode_header(data: bytes) -> bytes:
    """Rebuilt from pixels as a plain JPEG, so nothing but the picture survives from the upload."""
    if len(data) > MAX_HEADER_BYTES:
        raise InvalidUploadError("image is larger than 1 MB")
    try:
        image = Image.open(io.BytesIO(data), formats=["JPEG", "PNG"])
        if image.width * image.height > 25_000_000:
            raise InvalidUploadError("image has more than 25 megapixels")
        image = ImageOps.exif_transpose(image).convert("RGBA")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise InvalidUploadError("not a readable JPEG or PNG image") from exc
    if image.width < 300:
        raise InvalidUploadError("image is narrower than 300 px")
    image.thumbnail((1920, image.height))
    flat = Image.new("RGB", image.size, "white")
    flat.paste(image, mask=image.getchannel("A"))
    out = io.BytesIO()
    flat.save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue()
