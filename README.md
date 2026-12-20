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
