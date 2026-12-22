# MP4 stream checker

A standalone local MP4 checker for Python 3.11+ with FFmpeg and FFprobe on PATH.
It validates the expected SHA-256 when supplied, requires one video and one
audio stream, decodes both tracks and returns dimensions, durations and digest.
Use it with trusted local files. It does not upload media or require a token.

```python
from media_check.probe import check
report = check("sample.mp4")
print(report["width"], report["height"])
```

Run the test suite with `python3 -m unittest discover -s media_check`.
CI generates synthetic test streams. No private repository access is needed.

## Local Mandarin clip tool

Python 3.11, FFmpeg with libass, FFprobe and Noto Sans CJK SC are required.
From the unpacked directory, prepare the CPU models once.

```sh
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
python -m pip install qwen-asr==0.0.6 jieba==0.42.1
python -m media_check.finish --models ./models prepare
python -m media_check.finish --models ./models clip input.mp4 review.zip --start 7.2 --end 38.1
```

Use the default PyPI index for torch and torchaudio on macOS.
The clip command reads only local media. Specify a previously selected
1–600 second interval in seconds. Optional --sha256 checks the source.
The command preserves the original framing and adds Chinese subtitles.
It writes an exclusive ZIP with clip.mp4, captions.srt, transcript.txt
and checks.json after decoding both tracks and checking duration and hashes.
A review package has no publishing approval. No account, publishing or inventory integration is included.
The release contains software only. The CI smoke test uses the public Mandarin
audio example from [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR), not user material.

## Automatic interview excerpt

Install yt-dlp for public Bilibili pages. After preparing the speech models,
run python -m media_check.pipeline --models ./models --output review.zip URL
with a permitted public interview page. The pipeline reads the whole source,
chooses a contiguous passage, and saves the timed source transcript plus a
review clip. Output is for review only. Do not distribute the source archive.

The release acceptance run uses a public interview with no credentials and
stores only a sealed temporary test archive. No publishing is performed.
Daily processing is opt-in on a dedicated isolated Linux worker with pinned
models in /opt/media/models and an access-controlled persistent spool.
Only an approved URL in a .url file under /opt/media/spool/ready may be claimed.
A claimed URL is held even after a failure for explicit reconciliation.
Completed archives stay on the worker. Enable DEDICATED_MEDIA_READY only
after the consumer is ready and the previous queue stops claiming those jobs.

With Tesseract and chi_sim installed, automatic processing samples the
source for synchronized Chinese text. Two distinct matching caption lines
switch the renderer to sidecar-only mode. Review the result before use.
