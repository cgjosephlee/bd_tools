import argparse
import glob
import os
import shutil
import subprocess
import sys
import tempfile

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib


def parse_args():
    parser = argparse.ArgumentParser(
        description="Add metadata to ALAC audio files using a TOML config."
    )
    parser.add_argument(
        "--input-dir",
        "-i",
        required=True,
        help="Input directory containing ALAC (.m4a) files",
    )
    parser.add_argument(
        "--metadata",
        "-m",
        required=True,
        help="Path to the TOML metadata file",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview the final track list without processing",
    )
    return parser.parse_args()


def check_dependencies():
    """檢查 ffmpeg 指令是否存在。"""
    print("正在檢查必要的工具 (ffmpeg)...")
    if not shutil.which("ffmpeg"):
        print(
            "錯誤：找不到 'ffmpeg'。請確保已安裝並在系統 PATH 中。",
            file=sys.stderr,
        )
        sys.exit(1)
    print("工具檢查完畢。")


def find_alac_files(input_dir):
    """搜尋目錄中所有 .m4a 檔案，依檔名排序後回傳。"""
    pattern = os.path.join(input_dir, "*.m4a")
    files = sorted(glob.glob(pattern))
    if not files:
        print(f"錯誤：在 '{input_dir}' 中找不到任何 .m4a 檔案。", file=sys.stderr)
        sys.exit(1)
    print(f"找到 {len(files)} 個 .m4a 檔案。")
    for f in files:
        print(f"  - {os.path.basename(f)}")
    return files


def load_metadata(toml_path):
    """從 TOML 檔案讀取 metadata。"""
    if not os.path.exists(toml_path):
        print(f"錯誤：TOML 檔案不存在: {toml_path}", file=sys.stderr)
        sys.exit(1)

    with open(toml_path, "rb") as f:
        metadata = tomllib.load(f)

    required_keys = ["album", "artist", "tracks"]
    for key in required_keys:
        if key not in metadata:
            print(f"錯誤：TOML 檔案缺少必要欄位: '{key}'", file=sys.stderr)
            sys.exit(1)

    print("\n已讀取 metadata:")
    print(f"  Album        : {metadata['album']}")
    print(f"  Artist       : {metadata['artist']}")
    print(f"  Album Artist : {metadata.get('album_artist', metadata['artist'])}")
    if "year" in metadata:
        print(f"  Year         : {metadata['year']}")
    if "genre" in metadata:
        print(f"  Genre        : {metadata['genre']}")
    print(f"  Tracks       : {len(metadata['tracks'])} 首")

    return metadata


def validate_track_count(audio_files, tracks):
    """確認音檔數量與 track titles 數量一致。"""
    if len(audio_files) != len(tracks):
        print(
            f"錯誤：音檔數量 ({len(audio_files)}) 與 TOML 中的 track 數量 ({len(tracks)}) 不一致。",
            file=sys.stderr,
        )
        sys.exit(1)
    print(f"\n✅ 音檔數量與 track 數量一致 ({len(audio_files)} 首)。")


def resolve_tracks(tracks, audio_files):
    """解析 track list 中的 <squash>/<drop> 指令。

    回傳 list of (title, [audio_file, ...])，表示最終的輸出音軌。
    <squash> 會將該音檔合併到上一首歌，<drop> 則丟棄。
    """
    resolved = []  # list of (title, [file1, file2, ...])

    for i, (title, audio_file) in enumerate(zip(tracks, audio_files)):
        if title == "<drop>":
            continue
        elif title == "<squash>":
            if not resolved:
                print(
                    f"錯誤：第 {i + 1} 軌為 <squash> 但前面沒有可合併的歌曲。",
                    file=sys.stderr,
                )
                sys.exit(1)
            resolved[-1][1].append(audio_file)
        else:
            resolved.append((title, [audio_file]))

    return resolved


def print_dry_run(resolved):
    """預覽最終的 track list。"""
    total = len(resolved)
    print(f"\n預覽結果 ({total} tracks):")
    for i, (title, files) in enumerate(resolved):
        track_num = i + 1
        files_str = " + ".join(os.path.basename(f) for f in files)
        concat_marker = " [concat]" if len(files) > 1 else ""
        print(
            f"  Track {track_num:02d}/{total:02d}: {title}  "
            f"← [{files_str}]{concat_marker}"
        )


