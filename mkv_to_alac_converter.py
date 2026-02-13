import argparse
import datetime
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass

AUDIO_FORMAT_PARAMS = {
    "44.1k-16bit": ("44100", "s16p"),
    "48k-24bit": ("48000", "s32p"),
}

BITS_TO_SAMPLE_FMT = {
    16: "s16p",
    24: "s32p",
    32: "s32p",
}


@dataclass
class Config:
    input_files: list[str]
    audio_stream: str
    output_dir: str
    artist: str
    album_artist: str
    album: str
    initial_offset: int
    sample_rate: str
    sample_fmt: str
    audio_format_label: str


def parse_args() -> Config:
    parser = argparse.ArgumentParser(description="Convert MKV to ALAC tracks.")
    parser.add_argument(
        "--input",
        "-i",
        required=True,
        nargs="+",
        help="Input MKV file(s), track numbers continue across files",
    )
    parser.add_argument("--output-dir", "-o", required=True, help="Output directory")
    parser.add_argument("--audio-stream", default="1", help="Audio stream spec")
    parser.add_argument("--artist", default="artist", help="Artist name")
    parser.add_argument(
        "--album-artist",
        default=None,
        help="Album artist name (optional, defaults to artist)",
    )
    parser.add_argument("--album", default="album", help="Album name")
    parser.add_argument("--offset", type=int, default=0, help="Track number offset")
    parser.add_argument(
        "--audio-format",
        choices=["auto"] + list(AUDIO_FORMAT_PARAMS),
        default="auto",
        help="Audio format: 'auto' detects from source (default: auto)",
    )
    args = parser.parse_args()

    artist = args.artist

    if args.audio_format == "auto":
        sample_rate = None
        sample_fmt = None
    else:
        sample_rate, sample_fmt = AUDIO_FORMAT_PARAMS[args.audio_format]

    return Config(
        input_files=args.input,
        audio_stream=args.audio_stream,
        output_dir=args.output_dir,
        artist=artist,
        album_artist=args.album_artist if args.album_artist is not None else artist,
        album=args.album,
        initial_offset=args.offset,
        sample_rate=sample_rate,
        sample_fmt=sample_fmt,
        audio_format_label=args.audio_format,
    )


def check_dependencies():
    """檢查 ffmpeg 和 ffprobe 指令是否存在。"""
    print("正在檢查必要的工具 (ffmpeg, ffprobe)...")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print(
            "錯誤：找不到 'ffmpeg' 或 'ffprobe'。請確保它們已安裝並在系統 PATH 中。",
            file=sys.stderr,
        )
        sys.exit(1)
    print("工具檢查完畢。")


