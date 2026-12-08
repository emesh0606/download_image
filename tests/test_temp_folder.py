"""temp_folder.TempFolder のテスト。

TempFolder は「作った一時フォルダのパスを KVStore に記録しておき、
delete_all で記録済みのフォルダをまとめて削除する」クラス。
(KEY_VALUE が未インストールの場合は conftest.py の代替が使われる)
"""
from pathlib import Path

import download_image.temp_folder as tf


def test_create_and_delete_all(tmp_path, monkeypatch):
    # 記録用DBファイルの置き場(tempfile.gettempdir)をテスト専用の
    # 一時ディレクトリに差し替え、実際の /tmp を汚さないようにする
    monkeypatch.setattr(tf.tempfile, "gettempdir", lambda: str(tmp_path))

    t = tf.TempFolder()
    f1 = Path(t.create_folder())
    f2 = Path(t.create_folder())

    # 作成したフォルダが実在し、決められた接頭辞で始まっている
    assert f1.is_dir() and f2.is_dir()
    assert f1.name.startswith("download_image_")

    # delete_all で記録済みのフォルダが全部消える
    t.delete_all()
    assert not f1.exists() and not f2.exists()
