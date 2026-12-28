from array import array
import json
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from music_downloader_core import ConfigStore, DownloadManager, LibraryHistory, Track
from music_downloader_ui import repository_root, request_handler
from playlist_store import PlaylistStore


class MusicDownloaderUiApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        root = Path(self.temporary_directory.name)
        self.library = root / "Music"
        self.library.mkdir()
        self.audio = self.library / "Artista - Canzone.mp3"
        self.audio.write_bytes(b"ID3-test-audio-content")
        self.config = ConfigStore(root / "settings.json")
        self.config.save({
            "download_dir": str(self.library),
            "github_repository": "example/project",
            "language": "it",
            "audio_format": "flac",
        })
        self.history = LibraryHistory(root / "history.json")
        self.entry = self.history.record(
            self.audio, Track(title="Canzone", artist="Artista"), "text", "mp3", "playlist"
        )
        self.manager = DownloadManager(self.history)
        self.manager.catalog_match = lambda track: None
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            request_handler(self.config, self.manager, self.history),
        )
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def test_history_archive_and_restore_endpoint(self) -> None:
        result = self.post_json("/api/history/archive", {"ids": [self.entry["id"]], "archived": True})
        self.assertTrue(result["entries"][0]["archived"])
        self.assertTrue(self.get_json("/api/history")["entries"][0]["archived"])
        self.assertTrue(self.audio.is_file())
        result = self.post_json("/api/history/archive", {"ids": [self.entry["id"]], "archived": False})
        self.assertFalse(result["entries"][0]["archived"])

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.temporary_directory.cleanup()

    def get_json(self, path: str) -> dict:
        with urlopen(self.base_url + path, timeout=3) as response:
            return json.load(response)

    def post_json(self, path: str, payload: dict) -> dict:
        request = Request(
            self.base_url + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=3) as response:
            return json.load(response)

    def test_download_flow_script_is_served(self) -> None:
        with urlopen(self.base_url + "/download_flow.js", timeout=3) as response:
            body = response.read().decode()
        self.assertIn("shouldStartAfterPaste", body)

    def test_config_history_and_scan_endpoints(self) -> None:
        self.assertEqual(self.get_json("/api/config")["settings"]["language"], "it")
        self.assertEqual(self.get_json("/api/history")["entries"][0]["label"], "Artista — Canzone")
        scan = self.post_json("/api/scan-library", {"directory": str(self.library)})["library"]
        self.assertEqual((scan["total"], scan["tracked"]), (1, 1))

    def test_preview_endpoint_parses_exporter_csv_and_marks_existing(self) -> None:
        preview = self.post_json("/api/preview", {
            "source": "text",
            "filename": "export.csv",
            "tracks": "Artist Name(s),Track Name\nArtista,Canzone\n",
            "output_dir": str(self.library),
        })["preview"]
        self.assertEqual(preview["total"], 1)
        self.assertEqual(preview["tracks"][0]["title"], "Canzone")
        self.assertTrue(preview["tracks"][0]["existing"])

    def test_background_library_scan_reports_progress_and_imports(self) -> None:
        task = self.post_json("/api/library/start", {"directory": str(self.library)})["task"]
        for _ in range(100):
            task = self.get_json("/api/library/task")["task"]
            if task["state"] != "running":
                break
            time.sleep(.01)
        self.assertEqual(task["state"], "ready")
        self.assertEqual(task["summary"]["total"], 1)
        self.assertTrue(self.get_json("/api/history")["entries"][0]["needs_review"])

    def test_media_endpoint_supports_byte_ranges_for_seeking(self) -> None:
        request = Request(
            f"{self.base_url}/api/media?id={self.entry['id']}",
            headers={"Range": "bytes=4-7"},
        )
        with urlopen(request, timeout=3) as response:
            self.assertEqual(response.status, 206)
            self.assertEqual(response.headers["Content-Range"], "bytes 4-7/22")
            self.assertEqual(response.read(), b"test")

    def test_waveform_endpoint_returns_real_normalized_peaks_and_caches_decoding(self) -> None:
        samples = array("h", [0, 1000, -2000, 3000, -4000] * 200)
        decoded = subprocess.CompletedProcess([], 0, samples.tobytes(), b"")
        with patch("music_downloader_ui.ffmpeg_path", return_value="ffmpeg"), patch(
            "music_downloader_ui.subprocess.run", return_value=decoded
        ) as decode:
            first = self.get_json(f"/api/waveform?id={self.entry['id']}")["waveform"]["peaks"]
            second = self.get_json(f"/api/waveform?id={self.entry['id']}")["waveform"]["peaks"]
        self.assertEqual(decode.call_count, 1)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 180)
        self.assertEqual(max(first), 1)
        self.assertTrue(all(0 <= peak <= 1 for peak in first))
        command = decode.call_args.args[0]
        self.assertIn(str(self.audio.resolve()), command)
        self.assertIn("pcm_s16le", command)

    def test_media_endpoint_rejects_unknown_history_item(self) -> None:
        with self.assertRaises(HTTPError) as error:
            urlopen(f"{self.base_url}/api/media?id=unknown", timeout=3)
        self.assertEqual(error.exception.code, 404)

    def test_folder_picker_endpoint_returns_native_selection(self) -> None:
        with patch("music_downloader_ui.choose_destination_folder", return_value=str(self.library)):
            selected = self.post_json("/api/pick-folder", {"current": "/tmp"})
        self.assertEqual(selected["path"], str(self.library))

    def test_watchlist_endpoints_save_check_and_download_to_subfolder(self) -> None:
        saved = self.post_json("/api/watchlists/save", {
            "playlists": [{
                "name": "Road Trip",
                "url": "https://www.youtube.com/playlist?list=PL123",
                "folder": "Road Trip",
                "enabled": True,
            }],
            "interval_minutes": 30,
            "rights_confirmed": True,
        })["watchlists"]
        self.assertEqual(saved["interval_minutes"], 30)
        self.assertTrue(saved["rights_confirmed"])
        entry = saved["playlists"][0]
        self.assertEqual((entry["name"], entry["source"], entry["folder"]), ("Road Trip", "youtube", "Road Trip"))
        stored = self.config.load()
        self.assertEqual(stored["watchlist_interval_minutes"], "30")
        self.assertEqual(stored["watchlist_rights_confirmed"], "true")
        self.assertEqual(json.loads(stored["watched_playlists"])[0]["folder"], "Road Trip")

        with self.assertRaises(HTTPError) as error:
            self.post_json("/api/watchlists/save", {
                "playlists": [{"url": "https://open.spotify.com/track/abc123"}],
                "rights_confirmed": True,
            })
        self.assertEqual(error.exception.code, 400)

        downloaded = []

        def fake_tracks(payload, allow_prepared=True):
            return [Track(
                title="Song",
                artist="Artist",
                direct_url="https://www.youtube.com/watch?v=song",
            )]

        def fake_download(job_id, track, output_directory, payload):
            output_directory.mkdir(parents=True, exist_ok=True)
            path = output_directory / f"{track.artist} - {track.title}.mp3"
            path.write_bytes(b"ID3-test-audio-content")
            downloaded.append(path)
            return path

        self.manager._tracks_for_payload = fake_tracks  # type: ignore[method-assign]
        self.manager._download_track = fake_download  # type: ignore[method-assign]
        started = self.post_json("/api/watchlists/check", {})["watchlists"]
        self.assertIn(started["task"]["state"], {"running", "ready"})
        for _ in range(150):
            snapshot = self.get_json("/api/watchlists")["watchlists"]
            if not snapshot["checking"] and snapshot["task"]["state"] != "running":
                break
            time.sleep(0.02)
        else:
            self.fail("Watchlist check did not finish")
        self.assertEqual(snapshot["task"]["state"], "ready")
        self.assertEqual(snapshot["task"]["results"][0]["status"], "updated")
        self.assertEqual(snapshot["playlists"][0]["state"]["last_status"], "updated")
        expected = (self.library / "Road Trip" / "Artist - Song.mp3").resolve()
        self.assertTrue(expected.is_file())
        self.assertEqual([path.resolve() for path in downloaded], [expected])

        # A second check with the same playlist adds no new download.
        self.post_json("/api/watchlists/check", {})["watchlists"]
        for _ in range(150):
            snapshot = self.get_json("/api/watchlists")["watchlists"]
            if not snapshot["checking"] and snapshot["task"]["state"] != "running":
                break
            time.sleep(0.02)
        self.assertEqual(snapshot["playlists"][0]["state"]["last_status"], "up_to_date")
        self.assertEqual(len(downloaded), 1)
        self.assertEqual(self.post_json("/api/watchlists/stop", {})["watchlists"]["checking"], False)

    def test_library_organize_by_year_endpoint_moves_unfiled_audio(self) -> None:
        response = self.post_json("/api/library/organize-by-year", {"directory": str(self.library)})
        self.assertEqual(response["result"]["moved"], 1)
        moved = self.library / str(datetime.now().year) / "Artista - Canzone.mp3"
        self.assertTrue(moved.is_file())
        self.assertFalse(self.audio.exists())
        stored = next(
            item for item in self.get_json("/api/history")["entries"] if item["id"] == self.entry["id"]
        )
        self.assertEqual(Path(stored["path"]), moved.resolve())

    def test_watchlist_organize_by_year_endpoint_moves_files_and_updates_manifest(self) -> None:
        saved = self.post_json("/api/watchlists/save", {
            "playlists": [{
                "name": "ape",
                "url": "https://www.youtube.com/playlist?list=PL999",
                "folder": "_inbox/ape",
                "year_folders": True,
            }],
            "rights_confirmed": True,
        })["watchlists"]
        playlist = saved["playlists"][0]
        self.assertTrue(playlist["year_folders"])
        inbox = self.library / "_inbox" / "ape"
        inbox.mkdir(parents=True)
        audio = inbox / "Artist - Old.mp3"
        audio.write_bytes(b"audio")
        (inbox / "Artist - Old.dj.json").write_text("{}", encoding="utf-8")
        entry = self.history.record(
            audio, Track(title="Old", artist="Artist", released_at="2006-05-01"),
            "beatport", "mp3", playlist["id"],
        )
        response = self.post_json("/api/watchlists/organize-by-year", {"id": playlist["id"]})
        self.assertEqual(response["result"]["moved"], 1)
        self.assertEqual(response["result"]["by_year"], {"2006": 1})
        moved = self.library / "2006" / "Artist - Old.mp3"
        self.assertTrue(moved.is_file())
        self.assertFalse(audio.exists())
        self.assertTrue((self.library / "2006" / "Artist - Old.dj.json").is_file())
        stored = next(
            item for item in self.get_json("/api/history")["entries"] if item["id"] == entry["id"]
        )
        self.assertEqual(Path(stored["path"]), moved.resolve())
        self.assertTrue((self.library / "_playlists" / "ape.m3u8").is_file())
        manifest = PlaylistStore(Path(self.temporary_directory.name) / "playlists.json").tracks(playlist["id"])
        self.assertEqual([Path(item["path"]) for item in manifest], [moved.resolve()])

    def test_watchlist_rekordbox_sync_endpoint_uses_cumulative_playlist(self) -> None:
        saved = self.post_json("/api/watchlists/save", {
            "playlists": [{
                "name": "ape",
                "url": "https://www.youtube.com/playlist?list=PL998",
                "folder": "_inbox/ape",
                "year_folders": True,
            }],
            "rights_confirmed": True,
        })["watchlists"]
        playlist = saved["playlists"][0]
        year_folder = self.library / "2006"
        year_folder.mkdir(parents=True)
        audio = year_folder / "Artist - Old.mp3"
        audio.write_bytes(b"audio")
        PlaylistStore(Path(self.temporary_directory.name) / "playlists.json").record(
            playlist["id"], "ape", self.library,
            [{"key": "track:artist old", "title": "Old", "artist": "Artist", "path": str(audio)}],
        )
        with patch("music_downloader_core.sync_playlist_to_rekordbox", return_value={
            "status": "updated", "message": "DONE.", "added": 1, "removed": 0,
            "unchanged": 0, "not_in_collection": [], "missing_files": [],
        }) as sync:
            response = self.post_json("/api/watchlists/rekordbox-sync", {"id": playlist["id"]})
        self.assertEqual(response["result"]["status"], "updated")
        sync.assert_called_once()
        cumulative = self.library / "_playlists" / "ape.m3u8"
        self.assertTrue(cumulative.is_file())
        self.assertIn("../2006/Artist - Old.mp3", cumulative.read_text(encoding="utf-8-sig"))
        self.assertEqual(response["watchlists"]["playlists"][0]["state"]["last_rekordbox_status"], "updated")

    def test_watchlist_check_requires_rights_confirmation(self) -> None:
        self.post_json("/api/watchlists/save", {
            "playlists": [{
                "name": "Mix",
                "url": "https://www.youtube.com/playlist?list=PL123",
            }],
            "rights_confirmed": False,
        })
        with self.assertRaises(HTTPError) as error:
            self.post_json("/api/watchlists/check", {})
        self.assertEqual(error.exception.code, 400)
        payload = json.loads(error.exception.read().decode())
        self.assertIn("rights or permission", payload["error"])

    def test_repository_root_is_found_from_nested_desktop_project(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            (root / ".git").mkdir()
            nested = root / "desktop-downloader" / "web"
            nested.mkdir(parents=True)
            self.assertEqual(repository_root(nested), root)

    def test_job_control_endpoints_pause_resume_and_stop_an_active_job(self) -> None:
        ready = threading.Event()
        release = threading.Event()

        def gated_download(job_id, track, output_directory, payload):
            self.manager._checkpoint(job_id)
            ready.set()
            while not release.is_set():
                self.manager._checkpoint(job_id)
                time.sleep(0.02)
            path = Path(output_directory) / f"{track.artist} - {track.title}.mp3"
            path.write_bytes(b"audio")
            return path

        self.manager._tracks_for_payload = lambda payload, allow_prepared=True: [  # type: ignore[method-assign]
            Track(title="One", artist="A"),
            Track(title="Two", artist="B"),
        ]
        self.manager._download_track = gated_download  # type: ignore[method-assign]
        job = self.post_json("/api/download", {
            "source": "text",
            "tracks": "A - One\nB - Two",
            "output_dir": str(self.library),
            "rights_confirmed": True,
        })["job"]
        self.assertTrue(ready.wait(timeout=2))
        paused = self.post_json("/api/job/pause", {"id": job["id"]})["job"]
        self.assertEqual(paused["state"], "paused")
        resumed = self.post_json("/api/job/resume", {"id": job["id"]})["job"]
        self.assertEqual(resumed["state"], "downloading")
        stopped = self.post_json("/api/job/stop", {"id": job["id"]})["job"]
        self.assertEqual(stopped["message"], "Stopping…")
        for _ in range(100):
            snapshot = self.get_json(f"/api/job?id={job['id']}")["job"]
            if snapshot["state"] == "stopped":
                break
            time.sleep(0.02)
        else:
            self.fail("Stopped job did not settle")
        self.assertEqual(snapshot["state"], "stopped")

    def test_job_control_endpoints_reject_unknown_jobs(self) -> None:
        with self.assertRaises(HTTPError) as error:
            self.post_json("/api/job/pause", {"id": "missing"})
        self.assertEqual(error.exception.code, 400)

    def test_search_endpoint_returns_youtube_hits(self) -> None:
        hits = [{
            "title": "Happy Clappers - I Believe (Original Mix)",
            "channel": "Ministry Vaults",
            "duration": 435,
            "duration_ms": 435000,
            "duration_label": "7:15",
            "url": "https://www.youtube.com/watch?v=original",
        }]
        with patch("music_downloader_core.search_youtube", return_value=hits) as search:
            payload = self.post_json("/api/search", {"artist": "Happy Clappers", "title": "I Believe"})
        self.assertEqual(payload["search"]["query"], "Happy Clappers - I Believe")
        self.assertEqual(payload["search"]["results"], hits)
        search.assert_called_once()

    def test_frontend_javascript_parses_and_defines_source_handlers(self) -> None:
        app_js = Path(__file__).resolve().parents[1] / "web" / "app.js"
        source = app_js.read_text(encoding="utf-8")
        self.assertIn("async function startDownload(event)", source)
        self.assertIn("async function searchYouTube()", source)
        self.assertIn("flow.preparedTracksForPayload(state, url)", source)
        self.assertIn("download_flow.js", (app_js.with_name("index.html")).read_text(encoding="utf-8"))
        self.assertNotRegex(source, r'return message\(t\("previewFirst"\)')
        self.assertIn("queueOrStartPastedUrl", source)
        flow_source = app_js.with_name("download_flow.js").read_text(encoding="utf-8")
        self.assertIn("state.selectedSearch.title", flow_source)
        self.assertNotRegex(
            source,
            r"prepared_tracks:[\s\S]*artist: artist \|\| state\.selectedSearch\.channel",
        )
        self.assertIn('card.addEventListener("click", () => setSource(card.dataset.source))', source)
        self.assertIn('/api/watchlists/check', source)
        self.assertIn('function renderWatchlists()', source)
        index_html = app_js.with_name("index.html").read_text(encoding="utf-8")
        self.assertIn('data-page-tab="playlists"', index_html)
        self.assertIn('id="page-playlists"', index_html)
        self.assertNotIn('data-settings-tab="playlists"', index_html)
        self.assertIn('id="playlist-folder-section"', index_html)
        self.assertIn('id="single-folder"', index_html)
        self.assertIn('id="stop-download-main"', index_html)
        self.assertIn('id="player-song-select"', index_html)
        self.assertIn('id="player-stop"', index_html)
        self.assertIn("single_folder: singleFolder", source)
        self.assertIn("playlist_folder: singleFolder", source)
        self.assertIn('$("#stop-download-main").addEventListener("click", requestStopDownload)', source)
        self.assertIn("function playDownloadedEntry(entryId)", source)
        self.assertIn('$("#player-song-select").addEventListener("change"', source)
        self.assertIn('$("#player-stop").addEventListener("click", stopPlayerPlayback)', source)
        node = shutil.which("node")
        if not node:
            for candidate in ("/opt/homebrew/bin/node", "/usr/local/bin/node"):
                if Path(candidate).is_file():
                    node = candidate
                    break
        self.assertIsNotNone(node, "Node.js is required to check the frontend scripts")
        for script in (app_js, app_js.with_name("download_flow.js"), app_js.with_name("settings.js")):
            result = subprocess.run([node, "--check", str(script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        flow_test = subprocess.run(
            [node, str(Path(__file__).with_name("test_download_flow.js"))],
            capture_output=True,
            text=True,
        )
        self.assertEqual(flow_test.returncode, 0, flow_test.stderr or flow_test.stdout)
        playlist_test = subprocess.run(
            [node, str(Path(__file__).with_name("test_playlist_ui.js"))],
            capture_output=True,
            text=True,
        )
        self.assertEqual(playlist_test.returncode, 0, playlist_test.stderr or playlist_test.stdout)


if __name__ == "__main__":
    unittest.main()