def check_audio_stream(input_file, audio_stream):
    """使用 ffprobe 檢查指定的 stream 是否為音訊，並印出詳細資訊。"""
    if not os.path.exists(input_file):
        print(f"錯誤：輸入檔案不存在: {input_file}", file=sys.stderr)
        sys.exit(1)

    print(f"\n正在檢查 audio stream '{audio_stream}' ...")

    command = [
        "ffprobe",
        "-v",
        "error",
        "-i",
        input_file,
        "-select_streams",
        audio_stream,
        "-show_streams",
        "-of",
        "json",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        streams = data.get("streams", [])
        if not streams:
            print(
                f"錯誤：在 '{input_file}' 中找不到 stream '{audio_stream}'。",
                file=sys.stderr,
            )
            sys.exit(1)

        stream_info = streams[0]
        codec_type = stream_info.get("codec_type", "unknown")

        # 印出詳細資訊
        print(f"  Stream index     : {stream_info.get('index', 'N/A')}")
        print(f"  Codec type       : {codec_type}")
        print(f"  Codec name       : {stream_info.get('codec_name', 'N/A')}")
        print(f"  Codec long name  : {stream_info.get('codec_long_name', 'N/A')}")
        print(f"  Channels         : {stream_info.get('channels', 'N/A')}")
        print(f"  Channel layout   : {stream_info.get('channel_layout', 'N/A')}")
        print(
            f"  Bits per sample  : {stream_info.get('bits_per_raw_sample', stream_info.get('bits_per_sample', 'N/A'))}"
        )
        print(f"  Sample format    : {stream_info.get('sample_fmt', 'N/A')}")
        print(f"  Sample rate      : {stream_info.get('sample_rate', 'N/A')} Hz")
        print(f"  Bit rate         : {stream_info.get('bit_rate', 'N/A')}")
        print(f"  Duration         : {stream_info.get('duration', 'N/A')} sec")

        tags = stream_info.get("tags", {})
        if tags:
            lang = tags.get("language", "N/A")
            title = tags.get("title", "N/A")
            print(f"  Language         : {lang}")
            print(f"  Title            : {title}")

        if codec_type != "audio":
            print(
                f"\n錯誤：stream '{audio_stream}' 不是音訊串流 (類型為 '{codec_type}')。",
                file=sys.stderr,
            )
            sys.exit(1)

        print(f"\n✅ 確認 stream '{audio_stream}' 是音訊串流。")
        return stream_info

    except subprocess.CalledProcessError as e:
        print(f"執行 ffprobe 時發生錯誤: {e}", file=sys.stderr)
        sys.exit(1)
        return None  # unreachable, for type checker
    except json.JSONDecodeError as e:
        print(f"解析 ffprobe 輸出時發生錯誤: {e}", file=sys.stderr)
        sys.exit(1)


def get_chapters(input_file):
    """使用 ffprobe 獲取章節資訊。"""
    if not os.path.exists(input_file):
        print(f"錯誤：輸入檔案不存在: {input_file}", file=sys.stderr)
        sys.exit(1)

    print(f"\n正在從 '{input_file}' 讀取章節資訊...")
    command = [
        "ffprobe",
        "-v",
        "error",
        "-i",
        input_file,
        "-show_chapters",
        "-of",
        "json",
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        if "chapters" not in data or not data["chapters"]:
            print("錯誤：在檔案中找不到任何章節資訊。", file=sys.stderr)
            sys.exit(1)
        print(f"成功讀取到 {len(data['chapters'])} 個章節。")
        return data["chapters"]
    except (subprocess.CalledProcessError, json.JSONDecodeError) as e:
        print(f"讀取或解析章節資訊時發生錯誤: {e}", file=sys.stderr)
        sys.exit(1)


def convert_mkv_to_temp_wav(mkv_file, audio_stream, output_dir, codec_name):
    """第一階段：將 MKV 的音訊流完整轉換為一個臨時的 WAV 檔案。"""
    temp_wav_path = os.path.join(output_dir, "temp_audio_source.wav")
    print("\n【步驟 1/2】正在將 MKV 音訊轉換為臨時 WAV 檔案...")
    print(f"   -> 輸出: {temp_wav_path}")

    command = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        mkv_file,
        "-map",
        f"0:{audio_stream}",
        "-c:a",
        codec_name,
        "-y",
        temp_wav_path,
    ]

    try:
        subprocess.run(command, check=True)
        print("   -> 臨時 WAV 檔案生成成功。")
        return temp_wav_path
    except subprocess.CalledProcessError:
        print("錯誤：生成臨時 WAV 檔案失敗。", file=sys.stderr)
        sys.exit(1)


def split_wav_to_alac_tracks(chapters, source_wav_file, cfg, track_offset):
    """第二階段：使用臨時 WAV 檔作為來源，分割並轉換為 ALAC 音軌。"""
    print(
        f"\n【步驟 2/2】正在從臨時 WAV 檔案分割並生成 ALAC 音軌 ({cfg.audio_format_label})..."
    )
    total_tracks_on_disc = len(chapters)

    for i, chapter in enumerate(chapters):
        current_track_on_disc = i + 1
        final_track_num = current_track_on_disc + track_offset

        try:
            start_time_sec = float(chapter["start_time"])
            end_time_sec = float(chapter["end_time"])
            title = chapter["tags"]["title"]
        except (KeyError, ValueError) as e:
            print(
                f"警告：光碟的第 {current_track_on_disc} 個章節資訊不完整 ({e})，將跳過。"
            )
            continue

        start_time_fmt = str(datetime.timedelta(seconds=start_time_sec))
        end_time_fmt = str(datetime.timedelta(seconds=end_time_sec))

        track_fmt = f"{final_track_num:02d}"
        output_file = os.path.join(cfg.output_dir, f"{track_fmt} {title}.m4a")

        print(
            f"  -> 正在處理音軌 {track_fmt}/{total_tracks_on_disc + track_offset}: '{title}'"
        )

        command = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            source_wav_file,
            "-ss",
            start_time_fmt,
            "-to",
            end_time_fmt,
            "-ar",
            cfg.sample_rate,
            "-c:a",
            "alac",
            "-sample_fmt",
            cfg.sample_fmt,
            "-metadata",
            f"artist={cfg.artist}",
            "-metadata",
            f"album_artist={cfg.album_artist}",
            "-metadata",
            f"album={cfg.album}",
            "-metadata",
            f"title={title}",
            "-metadata",
            f"track={final_track_num}",
            "-y",
            output_file,
        ]

        subprocess.run(command)

    return total_tracks_on_disc


