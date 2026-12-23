import json
import os
import subprocess
from pathlib import Path

RAW_DIR = Path("assets/raw")
WORK_DIR = Path("work")
WORK_DIR.mkdir(parents=True, exist_ok=True)

EXTS = {".mp4", ".mov", ".mkv", ".mp3", ".wav", ".m4a"}


def probe_duration(path: Path) -> float:
    cmd = [
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    try:
        return round(float(res.stdout.strip()), 2)
    except ValueError:
        return 0.0


def main() -> None:
    files = sorted(
        [p for p in RAW_DIR.iterdir() if p.is_file() and p.suffix.lower() in EXTS]
    ) if RAW_DIR.exists() else []

    lines = [f"count={len(files)}"]
    manifest = []
    for f in files:
        dur = probe_duration(f)
        lines.append(f"{f.name}|{dur}s")
        manifest.append({"src": f.name, "dur": dur})

    (WORK_DIR / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (WORK_DIR / "manifest.json").write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote work/summary.txt ({len(files)} files)")


if __name__ == "__main__":
    main()

