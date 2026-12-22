"""Public-source acquisition, complete speech alignment and automatic excerpt selection."""

import argparse
import html
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import urlsplit
import urllib.request
import zipfile

from media_check import finish


def fetch(url, path):
    if re.fullmatch(r"https://www.bilibili.com/video/BV[A-Za-z0-9]{10}/?", url):
        subprocess.run(
            [
                "yt-dlp",
                "--ignore-config",
                "--no-playlist",
                "--no-progress",
                "--no-warnings",
                "--socket-timeout",
                "15",
                "--retries",
                "2",
                "--max-filesize",
                "600M",
                "-f",
                "bv[ext=mp4][height<=1080]+ba[ext=m4a]/b[ext=mp4]",
                "--merge-output-format",
                "mp4",
                "-o",
                str(path),
                url,
            ],
            check=True,
            capture_output=True,
            timeout=210,
        )
    elif re.fullmatch(r"https://www.yicai.com/video/[0-9]{9}\.html", url):
        headers = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.yicai.com/"}
        with urllib.request.urlopen(
            urllib.request.Request(url, headers=headers), timeout=25
        ) as r:
            page = r.read(4000000).decode("utf-8").replace("\\/", "/")
        if "林园" not in page:
            raise ValueError("Unexpected interview page")
        media = html.unescape(
            re.search(r"""https?://[^\s"'<>]+?\.mp4[^\s"'<>]*""", page, re.I)[0]
        )
        media = re.sub("^http:", "https:", media)
        host = urlsplit(media).hostname or ""
        if not host.endswith(
            (".yicai.com", ".aliyuncs.com", ".yicai.cn", ".alicdn.com")
        ):
            raise ValueError("Unexpected CDN")
        subprocess.run(
            [
                "curl",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "-fsSL",
                "--max-time",
                "150",
                "--max-filesize",
                "629145600",
                "--retry",
                "1",
                "--referer",
                url,
                "-o",
                str(path),
                media,
            ],
            check=True,
            capture_output=True,
            timeout=310,
        )
    else:
        raise ValueError("Unsupported source")
    return finish.check(path, timeout=240)


def choose(words, duration):
    starts = [0]
    for i in range(1, len(words)):
        if (
            words[i - 1][2].endswith(tuple("。！？"))
            or words[i][0] - words[i - 1][1] > 0.62
        ):
            starts.append(i)
    starts.append(len(words))
    candidates = []
    for i in starts[:-1]:
        for j in starts:
            if j <= i:
                continue
            a = max(0, words[i][0] - 0.18)
            b = min(duration, words[j - 1][1] + 0.24)
            if b - a > 62:
                break
            if b - a < min(15, duration * 0.68):
                continue
            text = "".join(w[2] for w in words[i:j])
            if len(text) < 24 or text.endswith(("？", "?")):
                continue
            score = (
                8 * ("？" in text[:-6])
                + 5 * text.endswith(("。", "！"))
                + min(6, len(set(text)) * 0.09)
                - abs(b - a - 35) * 0.17
            )
            if any(k in text for k in ("关注我们", "扫码", "点击订阅", "欢迎收看")):
                score -= 12
            candidates.append((score, a, b))
    if not candidates:
        raise ValueError("No coherent interval")
    return max(candidates)[1:]


def process(url, source, meta, models, out):
    duration = min(meta["audio"], meta["video"])
    if not 10 <= duration <= 720:
        raise ValueError("Unsupported source duration")
    pcm = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-protocol_whitelist",
            "file",
            "-f",
            "mov",
            "-i",
            str(source),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "-",
        ],
        timeout=200,
    )
    if abs(len(pcm) / 32000 - meta["audio"]) > 0.25:
        raise ValueError("Audio duration mismatch")
    transcript, words = finish.recognize(pcm, models)
    start, end = choose(words, duration)
    print(
        "Aligned full source",
        round(duration, 2),
        "seconds",
        len(words),
        "tokens. Selected",
        round(start, 2),
        round(end, 2),
        flush=True,
    )
    report = finish.run(source, out, start, end, models, meta["sha256"])
    with zipfile.ZipFile(out, "a", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "source.json",
            json.dumps(
                dict(
                    url=url,
                    duration=duration,
                    source_sha256=meta["sha256"],
                    transcript=transcript,
                    words=words,
                    run=os.getenv("GITHUB_RUN_ID"),
                    commit=os.getenv("GITHUB_SHA"),
                ),
                ensure_ascii=False,
            ),
        )
    with zipfile.ZipFile(out) as archive:
        if archive.testzip():
            raise ValueError("Archive check failed")
    print("Decoded clip", json.dumps(report["output"]), flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("urls", nargs="+")
    args = ap.parse_args()
    if args.output.exists():
        raise FileExistsError()
    for number, url in enumerate(args.urls, 1):
        with tempfile.TemporaryDirectory(dir=args.output.parent) as folder:
            source = Path(folder) / "original.mp4"
            try:
                meta = fetch(url, source)
            except Exception as e:
                print(
                    "Source",
                    number,
                    "unavailable",
                    type(e).__name__,
                    getattr(e, "code", ""),
                    flush=True,
                )
                continue
            print(
                "Downloaded source",
                number,
                source.stat().st_size,
                meta["sha256"],
                flush=True,
            )
            result = Path(folder) / "result.zip"
            process(url, source, meta, args.models, result)
            os.link(result, args.output)
            return
    raise SystemExit("No available public source")


def daily(queue, models):
    """Claim a reviewed public URL from a persistent spool. Failed claims stay held."""
    import fcntl
    import hashlib

    for name in ("ready", "claimed", "complete"):
        (queue / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    with (queue / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for item in sorted((queue / "ready").glob("*.url")):
            if item.is_symlink() or not item.is_file() or item.stat().st_size > 512:
                raise ValueError("Invalid request")
            url = item.read_text().strip()
            key = hashlib.sha256(url.encode()).hexdigest()
            claim = queue / "claimed" / (key + ".url")
            output = queue / "complete" / (key + ".zip")
            if claim.exists() or output.exists():
                continue
            item.rename(claim)
            with tempfile.TemporaryDirectory(dir=queue) as folder:
                source = Path(folder) / "original.mp4"
                meta = fetch(url, source)
                process(url, source, meta, models, output)
            return
    print("No new approved item")


if __name__ == "__main__":
    main()