def main():
    cfg = parse_args()

    check_dependencies()
    os.makedirs(cfg.output_dir, exist_ok=True)

    # 用第一個輸入檔案檢查 audio stream
    stream_info = check_audio_stream(cfg.input_files[0], cfg.audio_stream)
    codec_name = stream_info.get("codec_name", "unknown")

    # Auto mode：從 ffprobe 偵測 sample rate 和 bit depth
    if cfg.audio_format_label == "auto":
        detected_sample_rate = stream_info.get("sample_rate")
        detected_bits = stream_info.get(
            "bits_per_raw_sample", stream_info.get("bits_per_sample")
        )

        if not detected_sample_rate or not detected_bits:
            print(
                "錯誤：無法從來源音訊偵測 sample rate 或 bit depth，"
                "請手動指定 --audio-format。",
                file=sys.stderr,
            )
            sys.exit(1)

        detected_bits = int(detected_bits)
        sample_fmt = BITS_TO_SAMPLE_FMT.get(detected_bits)
        if not sample_fmt:
            print(
                f"錯誤：不支援的 bit depth: {detected_bits}，"
                "請手動指定 --audio-format。",
                file=sys.stderr,
            )
            sys.exit(1)

        cfg.sample_rate = detected_sample_rate
        cfg.sample_fmt = sample_fmt
        cfg.audio_format_label = f"auto ({detected_sample_rate}Hz/{detected_bits}bit)"
        print(f"\n🔍 Auto 偵測結果: {cfg.audio_format_label}")

    track_offset = cfg.initial_offset

    for file_idx, input_file in enumerate(cfg.input_files):
        print(f"\n{'=' * 60}")
        print(f"正在處理檔案 {file_idx + 1}/{len(cfg.input_files)}: {input_file}")
        print(f"目前音軌偏移量: {track_offset}")
        print(f"{'=' * 60}")

        chapters = get_chapters(input_file)

        temp_wav_file = None
        try:
            # 步驟 1: MKV -> WAV
            temp_wav_file = convert_mkv_to_temp_wav(
                input_file, cfg.audio_stream, cfg.output_dir, codec_name
            )

            # 步驟 2: WAV -> 多個 ALAC
            num_tracks = split_wav_to_alac_tracks(
                chapters, temp_wav_file, cfg, track_offset
            )

            # 更新偏移量，讓下一個檔案的音軌編號接續
            track_offset += num_tracks

        finally:
            # 步驟 3: 清理臨時檔案
            if temp_wav_file and os.path.exists(temp_wav_file):
                print(f"\n正在清理臨時檔案: {temp_wav_file}")
                os.remove(temp_wav_file)
                print("清理完畢。")

    print("\n✅ 所有音軌皆已處理完畢！")
    print(f"檔案儲存於 '{cfg.output_dir}' 資料夾中。")


if __name__ == "__main__":
    main()
