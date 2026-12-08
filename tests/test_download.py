"""download.Download のテスト。

実際のネットワークには接続しない。requests.get を差し替えて
「ダウンロードできた/壊れたデータが返ってきた」状況を再現する。
"""
import io

import pytest
from PIL import Image

# piexif / loguru が入っていない環境ではこのファイル全体をスキップする
pytest.importorskip("piexif")
pytest.importorskip("loguru")

import download_image.download as dlmod  # noqa: E402
from download_image.download import Download  # noqa: E402


class _Resp:
    """requests.get の戻り値の代役。content と raise_for_status だけ持つ。"""

    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        # 正常応答(HTTP 200 相当)として何もしない
        pass


def _png():
    """30x30 の緑のPNG画像のバイト列を返す(ダウンロードされた画像の代役)。"""
    buf = io.BytesIO()
    Image.new("RGB", (30, 30), "green").save(buf, format="PNG")
    return buf.getvalue()


@pytest.mark.parametrize("url,expected", [
    # クエリ文字列(?x=1)と拡張子は取り除かれ、ファイル名部分だけが残る
    ("https://example.com/a/b/photo.jpg?x=1", "photo"),
    # パスにファイル名がない場合は既定の "image"
    ("https://example.com/", "image"),
    # 空白や * などファイル名に使えない文字は "_" に置き換わる
    ("https://example.com/my pic*.png", "my_pic"),
])
def test_image_filename(url, expected):
    assert Download()._image_filename(url) == expected


def test_no_url_returns_none():
    # URL を設定せずにダウンロードを実行したら、何もせず None
    assert Download().download_and_compress() is None


def test_download_jpeg(monkeypatch):
    # ネットワークの代わりに、PNG画像を返すダミーを使う
    monkeypatch.setattr(dlmod.requests, "get", lambda *a, **k: _Resp(_png()))

    d = Download(url="https://example.com/x.png")
    d.set_download_config("JPG", True)  # 保存形式は JPEG、縮小は有効
    out = d.download_and_compress("2026-10-12T21:49:57.000Z")

    # PNG をダウンロードしても、JPEG として保存される
    assert out and out.endswith(".jpg")
    with Image.open(out) as im:
        assert im.format == "JPEG"


def test_corrupt_download_returns_none(monkeypatch):
    # 画像として読めないデータが返ってきた場合は、例外を外に出さず None
    monkeypatch.setattr(dlmod.requests, "get", lambda *a, **k: _Resp(b"garbage"))
    assert Download(url="https://example.com/x.png").download_and_compress() is None
