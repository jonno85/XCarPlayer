"""Browser aborts during media streaming are expected, not server errors."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from music_downloader_ui import request_handler


class MediaStreamTests(unittest.TestCase):
    def handler(self, headers=None):
        cls = request_handler(Mock(), Mock(), Mock())
        handler = cls.__new__(cls)
        handler.headers = headers or {}
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.send_error = Mock()
        handler.wfile = io.BytesIO()
        return handler

    def test_disconnected_browser_does_not_raise(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'song.mp3'
            path.write_bytes(b'audio')
            for error in (BrokenPipeError(), ConnectionResetError()):
                with self.subTest(error=type(error).__name__):
                    handler = self.handler()
                    handler.wfile = Mock()
                    handler.wfile.write.side_effect = error
                    handler._serve_media(path)
                    handler.send_error.assert_not_called()

    def test_suffix_and_invalid_ranges(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'song.mp3'
            path.write_bytes(b'0123456789')
            handler = self.handler({'Range':'bytes=-3'})
            handler._serve_media(path)
            self.assertEqual(handler.wfile.getvalue(), b'789')
            for value in ('bytes=10-', 'bytes=5-2', 'bytes=0-1,4-5', 'bytes=-0'):
                handler = self.handler({'Range':value})
                handler._serve_media(path)
                handler.send_error.assert_called_once_with(416)
