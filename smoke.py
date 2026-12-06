"""Validate a synthetic MP4 and hand it off without publishing runtime files."""
import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

API = "https://api.github.com"
UPLOAD = "https://uploads.github.com"


class PilotFailure(Exception):
    pass


@contextmanager
def phase(code):
    """Expose only a numeric phase and coarse HTTP error in Action annotations."""
    try:
        yield
    except HTTPError as error:
        reason = {401: 1, 403: 3, 404: 4, 422: 5}.get(error.code, 9)
        raise PilotFailure(code + reason) from None
    except Exception:
        raise PilotFailure(code) from None


class FixedHostHandler(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise RuntimeError("Unexpected redirect")


def request(url, token, *, body=None, content_type="application/json"):
    if urlsplit(url).netloc not in {"api.github.com", "uploads.github.com"}:
        raise ValueError("Unexpected GitHub API host")
    query = Request(url, data=body, headers={
        "User-Agent": "synthetic-media-handoff",
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "Content-Type": content_type,
    })
    with build_opener(FixedHostHandler()).open(query, timeout=45) as response:
        return json.load(response)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_media(video):
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height",
         "-of", "json", str(video)], check=True, capture_output=True, timeout=15,
    )
    streams = json.loads(probe.stdout)["streams"]
    if not any(s.get("codec_type") == "audio" for s in streams):
        raise ValueError("Missing audio")
    if not any((s.get("codec_type"), s.get("width"), s.get("height")) == ("video", 640, 360)
               for s in streams):
        raise ValueError("Unexpected video dimensions")
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(video), "-f", "null", "-"],
                   check=True, capture_output=True, timeout=25)


def run():
    with phase(10):
        target = os.environ["PILOT_TARGET"].strip()
        ref = os.environ["PILOT_REF"].strip()
        token = os.environ["PILOT_TOKEN"].strip()
        if not re.fullmatch(r"[A-Za-z0-9-]+/ly-split-pilot-private-[0-9]+", target):
            raise ValueError("Only the designated private fixture repository is supported")
        if not re.fullmatch(r"[0-9a-f]{40}", ref) or not token:
            raise ValueError("A pinned worker revision and test token are required")
    repo_url = f"{API}/repos/{target}"
    with phase(20):
        repo = request(repo_url, token)
        if repo.get("private") is not True or repo.get("full_name", "").lower() != target.lower():
            raise ValueError("Upload target must remain private")
    with phase(30):
        source = request(repo_url + "/contents/worker.py?" + urlencode({"ref": ref}), token)
        worker = base64.b64decode(source["content"], validate=False)
    run_id = str(int(os.environ["GITHUB_RUN_ID"]))
    attempt = str(int(os.environ["GITHUB_RUN_ATTEMPT"]))
    tag = f"pilot-{run_id}-{attempt}"
    with TemporaryDirectory() as scratch:
        directory = Path(scratch)
        (directory / "worker.py").write_bytes(worker)
        child_env = {key: os.environ[key] for key in ("PATH", "LANG") if key in os.environ}
        with phase(40), (directory / "diagnostic.txt").open("wb") as log:
            result = subprocess.run([sys.executable, "worker.py"], cwd=directory, env=child_env,
                                    stdout=log, stderr=log, timeout=60)
        video = directory / "sample.mp4"
        if result.returncode == 0:
            with phase(50):
                verify_media(video)
        payload = json.dumps({"tag_name": tag, "target_commitish": ref,
                              "name": "Synthetic media handoff", "prerelease": True}).encode()
        with phase(60):
            release = request(repo_url + "/releases", token, body=payload)
        assets = [directory / "diagnostic.txt"]
        if result.returncode == 0:
            manifest = dict(run=run_id, attempt=attempt, sha256=sha256(video),
                            bytes=video.stat().st_size, synthetic=True)
            (directory / "manifest.json").write_text(json.dumps(manifest))
            assets.extend([video, directory / "manifest.json"])
        with phase(70):
            for asset in assets:
                response = request(f"{UPLOAD}/repos/{target}/releases/{release['id']}/assets?"
                                   + urlencode({"name": asset.name}),
                                   token, body=asset.read_bytes(), content_type="application/octet-stream")
                if response.get("state") != "uploaded" or response.get("size") != asset.stat().st_size:
                    raise ValueError("Private asset upload not verified")
        if result.returncode:
            raise PilotFailure(40)


if __name__ == "__main__":
    try:
        run()
    except PilotFailure as error:
        print("FAIL", flush=True)
        sys.exit(error.args[0])
    except Exception:
        print("FAIL", flush=True)
        sys.exit(1)
    print("OK", flush=True)
