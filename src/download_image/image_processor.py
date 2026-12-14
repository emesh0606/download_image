from pathlib import Path
from datetime import datetime, timedelta
from dateutil.parser import parse, ParserError

import os
import math
from PIL import Image, ImageOps
import piexif
from loguru import logger

# リサイズの閾値（1200万画素）。これを超える画像のみ縮小する
MAX_PIXELS = 12_000_000


class ExifHandler:
    """EXIFデータの生成・更新を担当するクラス。

    主な責務:
    - 既存のEXIFがあれば読み込み、なければ新規作成
    - サムネイルの削除（リサイズ後の不整合防止）
    - 画像サイズ情報の更新
    - 日時情報の設定（指定された場合）
    """

    @staticmethod
    def create(
        img: Image.Image,
        width: int,
        height: int,
        dt: datetime | None = None,
    ) -> bytes | None:
        """EXIFバイナリを生成して返す。

        Args:
            img: 処理対象のPIL Imageオブジェクト（元のEXIF取得用）
            width: 保存後の画像幅
            height: 保存後の画像高さ
            dt: 設定する日時（Noneの場合は日時タグを更新しない）

        Returns:
            piexif.dump() で生成したEXIFバイナリ。失敗時はNone
        """
        try:
            # 元画像にEXIFがあれば読み込む。なければ空の構造を用意
            raw = img.info.get("exif")
            exif = piexif.load(raw) if raw else {
                "0th": {}, "Exif": {}, "GPS": {}, "1st": {}, "thumbnail": None
            }
        except Exception:
            # EXIFの解析に失敗した場合も空の構造で継続
            exif = {"0th": {}, "Exif": {}, "GPS": {},
                    "1st": {}, "thumbnail": None}

        # 埋め込みサムネイルは元サイズのまま残るため削除する
        # （リサイズ後にサイズ不一致が起きないようにするため）
        exif["thumbnail"] = None

        # 公開用の画像に位置情報を残さないため、GPS情報を空にする
        exif["GPS"] = {}

        # 向き（Orientation）を「回転なし(1)」にする。
        # 画像のピクセル自体を回転補正済みにするので、タグが残っていると
        # ビューアが二重に回転させてしまう
        exif["0th"][piexif.ImageIFD.Orientation] = 1

        # 画像サイズ情報を現在のサイズに更新
        # 0th IFD（主画像情報）とExif IFD（ピクセル次元）の両方を設定
        exif["0th"][piexif.ImageIFD.ImageWidth] = width
        exif["0th"][piexif.ImageIFD.ImageLength] = height
        exif["Exif"][piexif.ExifIFD.PixelXDimension] = width
        exif["Exif"][piexif.ExifIFD.PixelYDimension] = height

        # 日時が指定されている場合のみ、主要な日時タグを上書き
        if dt is not None:
            dt_str = dt.strftime("%Y:%m:%d %H:%M:%S")
            # DateTime: ファイル更新日時相当
            exif["0th"][piexif.ImageIFD.DateTime] = dt_str
            # DateTimeOriginal: 撮影日時
            exif["Exif"][piexif.ExifIFD.DateTimeOriginal] = dt_str
            # DateTimeDigitized: デジタル化日時
            exif["Exif"][piexif.ExifIFD.DateTimeDigitized] = dt_str

        return piexif.dump(exif)


