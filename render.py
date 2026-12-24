#!/usr/bin/env python3
"""work/edl.json + assets/raw/ -> exports/out.mp4 (captions, icons, dots, music)."""
import json, os, subprocess
from PIL import Image, ImageDraw, ImageFont

RAW, TMP, OUT = "assets/raw", "work/parts", "exports/out.mp4"
COL = {"Y": "#FFD60A", "B": "#38bdf8", "W": "#ffffff", "G": "#4ade80", "R": "#f87171"}
FONTS = ["Poppins-Bold.ttf", "assets/Poppins-Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]

def run(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)

def font():
    for f in FONTS:
        if os.path.exists(f):
            return ImageFont.truetype(f, 58)
    raise SystemExit("No font: put Poppins-Bold.ttf next to render.py")

def overlay(seg, i, n, icon, frame, f):
    im = Image.new("RGBA", (1080, 1920))
    d = ImageDraw.Draw(im)
    lines = [""]
    for w in seg.get("txt", "").split():
        t = (lines[-1] + " " + w).strip()
        if lines[-1] and d.textlength(t, font=f) > 900:
            lines.append(w)
        else:
            lines[-1] = t
    y = 210 - (len(lines) - 1) * 48
    for line in lines if lines[0] else []:
        h = d.textlength(line, font=f) / 2 + 28
        d.rounded_rectangle([540 - h, y - 44, 540 + h, y + 44], 18, fill="#FFD60A")
        d.text((540, y), line, font=f, fill="#111111", anchor="mm")
        y += 96
    if icon:
        d.rounded_rectangle([442, 1386, 638, 1566], 24, fill="#1e293b", outline="#38bdf8", width=6)
        top = 1406 - 12 * frame
        for r, row in enumerate(icon[frame % len(icon)]):
            for c, ch in enumerate(row):
                if ch in COL:
                    x, yy = 470 + c * 14, top + r * 14
                    d.rectangle([x, yy, x + 13, yy + 13], fill=COL[ch])
    for q in range(n):
        x = 540 + (q - (n - 1) / 2) * 60
        d.ellipse([x - 14, 1606, x + 14, 1634], fill="#FFD60A" if q == i else "#475569")
    path = f"{TMP}/o{i}_{frame}.png"
    im.save(path)
    return path

def main():
    os.makedirs(TMP, exist_ok=True)
    os.makedirs("exports", exist_ok=True)
    edl = json.load(open("work/edl.json", encoding="utf-8"))
    icons = json.load(open("icons.json")) if os.path.exists("icons.json") else {}
    segs, f, parts = edl["segs"], font(), []
    for i, s in enumerate(segs):
        src, dur = f"{RAW}/{s['src']}", s["e"] - s["s"]
        icon = icons.get(s.get("icon"))
        if s.get("icon") and not icon:
            raise SystemExit(f"Icon '{s['icon']}' is missing from icons.json")
        a = overlay(s, i, len(segs), icon, 0, f)
        b = overlay(s, i, len(segs), icon, 1, f)
        if src.lower().endswith((".png", ".jpg", ".jpeg")):
            inp = ["-loop", "1", "-framerate", "30", "-t", str(dur), "-i", src]
        else:
            inp = ["-ss", str(s["s"]), "-t", str(dur), "-i", src]
        fc = ("[0:v]scale=1080:1920:force_original_aspect_ratio=increase,"
              "crop=1080:1920,setsar=1,fps=30[v0];"
              "[v0][1:v]overlay=enable='lt(mod(t,0.6),0.3)'[v1];"
              "[v1][2:v]overlay=enable='gte(mod(t,0.6),0.3)',format=yuv420p[v]")
        part = f"{TMP}/p{i}.mp4"
        run(*inp, "-i", a, "-i", b, "-filter_complex", fc, "-map", "[v]",
            "-t", str(dur), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", part)
        parts.append(part)
    with open(f"{TMP}/list.txt", "w") as fh:
        fh.writelines(f"file '{os.path.abspath(p)}'\n" for p in parts)
    total = str(sum(s["e"] - s["s"] for s in segs))
    video = ["-f", "concat", "-safe", "0", "-i", f"{TMP}/list.txt"]
    if edl.get("music"):
        audio = ["-stream_loop", "-1", "-i", f"{RAW}/{edl['music']}"]
        af = ["-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000"]
    else:
        audio, af = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"], []
    run(*video, *audio, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
        "-c:a", "aac", "-b:a", "128k", *af, "-t", total, OUT)
    print("Done:", OUT)

if __name__ == "__main__":
    main()
