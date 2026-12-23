import json
import subprocess
from pathlib import Path

WORK_DIR = Path("work")
RAW_DIR = Path("assets/raw")
EXPORT_DIR = Path("exports")
EXPORT_DIR.mkdir(parents=True, exist_ok=True)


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

    for i, seg in enumerate(segs):
        src = RAW_DIR / seg["src"]
        start = float(seg["s"])
        end = float(seg["e"])
        dur = max(0.1, end - start)
        part_out = parts_dir / f"p_{i:03d}.mp4"

        cmd = [
            "ffmpeg", "-y",
            "-ss", str(start),
            "-t", str(dur),
            "-i", str(src),
            "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p",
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
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(merged),
            "-vf", f"subtitles={srt_path}:force_style='FontSize=18,PrimaryColour=&H00FFFFFF,Outline=2'",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-c:a", "aac", "-b:a", "128k",
            str(out_mp4),
        ],
        check=True,
    )
    print(f"Exported {out_mp4}")


if __name__ == "__main__":
    main()

