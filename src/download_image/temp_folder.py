# from tinydb import TinyDB
from pathlib import Path
from KEY_VALUE import KVStore
import tempfile
import shutil
import time


class TempFolder:
    '''テンポラリーフォルダを管理するクラス'''

    def __init__(self) -> None:
        FILE_NAME = "download_image_temp_files.db"
        self.db_path = Path(tempfile.gettempdir()) / FILE_NAME
        self.db_kvs = KVStore(str(self.db_path))

    def create_folder(self) -> str:
        """一時フォルダを作って、そのパスをTinyDBに記録する"""
        path = tempfile.mkdtemp(prefix="download_image_")
        now_int = int(time.time())

        self.db_kvs.set(key=str(path), value=now_int)
        return path

    def delete_all(self) -> None:
        """記録されている一時フォルダを全部削除する"""

        try:
            for item in self.db_kvs.get_all_query():
                p = Path(item)
                if p.exists():
                    shutil.rmtree(p, ignore_errors=True)

        finally:
            # 必ず閉じる
            self.db_kvs.close()

    def close(self) -> None:
        """DBを閉じてファイルを消す"""

        # 閉じるおまじない
        self.db_kvs.close()
        del self.db_kvs

        # DBを削除する
        self.db_path.unlink(missing_ok=True)


def main():
    """使い方の例"""
    tmp = TempFolder()

    folder1 = tmp.create_folder()
    folder2 = tmp.create_folder()
    # print(folder1)

    # 使い終わったら全部消す
    tmp.delete_all()
    tmp.close()


if __name__ == "__main__":
    main()