class ImageProcessor:
    """画像のリサイズ・モード変換・JPEG保存を担当するクラス。

    主な責務:
    - 透過画像のRGB変換（白背景に合成）
    - 画素数が閾値を超える場合のリサイズ
    - EXIFの付与（ExifHandlerに委譲）
    - JPEG最適化保存
    - ファイルタイムスタンプの設定
    """

    def __init__(self, max_pixels: int = MAX_PIXELS):
        self.max_pixels = max_pixels
        self.input_path = ""
        self.size = (0, 0)

    @staticmethod
    def _ensure_dir_for(path: Path) -> Path:
        """渡されたパスに対して、必要なフォルダを無ければ作成する。

        Args:
            path: ファイルパスまたはフォルダパス

        Returns:
            作成（または既存）したフォルダのPath
        """

        # すでに実在するなら、推測せずに実体で判定する
        if path.is_dir():
            return path

        # suffix は ".avif" のような拡張子。空文字なら拡張子なしとみなす
        target_dir: Path = path.parent if path.suffix else path
        target_dir.mkdir(parents=True, exist_ok=True)
        return target_dir

    def process(
        self,
        input_path: str | Path,
        output_path: str | Path | None = None,
        original_dt: datetime | None = None,
        overwrite: bool = True,
        is_small: bool = True,
        format: str = "AVIF"

    ) -> Path | None:
        """画像を処理して保存する。

        Args:
            input_path: 入力画像のパス
            output_path: 出力先パス。Noneの場合はinput_pathを上書き（overwrite=True時）
            original_dt: EXIFとファイルタイムスタンプに設定する日時
            overwrite: output_pathがNoneのときに上書きするかどうか
            is_small: 必要以上の大きさのときに縮小するか？
            format: フォーマットを指定する

        Returns:
            保存後のパス。処理対象外または失敗時はNoneまたは元のパス
        """
        input_path = Path(input_path)

        if not input_path.is_file():
            return None

        # 出力先の決定
        if output_path is None:
            if not overwrite:
                # 上書き禁止かつ出力先未指定の場合は何もしない
                return input_path
            output_path = input_path
        else:
            output_path = Path(output_path)

        # フォルダを作成する
        self._ensure_dir_for(output_path)

        # 処理対象の拡張子チェック（画像以外はそのまま返す）
        suffix = input_path.suffix.lower()
        if suffix not in {'.jpg', '.jpeg', '.png', '.webp'}:
            return str(input_path)

        try:
            with Image.open(input_path) as img:

                # スマホの縦写真はEXIFの向きタグで回転を表現していることが多い。
                # ここでピクセルを実際に回転させ、w と h が正しい向きになるようにする
                img = ImageOps.exif_transpose(img)

                # 保存に向けてモードをRGBに統一
                # 透過画像（RGBA/LA）は白背景に合成してから変換
                if img.mode in ("RGBA", "LA"):
                    background = Image.new("RGB", img.size, (255, 255, 255))
                    background.paste(img, mask=img.split()[-1])
                    img = background
                elif img.mode != "RGB":
                    img = img.convert("RGB")

                # 画素数が閾値を超えている場合のみリサイズ
                w, h = img.size
                if is_small and (w * h > self.max_pixels):
                    # 面積比から縮小率を計算し、アスペクト比を維持
                    scale = math.sqrt(self.max_pixels / (w * h))
                    w = max(1, int(w * scale))
                    h = max(1, int(h * scale))
                    # BICUBICで縮小
                    img = img.resize((w, h), Image.Resampling.BICUBIC)

                # サイズ情報と日時を反映したバイナリを取得
                exif_bytes = ExifHandler.create(img, w, h, original_dt)

                # 保存
                fmt = format.upper()
                if fmt == "AVIF":
                    save_path = Path(output_path).with_suffix(".avif")
                    save_kwargs = {
                        "format": "AVIF",
                        "quality": 70,
                        "subsampling": "4:2:0",
                        "autotiling": True,
                        "speed": 8,
                    }
                    if exif_bytes:
                        save_kwargs["exif"] = exif_bytes
                elif fmt == "JPG" or fmt == "JPEG":
                    save_path = output_path
                    save_kwargs = {
                        "format": "JPEG",
                        "quality": 85,
                        "subsampling": 2,
                        "optimize": True,
                        "progressive": True
                    }
                else:
                    logger.warning("未知のファイル形式が指定されています")
                    return None

                if exif_bytes:
                    save_kwargs["exif"] = exif_bytes

                img.save(save_path, **save_kwargs)
                self.size = (w, h)

            # ファイルの更新日時を指定日時に合わせる
            # （OSレベルのタイムスタンプ。EXIFとは別）
            if original_dt is not None:
                ts = original_dt.timestamp()
                os.utime(save_path, (ts, ts))

            self.input_path = input_path

            return str(save_path)

        except Exception as e:
            logger.error(f"画像処理エラー ({input_path}): {e}")
            return None

    def file_delete(self):
        '''ファイルを削除する'''
        if os.path.isfile(self.input_path):
            os.remove(self.input_path)
        self.input_path = ""

    def to_exif_datetime(self, dt_input: str) -> datetime:
        """
        ISO形式であれば9時間を加算する。
        時刻としてパースできない場合は現時刻を返す

        Args:
            dt_input : 日時の文字列
        Returns:
            時刻型（変換失敗時は現時刻）
        """
        if not dt_input:
            return str(dt_input)

        s = str(dt_input).strip()

        try:
            # ISO形式か判定
            is_iso = (
                "T" in s and
                (s.endswith("Z") or "+" in s[-6:] or "-" in s[-6:])
            )

            # 日時としてパース
            dt = parse(s)

            # ISO形式の場合は9時間加算
            if is_iso:
                dt = dt + timedelta(hours=9)
                return dt

            return dt

        except (ParserError, ValueError, TypeError):
            # 正しい時刻型としてパースできなかった場合の処理
            return datetime.now()


def main():
    time = "2026-10-12T0:00:00.000Z"
    processor = ImageProcessor()
    dt = processor.to_exif_datetime(time)
    dt_str = dt.strftime("%Y:%m:%d %H:%M:%S")

    print(dt_str)

    # 例: 既存の画像を処理
    result = processor.process(
        input_path="downloads/sample.mp4",
        original_dt=dt,
        overwrite=True,
    )
    print(f"処理結果: {result}")


if __name__ == "__main__":
    main()
