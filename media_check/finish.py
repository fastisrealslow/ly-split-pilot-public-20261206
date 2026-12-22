"""Finish a local Mandarin excerpt. No remote media, ledger or publisher."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

from media_check.probe import check

MODELS = {
    "Qwen3-ASR-0.6B": "5eb144179a02acc5e5ba31e748d22b0cf3e303b0",
    "Qwen3-ForcedAligner-0.6B": "c7cbfc2048c462b0d63a45797104fc9db3ad62b7",
}


def prepare(directory):
    from huggingface_hub import snapshot_download

    for name, revision in MODELS.items():
        snapshot_download(
            "Qwen/" + name,
            revision=revision,
            local_dir=str(directory / revision),
            allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model"],
        )


def recognize(pcm, directory):
    os.environ.update(
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", GRADIO_ANALYTICS_ENABLED="False"
    )
    import numpy as np
    import torch
    from qwen_asr import Qwen3ASRModel

    torch.set_num_threads(2)
    decoder, aligner = [directory / rev for rev in MODELS.values()]
    for path in (decoder, aligner):
        if not (path / "model.safetensors").is_file():
            raise ValueError("Prepare the pinned models before rendering")
    model = Qwen3ASRModel.from_pretrained(
        str(decoder),
        dtype=torch.float32,
        device_map="cpu",
        max_inference_batch_size=1,
        max_new_tokens=1024,
        forced_aligner=str(aligner),
        forced_aligner_kwargs=dict(dtype=torch.float32, device_map="cpu"),
    )
    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    result = model.transcribe(
        audio=(audio, 16000), language="Chinese", return_time_stamps=True
    )[0]
    words = [
        (float(w.start_time), float(w.end_time), w.text) for w in result.time_stamps
    ]

    def content(text):
        return "".join(c for c in text.casefold() if c.isalnum())

    if (
        not words
        or not content(result.text)
        or content("".join(w[2] for w in words)) != content(result.text)
    ):
        raise ValueError("Recognition and alignment disagree")
    return result.text, restore_marks(words, result.text)


def restore_marks(words, text):
    # Keep alignment timings while recovering punctuation dropped by the aligner.
    marks = {}
    n = 0
    for ch in text:
        if ch.isalnum():
            n += 1
        elif ch in "。！？；，、：":
            marks[n] = ch
    result = []
    n = 0
    for a, b, token in words:
        n += sum(ch.isalnum() for ch in token)
        result.append((a, b, token.rstrip("。！？；，、：") + marks.get(n, "")))
    return result


def stamp(seconds):
    ms = round(seconds * 1000)
    return (
        f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    )


def captions(words, duration):
    groups = []
    last = -1
    for a, b, token in words:
        if (
            not token.strip()
            or not (0 <= a <= b <= duration + 0.1 and a >= last)
            or re.search(r"[{}\\\r\n<>]", token)
        ):
            raise ValueError("Invalid word timing or markup")
        last = a

    # Pick boundaries over a whole phrase, including the final short tail.
    # Only aligned tokens can start a caption. Never change the recognized text.
    import jieba

    text = "".join(w[2] for w in words)
    boundaries = set()
    position = 0
    for word in jieba.cut(text, HMM=False):
        position += len(word)
        boundaries.add(position)
    offsets = [0]
    for _, _, token in words:
        offsets.append(offsets[-1] + len(token))
    n = len(words)
    cost = [float("inf")] * n + [0.0]
    edges = {}
    for i in reversed(range(n)):
        first = words[i][0]
        end = first
        for j in range(i, n):
            a, b, token = words[j]
            if j > i and (
                a - end > 0.55 or words[j - 1][2].endswith(("。", "？", "！", "；"))
            ):
                break
            end = max(end, b)
            size = offsets[j + 1] - offsets[i]
            if size > 15 or end - first > 4:
                break
            next_start = words[j + 1][0] if j + 1 < n else duration
            if next_start - first < 0.04:
                continue
            phrase = text[offsets[i] : offsets[j + 1]]
            pause = next_start - end
            score = (
                10
                + (0.14 * (size - 10) ** 2)
                + max(0, 0.75 - (next_start - first)) * 18
            )
            if (
                j + 1 < n
                and not phrase.endswith(tuple("，。！？；：、"))
                and pause < 0.4
            ):
                score += 8
                if offsets[j + 1] not in boundaries:
                    score += 18
                if phrase.endswith(
                    ("一", "这", "是", "的", "很", "把", "比", "第", "不")
                ):
                    score += 5
            if score + cost[j + 1] < cost[i]:
                cost[i] = score + cost[j + 1]
                edges[i] = (j + 1, first, end, phrase)
    i = 0
    while i < n:
        if i not in edges:
            raise ValueError("No valid captions")
        i, a, b, phrase = edges[i]
        groups.append((a, b, phrase))
    out = []
    for i, (a, b, text) in enumerate(groups):
        finish = min(
            groups[i + 1][0] if i + 1 < len(groups) else duration,
            max(a + 0.45, b + 0.12),
        )
        if finish - a < 0.04 or not text.strip():
            raise ValueError("Invalid caption boundary")
        out.append(f"{i+1}\n{stamp(a)} --> {stamp(finish)}\n{text}\n\n")
    if not out:
        raise ValueError("No captions")
    return "".join(out)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def embedded_captions(source, start, length, words):
    """Use two distinct timed OCR matches. Never crop out the source labels."""
    import shutil
    from difflib import SequenceMatcher

    if not shutil.which("tesseract"):
        return 0

    def clean(text):
        return "".join(c for c in text if c.isalnum())

    seen = set()
    for n in range(9):
        t = length * (n + 0.5) / 9
        expected = clean("".join(w for a, b, w in words if b >= t - 2 and a < t + 2))
        if len(expected) < 4:
            continue
        try:
            image = subprocess.check_output(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-loglevel",
                    "error",
                    "-ss",
                    str(start + t),
                    "-protocol_whitelist",
                    "file",
                    "-f",
                    "mov",
                    "-i",
                    str(source.resolve()),
                    "-frames:v",
                    "1",
                    "-vf",
                    "crop=iw:ih*0.47:0:ih*0.48,scale=1080:-2,format=gray",
                    "-f",
                    "image2pipe",
                    "-vcodec",
                    "png",
                    "-",
                ],
                timeout=25,
            )
            raw = subprocess.check_output(
                ["tesseract", "stdin", "stdout", "-l", "chi_sim", "--psm", "11"],
                input=image,
                stderr=subprocess.DEVNULL,
                timeout=15,
            ).decode()
        except (subprocess.SubprocessError, OSError, UnicodeError):
            continue
        for line in raw.splitlines():
            line = clean(line)
            if len(line) < 4:
                continue
            match = SequenceMatcher(None, expected, line, autojunk=False)
            best = match.find_longest_match()
            count = sum(m.size for m in match.get_matching_blocks())
            if best.size >= 3 and count >= 4 and count >= 0.60 * len(line):
                seen.add(line)
                break
        if len(seen) >= 2:
            break
    return len(seen)


def run(source, dest, start, stop, models, expected=None, *, aligned=None):
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    src = check(source, expected, timeout=3600)
    end = min(src["video"], src["audio"]) if stop is None else stop
    if not (
        0 <= start < end <= min(src["video"], src["audio"]) + 0.04
        and 1 <= end - start <= 600
    ):
        raise ValueError("Select 1 to 600 seconds inside both tracks")
    length = end - start
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        root = Path(tmp).resolve()
        args = [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-xerror",
            "-protocol_whitelist",
            "file",
            "-ss",
            str(start),
            "-f",
            "mov",
            "-i",
            str(source.resolve()),
            "-t",
            str(length),
        ]
        if aligned is None:
            pcm = subprocess.check_output(
                args
                + ["-map", "0:a:0", "-ar", "16000", "-ac", "1", "-f", "s16le", "-"],
                timeout=300,
            )
            if abs(len(pcm) / 32000 - length) > 0.12:
                raise ValueError("Truncated audio")
            text, words = recognize(pcm, models)
        else:
            # The source hash was recomputed by check(). No second ASR pass:
            # keep the full recording's lexical context and word boundaries.
            if expected is None or not aligned:
                raise ValueError("Missing full-source evidence")
            words = [
                (round(a - start, 4), round(b - start, 4), w) for a, b, w in aligned
            ]
            text = "".join(w for a, b, w in words)
        (root / "captions.srt").write_text(captions(words, length), encoding="utf-8")
        (root / "transcript.txt").write_text(text + "\n", encoding="utf-8")
        size = 20 if src["width"] >= src["height"] else 12
        vf = (
            "scale=trunc(iw/2)*2:trunc(ih/2)*2,subtitles=captions.srt:"
            f"force_style='FontName=Noto Sans CJK SC,FontSize={size},Outline=1,MarginV=22'"
        )
        matches = (
            embedded_captions(source, start, length, words)
            if aligned is not None
            else 0
        )
        if matches >= 2:
            vf = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
        final = root / "clip.mp4"
        subprocess.run(
            args
            + [
                "-map",
                "0:V:0",
                "-map",
                "0:a:0",
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-vf",
                vf,
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "clip.mp4",
            ],
            cwd=root,
            check=True,
            timeout=3600,
        )
        checked = check(final, timeout=3600)
        if (
            max(abs(checked[k] - length) for k in ("video", "audio")) > 0.15
            or abs(checked["video"] - checked["audio"]) > 0.12
        ):
            raise ValueError("Output duration mismatch")
        if digest(source) != src["sha256"]:
            raise ValueError("Changed input")
        files = ["clip.mp4", "captions.srt", "transcript.txt"]
        report = dict(
            source_sha256=src["sha256"],
            interval=[start, end],
            models=MODELS,
            words=len(words),
            caption_mode="native_and_sidecar" if matches >= 2 else "render_and_sidecar",
            matching_caption_samples=matches,
            output=checked,
            publishable=False,
            sha256={name: digest(root / name) for name in files},
        )
        (root / "checks.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        with zipfile.ZipFile(root / "review.zip", "x") as archive:
            for name in files + ["checks.json"]:
                archive.write(root / name, name)
        with zipfile.ZipFile(root / "review.zip") as archive:
            if archive.testzip() is not None:
                raise ValueError("Damaged archive")
        os.link(root / "review.zip", dest)
    return report


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--models", type=Path, required=True)
    sub = p.add_subparsers(dest="mode", required=True)
    sub.add_parser("prepare")
    clip = sub.add_parser("clip")
    clip.add_argument("source", type=Path)
    clip.add_argument("dest", type=Path)
    clip.add_argument("--start", type=float, default=0.0)
    clip.add_argument("--end", type=float)
    clip.add_argument("--sha256")
    args = p.parse_args()
    if args.mode == "prepare":
        prepare(args.models)
    else:
        print(
            json.dumps(
                run(
                    args.source,
                    args.dest,
                    args.start,
                    args.end,
                    args.models,
                    args.sha256,
                )["output"]
            )
        )


if __name__ == "__main__":
    main()
