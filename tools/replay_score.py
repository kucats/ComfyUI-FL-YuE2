"""Replay score edits offline, optionally checking SheetSage2 structure and the source URL."""
import argparse
import difflib
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import types
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
# Standalone CLI. The editor needs no ComfyUI route registration here.
sys.modules.setdefault("server", types.SimpleNamespace(PromptServer=object))
from yue2.score_editor import AbcError, inspect_score, build_score


def video_id(url):
    p = urlsplit(url)
    if p.scheme != "https":
        raise ValueError("Expected an HTTPS YouTube URL")
    if p.hostname == "youtu.be":
        key = p.path[1:]
    elif p.hostname in {"youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com"} and p.path == "/watch":
        key = parse_qs(p.query).get("v", [""])[0]
    else:
        raise ValueError("Use a YouTube watch link or youtu.be link")
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", key):
        raise ValueError("Invalid video ID")
    return key


def structure(path):
    labels = []
    last = 0.0
    for row in path.read_text(encoding="utf-8").splitlines():
        if not row.strip():
            continue
        start, end, label = row.split(maxsplit=2)
        start, end = float(start), float(end)
        if not (last - 1e-6 <= start < end and math.isfinite(end)):
            raise ValueError("Invalid structure times")
        last = end
        labels.append(label.strip())
    if not labels:
        raise ValueError("Empty structure")
    return [key for key, _ in itertools.groupby(labels)], len(labels), last


def require(condition, message):
    if not condition:
        raise ValueError(message)


def replay(text):
    data = inspect_score(text)
    before = data["abc"]
    result = build_score(data)
    require(result["abc"] == before, "Unedited ABC changed")
    data["bpm"] += 1 if data["bpm"] < 1000 else -1
    tempo = build_score(data)
    expected = before.splitlines()
    expected[4] = f'Q:1/4={data["bpm"]}'
    require(tempo["abc"].splitlines() == expected, "Tempo edit changed the score body")
    report = dict(bars=data["bars"], sections=[s["name"] for s in data["roll"]["sections"]],
                  unchanged=True, tempo_lines=1, grid=data["grid_available"])
    if not data["grid_available"]:
        data["roll"]["sections"][0]["name"] += " changed"
        try:
            build_score(data)
        except AbcError:
            report["refused_unsupported_edit"] = True
            return report
        raise ValueError("A mixed key or meter score was flattened")
    for voice in ("Ins", "Vocal"):
        if data["roll"]["tracks"][voice]:
            edit = inspect_score(before)
            note = edit["roll"]["tracks"][voice][0]
            note["pitch"] += 1 if note["pitch"] < 127 else -1
            saved = build_score(edit)
            require(saved["roll"] == edit["roll"], "Unexpected note, chord or section changes")
            require(build_score(saved)["abc"] == saved["abc"], "Resave changed the score")
            lines = list(difflib.unified_diff(before.splitlines(), saved["abc"].splitlines(), n=0))
            report[voice + "_removed_lines"] = sum(line.startswith("-") for line in lines[2:])
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("score", type=Path)
    ap.add_argument("--structure", type=Path, help="SheetSage2 structure.lab with start, end and label")
    ap.add_argument("--youtube-url", help="Record a source ID. Provide the corresponding local transcription.")
    ap.add_argument("--verify-video", action="store_true", help="Check metadata via yt-dlp. No media download.")
    args = ap.parse_args()
    raw = args.score.read_bytes()
    result = replay(raw.decode("utf-8"))
    result["abc_sha256"] = hashlib.sha256(raw).hexdigest()
    if args.structure:
        names, rows, end = structure(args.structure)
        require(names == result["sections"], "Adjacent-label groups do not match ABC sections")
        result.update(structure_rows=rows, end_s=end, structure_sha256=hashlib.sha256(args.structure.read_bytes()).hexdigest())
    if args.youtube_url:
        result["video_id"] = video_id(args.youtube_url)
    if args.verify_video:
        if not args.youtube_url:
            ap.error("--verify-video needs --youtube-url")
        url = "https://www.youtube.com/watch?v=" + result["video_id"]
        meta = subprocess.check_output(["yt-dlp", "--ignore-config", "--no-cache-dir", "--no-playlist",
                                        "--skip-download", "--print", "%(id)s %(duration)s", url],
                                       text=True, timeout=60)
        key, duration = meta.strip().split()
        require(key == result["video_id"], "Unexpected video")
        if args.structure:
            require(abs(float(duration) - end) <= 2, "Duration differs from the structure by over two seconds")
        result["video_seconds"] = float(duration)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
