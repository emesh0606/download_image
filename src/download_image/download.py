import os
import re
import tempfile
from urllib.parse import urlparse, unquote
from datetime import datetime
from pathlib import Path
import requests
from PIL import Image
import traceback
from loguru import logger

from .image_processor import ImageProcessor
from .temp_folder import TempFolder
from .image_suffix import detect_suffix


class CorruptedFileError(Exception):
    """ダウンロードしたファイルが破損している場合に送出する例外"""

    def __init__(self, file_path: Path, reason: str):
        self.file_path = file_path
        self.reason = reason
        super().__init__(f"ファイル破損を検知しました: {file_path} ({reason})")


class Download:
    def __init__(self, url: str | None = None):
        """
        Args:
            url:保存もとのURL
            save_folder: 保存先
            is_small: 一定以上なら縮小するか？
            img_format: 保存先フォーマット
        """
        # TEMPフォルダの設定
        self.save_folder: Path = Path(TempFolder().create_folder())

        # 変数の設定
        self.url: str = ""
        self.save_as: str = ""
        self.save_fullpath: str = ""

        if url:
            self._set_file_path(url)

        # is_small 縮小するか？
        self.is_small: bool = True
        self.img_format: str = "AVIF"

        self.processor = ImageProcessor()

    def _set_file_path(self, url: str) -> None:
        self.url: str = url
        self.save_as: str = self._image_filename(url) + ".jpg"
        self.save_fullpath: Path = self.save_folder / self.save_as

    def _image_filename(self, url: str) -> str:
        """URLから安全なファイル名を生成"""
        url = (url or "").strip().strip('"').strip("'")
        parsed = urlparse(url)
        frag = unquote(parsed.fragment).strip().strip('"').strip("'")

        # フラグメントが本物のURLならそちらを優先
        source = frag if frag.startswith(("http://", "https://")) else url
        name = os.path.basename(urlparse(source).path)
        name = unquote(name).split("?")[0].split("#")[0]
        stem, _ = os.path.splitext(name)

        stem = re.sub(r'[\\/:*?"<>|\s]+', "_", stem)
        stem = stem.strip("._")[:80]
        return stem or "image"

    def _extract_datetime(self, img: Image.Image) -> datetime:
        """EXIFから日時を取得。なければ現在時刻"""
        try:
            exif = img.getexif() or {}
            for tag_id in (36867, 306):  # DateTimeOriginal, DateTime
                if tag_id in exif:
                    return datetime.strptime(str(exif[tag_id]), "%Y:%m:%d %H:%M:%S")
        except Exception:
            pass
        return datetime.now()

    def set_download_config(self, img_format: str, is_small: bool = "True"):
        """
        ダウンロード設定
        Args:
            img_format:保存先のフォーマット

                JPG…JPEG、AVIF…AVIF
            is_small: 一定以上の大きさなら縮小するか？
        """
        self.img_format = img_format
        self.is_small = is_small

    def set_file_download(self, url: str, created_at: str | None = None):
        '''
        ファイルをダウンロードする（一時フォルダを使い回す新モード）
        画像をダウンロードし、一時ファイル経由で ImageProcessor に処理させる。

        '''
        # 各種設定
        self._set_file_path(url)
        # ダウンロード実行
        result = self.download_and_compress(created_at)

        return result

    def download_and_compress(self, created_at: str | None = None) -> Path | None:
        """
        画像をダウンロードし、一時ファイル経由で ImageProcessor に処理させる。
        二重エンコードを避けつつ、既存の process メソッドをそのまま利用する。
        """

        # Pathの検査
        if not self.url:
            logger.warning("保存元のURLが設定されていません")
            return None

        try:

            # ヘッダーを追加する
            parsed = urlparse(self.url)
            referer = f"{parsed.scheme}://{parsed.netloc}/"
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Referer": referer,
                "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8",
                "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
            }

            response = requests.get(self.url, headers=headers, timeout=30)
            response.raise_for_status()

            # 日時の決定（引数優先）
            dt = None
            if created_at:
                try:
                    dt = self.processor.to_exif_datetime(created_at)
                except ValueError:
                    pass

            # 一時ファイルに一旦保存
            suffix = detect_suffix(response.content)
            if suffix is None:
                raise ValueError("不正な値が渡されました")

            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
                tmp.write(response.content)
                tmp_path = Path(tmp.name)

            try:

                # EXIFから日時を取得（引数がなければ）
                if dt is None:
                    with Image.open(tmp_path) as img:
                        dt = self._extract_datetime(img)

                # ImageProcessor で処理（一時ファイル → 最終保存先）
                result_path = self.processor.process(
                    input_path=tmp_path,
                    output_path=self.save_fullpath,
                    original_dt=dt,
                    overwrite=True,
                    is_small=self.is_small,
                    format=self.img_format
                )

                if result_path and os.path.isfile(result_path):
                    # print(f"ファイルの保存完了")
                    return result_path

                return None

            finally:
                # 一時ファイルは必ず削除
                tmp_path.unlink(missing_ok=True)

        except Exception as e:
            logger.error(f"エラー: {e}")
            logger.error(traceback.print_exc())
            return None


def main():
    url = "https://pbs.twimg.com/media/HUdipwAagAADZmt.jpg"
    created_at = "2026-10-12T21:49:57.000Z"

    DL = Download(url=url)
    result = DL.download_and_compress()
    print(result)


if __name__ == "__main__":
    main()
