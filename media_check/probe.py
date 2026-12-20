"""Local MP4 integrity checks. Requires ffmpeg and ffprobe on PATH."""
import hashlib
import json
from pathlib import Path
import subprocess


def check(path, expected=None, timeout=300):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('regular file required')
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if expected is not None and digest != expected:
        raise ValueError('digest mismatch')
    source = ['-protocol_whitelist', 'file', '-f', 'mov', '-i', str(path.resolve())]
    def run(args):
        return subprocess.run(args, capture_output=True, check=True, timeout=timeout).stdout
    meta = json.loads(run(['ffprobe','-v','error','-show_streams','-of','json', *source]))
    def track(kind):
        found = [s for s in meta['streams'] if s['codec_type']==kind and
                 not s.get('disposition',{}).get('attached_pic')]
        if len(found)!=1 or not 0<float(found[0].get('duration',0))<86400:
            raise ValueError('invalid '+kind+' stream')
        return found[0]
    video, audio = track('video'), track('audio')
    run(['ffmpeg','-nostdin','-v','error','-xerror','-threads','2',*source,
         '-map','0:'+str(video['index']),'-map','0:'+str(audio['index']),'-f','null','-'])
    return dict(width=video['width'],height=video['height'],sha256=digest,
                video=float(video['duration']),audio=float(audio['duration']))
