import json
import math
import struct
import subprocess
import zlib
from pathlib import Path

WORK_DIR = Path("work")
RAW_DIR = Path("assets/raw")
EXPORT_DIR = Path("exports")
EXPORT_DIR.mkdir(parents=True, exist_ok=True)

VIDEO_WIDTH = 1080
DOT_RADIUS = 14
DOT_SPACING = 60
DOT_Y = 1560
DOT_COLOR_ACTIVE = "#FFD60A"
DOT_COLOR_INACTIVE = "#475569"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.lstrip("#")
    if len(c) != 6:
        raise ValueError(f"Expected 6-digit hex color, got {color!r}")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def render_progress_dots(active_idx: int, total: int, out_path: Path) -> int:
    """Write a transparent RGBA strip PNG with progress dots and return its overlay y."""
    strip_h = 2 * (DOT_RADIUS + 2)
    strip_y = DOT_Y - strip_h // 2
    cy = float(DOT_Y - strip_y)
    start_x = (VIDEO_WIDTH - (total - 1) * DOT_SPACING) / 2.0

    active_rgb = hex_to_rgb(DOT_COLOR_ACTIVE)
    inactive_rgb = hex_to_rgb(DOT_COLOR_INACTIVE)
    rows = [bytearray(VIDEO_WIDTH * 4) for _ in range(strip_h)]

    for dot_idx in range(total):
        cx = start_x + dot_idx * DOT_SPACING
        r, g, b = active_rgb if dot_idx == active_idx else inactive_rgb
        x0 = max(0, math.floor(cx - DOT_RADIUS - 1))
        x1 = min(VIDEO_WIDTH - 1, math.ceil(cx + DOT_RADIUS + 1))
        y0 = max(0, math.floor(cy - DOT_RADIUS - 1))
        y1 = min(strip_h - 1, math.ceil(cy + DOT_RADIUS + 1))
        for y in range(y0, y1 + 1):
            row = rows[y]
            dy = (y + 0.5) - cy
            for x in range(x0, x1 + 1):
                dx = (x + 0.5) - cx
                dist = math.hypot(dx, dy)
                alpha = max(0.0, min(1.0, DOT_RADIUS + 0.5 - dist))
                if alpha > 0.0:
                    off = x * 4
                    row[off] = r
                    row[off + 1] = g
                    row[off + 2] = b
                    row[off + 3] = int(round(alpha * 255))

    raw = b"".join(b"\x00" + bytes(row) for row in rows)
    ihdr = struct.pack(">IIBBBBB", VIDEO_WIDTH, strip_h, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw))
        + _png_chunk(b"IEND", b"")
    )
    out_path.write_bytes(png)
    return strip_y


def fmt_srt(sec: float) -> str:
    ms = int(round((sec - int(sec)) * 1000))
    t = int(sec)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(segs: list[dict], srt_path: Path) -> None:
    blocks = []
    cursor = 0.0
    idx = 1
    for seg in segs:
        dur = max(0.1, float(seg["e"]) - float(seg["s"]))
        txt = (seg.get("txt") or "").strip()
        if txt:
            blocks.append(f"{idx}\n{fmt_srt(cursor)} --> {fmt_srt(cursor + dur)}\n{txt}\n")
            idx += 1
        cursor += dur
    srt_path.write_text("\n".join(blocks), encoding="utf-8")


def main() -> None:
    edl_path = WORK_DIR / "edl.json"
    data = json.loads(edl_path.read_text(encoding="utf-8"))
    segs = data.get("segs", [])
    if not segs:
        raise ValueError("work/edl.json has no 'segs'")

    srt_path = WORK_DIR / "subs.srt"
    build_srt(segs, srt_path)

    parts_dir = WORK_DIR / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    concat_list = WORK_DIR / "concat.txt"
    concat_lines = []
    total_dur = 0.0

    for i, seg in enumerate(segs):
        src = RAW_DIR / seg["src"]
        start = float(seg["s"])
        end = float(seg["e"])
        dur = max(0.1, end - start)
        total_dur += dur
        is_image = src.suffix.lower() in IMAGE_EXTS
        part_out = parts_dir / f"p_{i:03d}.mp4"
        overlay_path = parts_dir / f"dots_{i:03d}.png"
        strip_y = render_progress_dots(i, len(segs), overlay_path)
        filter_complex = (
            "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,"
            "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,fps=30[base];"
            f"[base][1:v]overlay=0:{strip_y}:eof_action=repeat,format=yuv420p[v]"
        )

        if is_image:
            input_args = ["-loop", "1", "-t", str(dur), "-i", str(src)]
        else:
            input_args = ["-ss", str(start), "-t", str(dur), "-i", str(src)]

        cmd = [
            "ffmpeg", "-y",
            *input_args,
            "-i", str(overlay_path),
            "-filter_complex", filter_complex,
            "-map", "[v]",
            "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            str(part_out),
        ]
        subprocess.run(cmd, check=True)
        concat_lines.append(f"file '{part_out.resolve()}'")

    concat_list.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")
    merged = WORK_DIR / "merged.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(merged)],
        check=True,
    )

    out_mp4 = EXPORT_DIR / "out.mp4"
    sub_style = "Alignment=8,MarginV=120,FontSize=22,PrimaryColour=&H000AD6FF,Outline=3"
    music_name = data.get("music")
    music_path = RAW_DIR / music_name if music_name else None

    if music_path and music_path.is_file():
        fade_out_dur = min(1.5, total_dur)
        fade_start = max(0.0, total_dur - fade_out_dur)
        af = (
            f"[1:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,"
            f"volume=0.25,afade=t=out:st={fade_start:.3f}:d={fade_out_dur:.3f}[a]"
        )
        final_cmd = [
            "ffmpeg", "-y",
            "-i", str(merged),
            "-stream_loop", "-1",
            "-i", str(music_path),
            "-filter_complex", af,
            "-vf", f"subtitles={srt_path}:force_style='{sub_style}'",
            "-map", "0:v",
            "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest",
            str(out_mp4),
        ]
    else:
        final_cmd = [
            "ffmpeg", "-y",
            "-i", str(merged),
            "-vf", f"subtitles={srt_path}:force_style='{sub_style}'",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a", "aac", "-b:a", "128k",
            str(out_mp4),
        ]

    subprocess.run(final_cmd, check=True)
    print(f"Exported {out_mp4}")


if __name__ == "__main__":
    main()

