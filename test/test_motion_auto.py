"""Run with the studio Python (Pillow and NumPy), no desktop or network required."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from PIL import Image, ImageDraw

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/blender-character-decision-loop/assets/project/studio'))
from unittest.mock import patch
from auto_motion import capture_window, wait_window
from window_frames import verify


class WindowTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root/'window'
        self.folder.mkdir()

    def frame(self, number, value, shift=0):
        im = Image.new('L',(500,260),50)
        draw = ImageDraw.Draw(im)
        draw.rectangle((5+shift,1,30+shift,6),fill=230)
        draw.text((334,220),str(value),anchor='mm',font_size=17,fill=235)
        im.save(self.folder/f'{number:04}.png')

    def test_timeline_freeze_and_menu(self):
        for f in range(1,193):
            self.frame(f,f)
        self.assertEqual(verify(self.folder)['tested'],192)
        self.frame(84,83)
        self.frame(151,151,shift=1)
        with self.assertRaises(ValueError):
            verify(self.folder)
        errors = json.loads((self.root/'window-frames.json').read_text())['errors']
        self.assertEqual([e['frame'] for e in errors],[84,151])
        self.assertEqual(errors[0]['displayed'],'83')
        self.assertTrue(errors[1]['menu_changed'])

    def test_missing_images_recover_once(self):
        calls = []
        def encode(directory,kind):
            if directory == self.root:
                with self.assertRaises(ValueError):
                    verify(self.folder)
                raise subprocess.CalledProcessError(1,'encode')
            directory.mkdir()
            for suffix in ['mp4','jpg']:
                (directory/('blender-window.'+suffix)).write_bytes(b'verified')
        self.assertEqual(capture_window(self.root,calls.append,encode),'retry')
        self.assertEqual(calls,[False,True])
        self.assertEqual((self.root/'blender-window.mp4').read_bytes(),b'verified')
        self.assertTrue((self.root/'window-frames.json').exists())

    def test_session_change_preserves_process(self):
        marker = self.root/'window-paused.txt'
        marker.write_text('Session changed', encoding='utf8')
        with patch('auto_motion.subprocess.Popen') as launch:
            process = launch.return_value
            process.poll.return_value = None
            with self.assertRaisesRegex(RuntimeError,'Session changed'):
                wait_window(['blender'],{},marker)
            process.kill.assert_not_called()
            process.terminate.assert_not_called()

    def test_no_retry_for_codec_error(self):
        calls = []
        def fail(directory,kind):
            raise subprocess.CalledProcessError(1,'ffmpeg')
        with self.assertRaises(subprocess.CalledProcessError):
            capture_window(self.root,calls.append,fail)
        self.assertEqual(calls,[False])


if __name__ == '__main__':
    unittest.main()
