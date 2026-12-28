"""Shazam public song pages use browser client hints and structured metadata."""
import json
import unittest
from unittest.mock import Mock, patch
import requests

from music_downloader_core import InputError, shazam_tracks


class ShazamHttpTests(unittest.TestCase):
    def setUp(self):
        self.url = "https://www.shazam.com/song/1849450194/hit-the-drums"
        node = {
            "@context": "https://schema.org",
            "@type": "MusicRecording",
            "@id": self.url,
            "name": "Hit the Drums",
            "duration": "PT4M3S",
            "byArtist": "Foynez",
            "genre": "House",
            "datePublished": "2025-11-14",
        }
        self.page = '<script type="application/ld+json">' + json.dumps(node) + "</script>"

    def response(self, status=200, text=None):
        return Mock(status_code=status, text=self.page if text is None else text, url=self.url)

    def test_song_metadata_is_read_with_browser_client_hints(self):
        with patch("requests.get", return_value=self.response()) as get:
            tracks = shazam_tracks(self.url)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(
            (tracks[0].title, tracks[0].artist, tracks[0].duration_ms, tracks[0].genre, tracks[0].released_at),
            ("Hit the Drums", "Foynez", 243000, "House", "2025-11-14"),
        )
        headers = get.call_args.kwargs["headers"]
        self.assertIn("sec-ch-ua", headers)
        self.assertIn("sec-ch-ua-platform", headers)

    def test_http_errors_are_actionable(self):
        with patch("requests.get", return_value=self.response(404, "")):
            with self.assertRaisesRegex(InputError, "not found"):
                shazam_tracks(self.url)
        blocked = self.response(405, "")
        with patch("requests.get", return_value=blocked), patch(
            "curl_cffi.requests.get", return_value=blocked
        ), patch("music_downloader_core.time.sleep"):
            with self.assertRaisesRegex(InputError, "Shazam could not open"):
                shazam_tracks(self.url)

    def test_blocked_plain_http_retries_with_browser_transport(self):
        blocked = self.response(405, "")
        with patch("requests.get", return_value=blocked), patch(
            "curl_cffi.requests.get", return_value=self.response()
        ) as browser_get:
            tracks = shazam_tracks(self.url)
        self.assertEqual(tracks[0].title, "Hit the Drums")
        self.assertEqual(browser_get.call_args.kwargs["impersonate"], "chrome")

    def test_stale_page_for_another_song_is_rejected(self):
        stale = self.page.replace("1849450194", "9999999999")
        with patch("requests.get", return_value=self.response(200, stale)):
            with self.assertRaisesRegex(InputError, "No song details"):
                shazam_tracks(self.url)

    def test_missing_metadata_has_an_actionable_error(self):
        with patch("requests.get", return_value=self.response(200, "<html></html>")):
            with self.assertRaisesRegex(InputError, "No song details"):
                shazam_tracks(self.url)


if __name__ == "__main__":
    unittest.main()
