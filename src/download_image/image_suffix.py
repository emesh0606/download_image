import io
from PIL import Image, UnidentifiedImageError

FORMAT_TO_SUFFIX = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "GIF": ".gif",
    "WEBP": ".webp",
    "BMP": ".bmp",
    "TIFF": ".tiff",
    "ICO": ".ico",
    "AVIF": ".avif",
    "HEIF": ".heic",
}


def detect_suffix(data: bytes) -> str | None:
    """動画はヘッダで確認し、画像は Pillow でフォーマットを判定して拡張子を返す
    Returns:
        もし、ファイルが壊れている場合にはNoneを返す

    """
    if not data:
        return None

    # 1. 動画（ISO Base Media）は Pillow 非対応なので先に判定
    video_brands = {b"isom", b"iso2", b"mp41", b"mp42", b"avc1"}
    if len(data) >= 12 and data[4:8] == b"ftyp":
        if data[8:12] in video_brands:
            return ".mp4"
        if data[8:12] == b"qt  ":
            return ".mov"

    # 2. 画像は Pillow に判定させる
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.verify()  # 破損チェック（必要に応じて）

        with Image.open(io.BytesIO(data)) as img:
            if img.format in FORMAT_TO_SUFFIX:
                return FORMAT_TO_SUFFIX[img.format]
            if img.format:
                return f".{img.format.lower()}"
    except UnidentifiedImageError:
        pass

    return None