def concat_audio_files(audio_files, output_file, tmpdir):
    """使用 ffmpeg concat demuxer 合併多個音檔（-c copy 不重新編碼）。

    若只有一個檔案則直接回傳原始路徑，不進行合併。
    """
    if len(audio_files) == 1:
        return audio_files[0]

    list_path = os.path.join(tmpdir, "concat_list.txt")
    with open(list_path, "w", encoding="utf-8") as f:
        for af in audio_files:
            f.write(f"file '{os.path.abspath(af)}'\n")

    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        list_path,
        "-c",
        "copy",
        "-y",
        output_file,
    ]
    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError as e:
        print(f"錯誤：合併音檔時 ffmpeg 失敗: {e}", file=sys.stderr)
        sys.exit(1)

    return output_file


def write_metadata_file(metadata, title, track_num, total_tracks, tmpdir):
    """將單一音軌的 metadata 寫入 ffmetadata 格式的檔案。"""
    meta_path = os.path.join(tmpdir, f"meta_{track_num:02d}.txt")
    album_artist = metadata.get("album_artist", metadata["artist"])

    with open(meta_path, "w", encoding="utf-8") as f:
        f.write(";FFMETADATA1\n")
        f.write(f"artist={metadata['artist']}\n")
        f.write(f"album_artist={album_artist}\n")
        f.write(f"album={metadata['album']}\n")
        f.write(f"title={title}\n")
        f.write(f"track={track_num}/{total_tracks}\n")
        if "year" in metadata:
            f.write(f"date={metadata['year']}\n")
        if "genre" in metadata:
            f.write(f"genre={metadata['genre']}\n")

    return meta_path


def apply_metadata(audio_file, meta_path, output_file):
    """使用 ffmpeg -map_metadata 將 metadata 加到音檔，不重新編碼。"""
    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        audio_file,
        "-i",
        meta_path,
        "-map_metadata",
        "1",
        "-map",
        "0:a",
        "-c",
        "copy",
        "-y",
        output_file,
    ]
    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError as e:
        print(f"錯誤：處理 '{audio_file}' 時 ffmpeg 失敗: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    args = parse_args()
    input_dir = args.input_dir
    toml_path = args.metadata
    dry_run = args.dry_run

    check_dependencies()

    # 搜尋 ALAC 檔案
    audio_files = find_alac_files(input_dir)

    # 讀取 metadata
    metadata = load_metadata(toml_path)
    tracks = metadata["tracks"]

    # 驗證數量
    validate_track_count(audio_files, tracks)

    # 解析 <squash>/<drop> 指令
    resolved = resolve_tracks(tracks, audio_files)

    if not resolved:
        print("錯誤：解析後沒有任何有效的音軌。", file=sys.stderr)
        sys.exit(1)

    # Dry-run 模式
    if dry_run:
        print_dry_run(resolved)
        return

    total_tracks = len(resolved)

    # 使用暫存目錄存放 metadata 檔案和輸出檔案
    with tempfile.TemporaryDirectory() as tmpdir:
        output_files = []

        print("\n正在處理音軌...")
        for i, (title, source_files) in enumerate(resolved):
            track_num = i + 1
            track_fmt = f"{track_num:02d}"

            # 若有多個來源檔案，先合併
            if len(source_files) > 1:
                concat_output = os.path.join(tmpdir, f"concat_{track_fmt}.m4a")
                source_names = ", ".join(os.path.basename(f) for f in source_files)
                print(f"  🔗 合併 {len(source_files)} 個檔案: {source_names}")
                audio_input = concat_audio_files(source_files, concat_output, tmpdir)
            else:
                audio_input = source_files[0]

            meta_path = write_metadata_file(
                metadata, title, track_num, total_tracks, tmpdir
            )
            output_filename = f"{track_fmt} {title}.m4a"
            output_file = os.path.join(tmpdir, output_filename)

            print(f"  -> 音軌 {track_fmt}/{total_tracks:02d}: '{title}'")
            apply_metadata(audio_input, meta_path, output_file)
            output_files.append((output_file, output_filename))

        # 全部成功後，刪除原始檔案
        print("\n正在刪除原始檔案...")
        for audio_file in audio_files:
            os.remove(audio_file)
            print(f"  已刪除: {os.path.basename(audio_file)}")

        # 將輸出檔案搬到原始目錄
        print("\n正在搬移輸出檔案...")
        for output_file, output_filename in output_files:
            dest = os.path.join(input_dir, output_filename)
            shutil.move(output_file, dest)
            print(f"  -> {output_filename}")

    print("\n✅ 所有音軌 metadata 皆已處理完畢！")
    print(f"檔案儲存於 '{input_dir}' 資料夾中。")


if __name__ == "__main__":
    main()
