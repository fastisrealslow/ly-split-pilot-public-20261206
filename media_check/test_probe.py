import subprocess
import tempfile
from pathlib import Path
import unittest
from probe import check


class TestMedia(unittest.TestCase):
    def test_streams(self):
        with tempfile.TemporaryDirectory() as work:
            path=Path(work)/'sample.mp4'
            for shape in ['320x180','180x320','256x256']:
                cmd=['ffmpeg','-nostdin','-loglevel','error','-y','-f','lavfi','-i','testsrc2=s='+shape+':d=1']
                subprocess.run(cmd+['-f','lavfi','-i','sine=d=1',str(path)],check=True)
                result=check(path)
                self.assertEqual(shape, f"{result['width']}x{result['height']}")
                self.assertAlmostEqual(result['audio'],result['video'],delta=.1)
                with self.assertRaises(ValueError):
                    check(path,'0'*64)
                path.write_bytes(path.read_bytes()[:100])
                with self.assertRaises((ValueError,subprocess.CalledProcessError)):
                    check(path)
                subprocess.run(cmd+[str(path)],check=True)
                with self.assertRaises(ValueError):
                    check(path)
