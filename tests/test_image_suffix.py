"""image_suffix.detect_suffix のテスト。

detect_suffix は「ファイルの中身(バイト列)」から拡張子を判定する関数。
- 動画(mp4/mov)は先頭のヘッダ(ftyp)を見て判定
- 画像は Pillow にフォーマットを判定させる
- 空・壊れたデータは None を返す
"""
import io

from PIL import Image

from download_image.image_suffix import detect_suffix


def _img_bytes(fmt: str) -> bytes:
    """テスト用に、8x8の赤い画像を指定フォーマットのバイト列にして返す。"""
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, format=fmt)
    return buf.getvalue()


def test_empty_returns_none():
    # 中身が空なら判定できないので None
    assert detect_suffix(b"") is None


def test_garbage_returns_none():
    # 画像でも動画でもないデータ(=壊れたファイル相当)は None
    assert detect_suffix(b"not an image at all") is None


def test_jpeg_png_webp():
    # 実際に画像を作って、中身から正しい拡張子が返ることを確認する。
    # JPEG は ".jpeg" ではなく ".jpg" に正規化される
    assert detect_suffix(_img_bytes("JPEG")) == ".jpg"
    assert detect_suffix(_img_bytes("PNG")) == ".png"
    assert detect_suffix(_img_bytes("WEBP")) == ".webp"


def test_mp4_and_mov_headers():
    # 動画は Pillow では開けないので、先頭 4〜12 バイト目の
    # 「ftyp + ブランド名」だけを並べた最小のダミーで判定を確認する。
    #   mp42 -> mp4 / "qt  "(qt + 空白2つ) -> QuickTime(mov)
    mp4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 16
    mov = b"\x00\x00\x00\x14ftypqt  " + b"\x00" * 16
    assert detect_suffix(mp4) == ".mp4"
    assert detect_suffix(mov) == ".mov"
