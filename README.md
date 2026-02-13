# bd_tools

從 Blu-ray MKV 檔案擷取音訊並轉換為帶 metadata 的 ALAC 音軌。

## mkv_to_alac_converter.py

從 MKV 檔案中擷取音訊流，依章節分割並轉換為 ALAC（`.m4a`）音軌。

### 使用方式

```bash
python mkv_to_alac_converter.py -i input.mkv -o output_dir \
    --artist "Artist" --album "Album"
```

支援多個輸入檔案，track number 會自動接續：

```bash
python mkv_to_alac_converter.py -i disc1.mkv disc2.mkv -o output_dir
```

### 參數

| 參數 | 說明 | 預設值 |
|---|---|---|
| `-i`, `--input` | 輸入 MKV 檔案（可多個） | **必填** |
| `-o`, `--output-dir` | 輸出目錄 | **必填** |
| `--audio-stream` | 音訊 stream 編號 | `1` |
| `--artist` | 演出者 | `artist` |
| `--album-artist` | 專輯演出者 | 同 `--artist` |
| `--album` | 專輯名稱 | `album` |
| `--offset` | Track number 起始偏移量 | `0` |
| `--audio-format` | 音訊格式：`auto`、`44.1k-16bit`、`48k-24bit` | `auto` |

### 需求

- `ffmpeg`、`ffprobe`

---

## add_metadata.py

讀取 TOML 設定檔，將 metadata（專輯、演出者、曲目名稱等）寫入 ALAC 音檔。

### 使用方式

```bash
# 預覽最終的 track list
python add_metadata.py -i output_dir -m metadata.toml --dry-run

# 實際執行
python add_metadata.py -i output_dir -m metadata.toml
```

### 參數

| 參數 | 說明 |
|---|---|
| `-i`, `--input-dir` | 包含 `.m4a` 檔案的目錄（**必填**） |
| `-m`, `--metadata` | TOML metadata 檔案路徑（**必填**） |
| `--dry-run` | 僅預覽，不實際處理 |

### TOML 格式範例

```toml
album = "Album Name"
artist = "Artist"
album_artist = "Artist"
year = 2024
genre = "Genre"
cover = "cover.jpg"
tracks = [
    "Track 1",
    "<squash>",   # 合併到上一首
    "Track 2",
    "<drop>",     # 丟棄此音檔
]
```

- `<squash>`：將對應音檔合併到前一首歌
- `<drop>`：丟棄該音檔

### 需求

- `ffmpeg`
- Python 3.11+（內建 `tomllib`），或安裝 `tomli`
