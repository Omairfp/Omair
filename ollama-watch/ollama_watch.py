#!/usr/bin/env python3
"""ollama-watch: let a local Ollama model "watch" a video.

Pipeline: download (yt-dlp) -> captions or faster-whisper -> N frames (ffmpeg)
-> each frame described by an Ollama vision model -> final answer by a text model.
Only stdlib + ffmpeg/ffprobe (+ yt-dlp for URLs). No cloud calls.
Ollama has no "skill" format, so this is a standalone CLI.
"""
import argparse, base64, json, re, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def need(binary, hint):
    if not shutil.which(binary):
        sys.exit(f"missing `{binary}`. {hint}")


def ollama(host, endpoint, payload, timeout=600):
    req = urllib.request.Request(f"{host}{endpoint}", json.dumps(payload).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except Exception as e:
        sys.exit(f"Ollama call failed ({host}{endpoint}): {e}\nIs `ollama serve` running and the model pulled?")


def chat(host, model, prompt, images=None, system=None):
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    m = {"role": "user", "content": prompt}
    if images:
        m["images"] = images
    msgs.append(m)
    out = ollama(host, "/api/chat", {"model": model, "messages": msgs, "stream": False})
    return out["message"]["content"].strip()


def duration(video):
    r = sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)])
    try:
        return float(r.stdout.strip())
    except ValueError:
        sys.exit("could not read video duration (is it a valid video?)")


def fmt(t):
    t = int(t)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def download(url, work):
    need("yt-dlp", "pip install yt-dlp")
    out = str(work / "video.%(ext)s")
    r = sh(["yt-dlp", "-f", "best[height<=720]/best", "--write-auto-subs", "--write-subs",
            "--sub-langs", "en.*,en", "--sub-format", "vtt", "-o", out, url])
    vids = [p for p in work.glob("video.*") if p.suffix not in (".vtt", ".part")]
    if not vids:
        sys.exit(f"yt-dlp failed:\n{r.stderr[-800:]}")
    subs = sorted(work.glob("video*.vtt"))
    return vids[0], (subs[0] if subs else None)


def parse_vtt(path):
    """-> list of (start_seconds, text), de-duplicated (auto-captions repeat lines)."""
    segs, last = [], ""
    ts = re.compile(r"(\d+):(\d+):(\d+)\.\d+\s+-->")
    start = 0
    for line in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines():
        m = ts.match(line)
        if m:
            start = int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])
            continue
        line = re.sub(r"<[^>]+>", "", line).strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in line:
            continue
        if line != last:
            segs.append((start, line))
            last = line
    return segs


def whisper_transcript(video):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    print("[watch] no captions, running faster-whisper (base)...", file=sys.stderr)
    segs, _ = WhisperModel("base", compute_type="int8").transcribe(str(video))
    return [(int(s.start), s.text.strip()) for s in segs]


def extract_frames(video, work, n, width, start, end):
    total = duration(video)
    start = start or 0
    end = min(end or total, total)
    n = max(1, n)
    times = [start + (end - start) * (i + 0.5) / n for i in range(n)]
    frames = []
    for i, t in enumerate(times):
        p = work / f"frame_{i:03d}.jpg"
        sh(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t), "-i", str(video),
            "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "4", str(p)])
        if p.exists():
            frames.append((t, p))
    return frames


def secs(s):
    if s is None:
        return None
    parts = [float(x) for x in s.split(":")]
    return sum(v * 60 ** i for i, v in enumerate(reversed(parts)))


def main():
    ap = argparse.ArgumentParser(description="Let a local Ollama model watch a video.")
    ap.add_argument("source", help="video URL or local file")
    ap.add_argument("-q", "--question", default="Summarize this video: what happens, step by step.")
    ap.add_argument("--vision-model", default="llama3.2-vision",
                    help="Ollama vision model (llama3.2-vision, qwen2.5vl, gemma3, llava)")
    ap.add_argument("--text-model", default=None,
                    help="Ollama model for the final answer (default: same as --vision-model)")
    ap.add_argument("--frames", type=int, default=8, help="number of frames (default 8)")
    ap.add_argument("--width", type=int, default=512)
    ap.add_argument("--start"); ap.add_argument("--end", help="range, SS or MM:SS or HH:MM:SS")
    ap.add_argument("--no-transcript", action="store_true")
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--keep", action="store_true", help="keep temp dir with frames")
    a = ap.parse_args()

    need("ffmpeg", "install ffmpeg (apt/brew/winget)")
    need("ffprobe", "install ffmpeg")
    work = Path(tempfile.mkdtemp(prefix="ollama-watch-"))
    text_model = a.text_model or a.vision_model
    try:
        subs = None
        if re.match(r"https?://", a.source):
            print("[watch] downloading...", file=sys.stderr)
            video, subs = download(a.source, work)
        else:
            video = Path(a.source).expanduser()
            if not video.exists():
                sys.exit(f"file not found: {video}")

        start, end = secs(a.start), secs(a.end)
        transcript = []
        if not a.no_transcript:
            transcript = parse_vtt(subs) if subs else (whisper_transcript(video) or [])
            if start is not None or end is not None:
                lo, hi = start or 0, end if end is not None else 1e12
                transcript = [(t, x) for t, x in transcript if lo <= t <= hi]

        print(f"[watch] extracting {a.frames} frames...", file=sys.stderr)
        frames = extract_frames(video, work, a.frames, a.width, start, end)
        if not frames:
            sys.exit("no frames extracted")

        notes = []
        for t, p in frames:
            print(f"[watch] describing frame @ {fmt(t)} with {a.vision_model}...", file=sys.stderr)
            img = base64.b64encode(p.read_bytes()).decode()
            d = chat(a.host, a.vision_model,
                     "Describe this video frame in 2-3 factual sentences. Mention visible text, "
                     "people, objects, actions and any on-screen UI. Do not guess beyond what you see.",
                     images=[img])
            notes.append(f"[{fmt(t)}] {d}")

        tr = "\n".join(f"[{fmt(t)}] {x}" for t, x in transcript) or "(no transcript available)"
        tr = tr[:12000]  # keep within small local context windows
        prompt = (f"You watched a video. Below are timestamped descriptions of sampled frames and the "
                  f"transcript. Answer the question using ONLY this evidence. If it is not covered, say so. "
                  f"Cite timestamps.\n\n## Frame descriptions\n" + "\n".join(notes) +
                  f"\n\n## Transcript\n{tr}\n\n## Question\n{a.question}")
        print(f"[watch] answering with {text_model}...", file=sys.stderr)
        print(chat(a.host, text_model, prompt))
    finally:
        if a.keep:
            print(f"[watch] kept: {work}", file=sys.stderr)
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
