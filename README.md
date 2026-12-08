# download-image

画像のURLからダウンロードし、保存前に次の処理をして保存するPythonライブラリです。

- 画素数が1200万を超える場合だけ縮小（アスペクト比を維持）
- スマホ写真の向き（EXIF Orientation）をピクセルに反映
- EXIFの整理（GPS削除・サムネイル削除・サイズ更新・撮影日時の設定）
- 透過画像は白背景に合成
- AVIF または JPEG に変換して保存
- ファイルの更新日時を撮影日時に合わせる

## インストール

```bash
pip install git+https://github.com/<あなたのユーザー名>/download_image.git
# 開発時
pip install -e ".[test]"
```

Python 3.10 以上が必要です。自作ライブラリ
[KEY_VALUE](https://github.com/emesh0606/KEY_VALUE)（`master` ブランチ）も
自動でインストールされます。AVIF で保存するには、AVIF 対応の Pillow（11.3 以降）が必要です。

## クイックスタート

```python
import shutil
from download_image import Download

dl = Download()
dl.set_download_config(img_format="AVIF", is_small=True)

# created_at を渡すと、その日時が EXIF とファイルの更新日時に入る
path = dl.set_file_download(
    "https://example.com/photo.jpg",
    created_at="2026-10-12T21:49:57.000Z",
)

if path is None:
    print("ダウンロードまたは変換に失敗しました")
else:
    # 保存先は一時フォルダなので、必要な場所へ移動する
    shutil.move(path, "photo.avif")
```

> **ポイント**
> - 保存先は自動で作られる**一時フォルダ**です。戻り値のパスのファイルを、使いたい場所に移動かコピーしてください。
> - 失敗したとき（通信エラー、壊れた画像など）は例外ではなく `None` が返り、ログに理由が出ます。
> - 保存後の拡張子は形式で決まります（AVIF → `.avif`、JPEG → `.jpg`）。

## 主なクラスと関数

### `Download` — ダウンロードして変換する

| メソッド | 説明 |
| --- | --- |
| `Download(url=None)` | 一時フォルダを作って初期化します。 |
| `set_download_config(img_format, is_small=True)` | 保存形式（`"AVIF"` / `"JPG"`）と、大きい画像を縮小するかを設定します。初期値は AVIF・縮小あり。 |
| `set_file_download(url, created_at=None)` | URL を設定してダウンロード・変換し、保存先のパス（`str`）を返します。失敗時は `None`。 |
| `download_and_compress(created_at=None)` | URL 設定済みの状態でダウンロード・変換します。`Download(url=...)` で作った場合はこちらを使います。 |

`created_at` は日時の文字列です。

- `2026-10-12T21:49:57.000Z` のような ISO 形式は、日本時間にするため **9時間加算**されます。
- それ以外の形式（`2026-10-12 08:30:00` など）は、時刻をずらさずそのまま使います。
- 日時として読めない場合は現在時刻になります。
- 省略した場合は、画像のEXIFにある撮影日時を使い、なければ現在時刻になります。

### `ImageProcessor` — ローカルの画像を変換する

ダウンロードせず、手元のファイルだけ変換したいときに使います。

```python
from datetime import datetime
from download_image import ImageProcessor

p = ImageProcessor()                      # 縮小の閾値は 12,000,000 画素
# p = ImageProcessor(max_pixels=4_000_000)  # 閾値を変える場合

result = p.process(
    "input.png",
    output_path="output.jpg",
    original_dt=datetime(2026, 10, 12, 21, 49, 57),
    is_small=True,
    format="JPG",        # "AVIF" か "JPG"
)
print(result)            # 保存先のパス。失敗時は None
print(p.size)            # 保存後の (幅, 高さ)

p.file_delete()          # 変換元の入力ファイルを削除する
```

`process()` の動作:

- 対象は `.jpg` `.jpeg` `.png` `.webp` です。それ以外の拡張子はそのまま返ります。
- 入力ファイルがなければ `None` です。
- `output_path=None` かつ `overwrite=True` なら、入力ファイルの場所に保存します。AVIF の場合は拡張子が `.avif` に変わります。
- `output_path=None` かつ `overwrite=False` なら、何もせず入力パスを返します。
- `format="AVIF"` のときは、`output_path` の拡張子に関わらず `.avif` で保存されます。
- 対応していない形式を指定すると `None` が返ります。

### `ExifHandler.create(img, width, height, dt=None)`

保存用のEXIFバイナリを作ります（`ImageProcessor` が内部で使っています）。
元のEXIFを引き継ぎつつ、次の変更をします。

- GPS情報を削除
- 埋め込みサムネイルを削除
- 向きを「回転なし」にする
- サイズ情報を `width` × `height` に更新
- `dt` があれば、撮影日時などを書き換える

### `detect_suffix(data)` — 中身から拡張子を判定する

```python
from download_image import detect_suffix

detect_suffix(response.content)   # ".jpg" / ".png" / ".webp" / ".mp4" など
```

画像は Pillow で判定し、mp4 / mov はヘッダで判定します。空のデータや壊れたデータは `None` を返します。

### `TempFolder` — 一時フォルダの管理

`Download` が内部で使います。作った一時フォルダのパスをシステムの一時ディレクトリ内のDBに記録し、あとでまとめて削除できます。

```python
from download_image import TempFolder

tmp = TempFolder()
folder = tmp.create_folder()   # 一時フォルダを作ってパスを返す
tmp.delete_all()               # 記録済みのフォルダを全部削除する
tmp.close()                    # 記録用DBを閉じてファイルも消す
```

`Download` で作られた一時フォルダが溜まったら、終了時に `TempFolder().delete_all()` で
片付けられます（記録用DBが共通のため、別のインスタンスからでも削除できます）。

## テスト

```bash
pip install -e ".[test]"
pytest
```

ネットワークアクセスは不要です（HTTP は差し替え、`KEY_VALUE` 未インストール時は
`tests/conftest.py` のインメモリ代替を使用）。AVIF のテストは、Pillow が AVIF 非対応なら自動でスキップされます。

## ライセンス

MIT License
