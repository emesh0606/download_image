"""image_processor (ExifHandler / ImageProcessor) のテスト。

画像はテスト中に Pillow で生成するので、外部のファイルは不要。
tmp_path は pytest が用意するテスト専用の一時ディレクトリ。
"""
from datetime import datetime

import pytest
from PIL import Image, features

# piexif / loguru が入っていない環境ではこのファイル全体をスキップする
pytest.importorskip("piexif")
pytest.importorskip("loguru")

import piexif  # noqa: E402

from download_image.image_processor import ExifHandler, ImageProcessor  # noqa: E402


@pytest.fixture
def proc():
    """既定設定(1200万画素で縮小)の ImageProcessor。"""
    return ImageProcessor()


def _make(path, size=(40, 20), mode="RGB", color="blue"):
    """単色の画像を作って保存し、そのパスを返すヘルパー。"""
    Image.new(mode, size, color).save(path)
    return path


# ---- to_exif_datetime: 日時文字列 -> datetime の変換 ----
def test_iso_adds_9_hours(proc):
    # ISO形式(末尾Z=UTC)は日本時間にするため +9時間される
    assert proc.to_exif_datetime(
        "2026-10-12T00:00:00.000Z") == datetime(2026, 10, 12, 9, 0)


def test_non_iso_unchanged(proc):
    # ISO形式でない文字列は、時刻をずらさずそのままパースされる
    assert proc.to_exif_datetime(
        "2026-10-12 08:30:00") == datetime(2026, 10, 12, 8, 30)


def test_unparsable_returns_now(proc):
    # 日時として読めない文字列は「現在時刻」にフォールバックする
    before = datetime.now()
    assert proc.to_exif_datetime("not a date") >= before


# ---- ExifHandler: EXIFバイナリの生成 ----
def test_exif_create_sets_size_date_and_clears_gps():
    img = Image.new("RGB", (10, 10))
    dt = datetime(2026, 1, 2, 3, 4, 5)

    # 生成したバイナリを piexif で読み戻して中身を確認する
    exif = piexif.load(ExifHandler.create(img, 100, 50, dt))

    # 向きは「回転なし(1)」(ピクセル側を回転済みにするため)
    assert exif["0th"][piexif.ImageIFD.Orientation] == 1
    # 画像サイズは、元画像(10x10)ではなく引数で渡した 100x50 になる
    assert exif["Exif"][piexif.ExifIFD.PixelXDimension] == 100
    assert exif["Exif"][piexif.ExifIFD.PixelYDimension] == 50
    # 撮影日時が指定の値で書き込まれる
    assert exif["Exif"][piexif.ExifIFD.DateTimeOriginal] == b"2026:01:02 03:04:05"
    # 位置情報(GPS)は公開用なので空にされる
    assert exif["GPS"] == {}


# ---- process: 画像の変換・保存 ----
def test_missing_file_returns_none(proc, tmp_path):
    # 入力ファイルが存在しなければ None
    assert proc.process(tmp_path / "nope.jpg") is None


def test_non_image_extension_passthrough(proc, tmp_path):
    # 対象外の拡張子(動画など)は処理せず、元のパスを文字列で返す
    f = tmp_path / "a.mp4"
    f.write_bytes(b"x")
    assert proc.process(f) == str(f)


def test_no_overwrite_without_output_returns_input(proc, tmp_path):
    # 出力先なし + overwrite=False は「上書き禁止」なので、何もせず入力パスを返す
    f = _make(tmp_path / "a.png")
    assert proc.process(f, overwrite=False) == f


def test_jpeg_output_and_timestamp(proc, tmp_path):
    src = _make(tmp_path / "in.png")
    out = tmp_path / "out.jpg"
    dt = datetime(2026, 5, 6, 7, 8, 9)

    result = proc.process(src, output_path=out, original_dt=dt, format="JPG")

    # 指定した出力先に、JPEGとして(サイズ変更なしで)保存される
    assert result == str(out)
    with Image.open(out) as im:
        assert im.format == "JPEG" and im.size == (40, 20)
    # ファイルの更新日時が指定日時に設定される(秒未満の誤差は許容)
    assert out.stat().st_mtime == pytest.approx(dt.timestamp(), abs=1)


def test_resize_over_threshold_keeps_aspect(tmp_path):
    # 上限を100画素にして、200x100(=2万画素)の画像を縮小させる
    p = ImageProcessor(max_pixels=100)
    src = _make(tmp_path / "big.png", size=(200, 100))
    out = tmp_path / "o.jpg"
    assert p.process(src, output_path=out, format="JPG")

    w, h = p.size
    # 上限以下まで縮み、縦横比(2:1)がほぼ保たれている(整数丸めの誤差は許容)
    assert w * h <= 100
    assert abs(w / h - 2) < 0.3


def test_is_small_false_skips_resize(tmp_path):
    # is_small=False なら、上限を超えていても縮小しない
    p = ImageProcessor(max_pixels=100)
    src = _make(tmp_path / "big.png", size=(200, 100))
    p.process(src, output_path=tmp_path / "o.jpg",
              is_small=False, format="JPG")
    assert p.size == (200, 100)


def test_rgba_composited_on_white(proc, tmp_path):
    # 完全に透明な画像(JPEGは透過を持てない)
    src = tmp_path / "t.png"
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(src)
    out = tmp_path / "o.jpg"
    proc.process(src, output_path=out, format="JPG")

    # 透明部分は黒ではなく白背景で合成される(JPEG圧縮の誤差を考え 240 超で判定)
    with Image.open(out) as im:
        r, g, b = im.getpixel((5, 5))
        assert min(r, g, b) > 240


def test_unknown_format_returns_none(proc, tmp_path):
    # 未対応の保存形式(AVIF/JPG以外)を指定したら None
    src = _make(tmp_path / "a.png")
    assert proc.process(src, output_path=tmp_path /
                        "o.x", format="BMP") is None


@pytest.mark.skipif(not features.check("avif"), reason="Pillow without AVIF")
def test_avif_output_suffix(proc, tmp_path):
    # AVIF指定なら、出力先が ".jpg" でも拡張子が ".avif" に直されて保存される。
    # (使っている Pillow が AVIF 非対応の場合はスキップ)
    src = _make(tmp_path / "a.png")
    result = proc.process(src, output_path=tmp_path / "o.jpg", format="AVIF")
    assert result.endswith(".avif")


def test_file_delete(proc, tmp_path):
    # process した入力ファイルを file_delete で削除できる
    # (変換後に元ファイルを消す用途)
    src = _make(tmp_path / "a.png")
    proc.process(src, output_path=tmp_path / "o.jpg", format="JPG")
    proc.file_delete()
    assert not src.exists()


def test_make_folder(proc, tmp_path):
    from pathlib import Path
    import uuid
    import tempfile

    # 完全に透明な画像(JPEGは透過を持てない)
    src = tmp_path / "t.png"
    u = uuid.uuid4()
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(src)

    # テスト用フォルダを作る
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir) / u.hex
        out = tmp_path / "o.jpg"

        # 作るかどうかをテスト
        proc.process(src, output_path=out, format="JPG")
        assert out.is_file()


def test_make_folder2(proc, tmp_path):

    # 完全に透明な画像(JPEGは透過を持てない)
    src = tmp_path / "t.png"
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(src)

    # 作るかどうかをテスト
    proc.process(src, format="JPG")
    assert src.is_file()
