import json
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from music_downloader_core import (
    ConfigStore,
    DownloadManager,
    LibraryHistory,
    Track,
    WatchlistState,
    WatchlistTasks,
    normalize_watched_playlists,
    watchlist_download_payload,
)
from library_metadata import organize_inbox_by_year, organize_library_by_year, read_tags
from playlist_store import PlaylistStore, write_playlist_file
from rekordbox_sync import sync_playlist_to_rekordbox


class YearFolderAndWatchlistTests(unittest.TestCase):
    def test_config_round_trips_year_folders_and_rbsync_settings(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            store = ConfigStore(root / "settings.json")
            saved = store.save({
                "download_dir": str(root / "Music"),
                "github_repository": "example/project",
                "year_folders": "true",
                "year_month_folders": "true",
                "rekordbox_sync_enabled": "true",
                "rbsync_command": "/opt/rbsync",
                "rbsync_allow_untested": "true",
                "watched_playlists": json.dumps([{
                    "name": "ape",
                    "url": "https://www.youtube.com/playlist?list=PL123",
                    "folder": "_inbox/ape",
                    "year_folders": True,
                }]),
            })
            self.assertEqual(saved["year_folders"], "true")
            self.assertEqual(saved["year_month_folders"], "false")
            self.assertEqual(saved["rekordbox_sync_enabled"], "true")
            self.assertEqual(saved["rbsync_command"], "/opt/rbsync")
            self.assertEqual(saved["rbsync_allow_untested"], "true")
            playlist = json.loads(saved["watched_playlists"])[0]
            self.assertTrue(playlist["year_folders"])
            self.assertEqual(store.load(), saved)

    def test_watchlist_payload_uses_year_folders_and_keeps_playlist_id(self) -> None:
        payload = watchlist_download_payload(
            {"id": "ape", "name": "ape", "source": "youtube", "url": "https://www.youtube.com/playlist?list=PL1",
             "folder": "_inbox/ape", "year_folders": True},
            {"download_dir": "/music", "audio_format": "mp3", "year_month_folders": "true"},
            [Track(title="Song", artist="Artist", released_at="2006-05-01")],
        )
        self.assertTrue(payload["year_folders"])
        self.assertFalse(payload["year_month_folders"])
        self.assertEqual(payload["playlist_id"], "ape")
        self.assertEqual(payload["inbox_folder"], "_inbox/ape")

    def test_year_folders_download_saves_under_library_year_and_parent_playlist(self) -> None:
        class FakeDownloadManager(DownloadManager):
            def _tracks_for_payload(self, payload, allow_prepared=True):
                return [
                    Track(title="Old", artist="Artist", released_at="2006-05-01"),
                    Track(title="New", artist="Artist", released_at="2026-02-02"),
                    Track(title="Unknown", artist="Artist"),
                ]

            def _download_track(self, job_id, track, output_directory, payload):
                path = output_directory / f"{track.artist} - {track.title}.mp3"
                path.write_bytes(b"audio")
                return path

        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            music = root / "music"
            manager = FakeDownloadManager(LibraryHistory(root / "history.json"))
            job = manager.create({
                "source": "text",
                "tracks": "Artist - Old\nArtist - New\nArtist - Unknown",
                "output_dir": str(music),
                "inbox_folder": "_inbox/ape",
                "rights_confirmed": True,
                "audio_format": "mp3",
                "rekordbox_playlist": True,
                "year_folders": True,
                "playlist_name": "ape",
            })
            for _ in range(300):
                job = manager.snapshot(job["id"])
                if job["state"] in {"complete", "failed", "stopped"}:
                    break
                __import__("time").sleep(0.01)
            self.assertEqual(job["state"], "complete")
            self.assertTrue((music / "2006" / "Artist - Old.mp3").is_file())
            self.assertTrue((music / "2026" / "Artist - New.mp3").is_file())
            self.assertTrue((music / str(datetime.now().year) / "Artist - Unknown.mp3").is_file())
            self.assertFalse((music / "_inbox" / "ape").exists())
            self.assertEqual(Path(job["output_dir"]).resolve(), (music / "_playlists").resolve())
            self.assertTrue((music / "_playlists" / "ape.m3u8").is_file())
            history = manager.history.entries()
            self.assertTrue(all(entry["playlist_id"] == job["id"] for entry in history))
            self.assertTrue(all("path" in item for item in job["items"]))

    def test_watchlist_manifest_is_cumulative_and_batch_file_has_latest_additions(self) -> None:
        class FakeManager:
            def __init__(self) -> None:
                self.tracks = []
                self.history = None
                self.jobs = {}

            def _tracks_for_payload(self, payload, allow_prepared=True):
                return list(self.tracks)

            def create(self, payload):
                out = Path(payload["output_dir"])
                items = []
                for item in payload["prepared_tracks"]:
                    released = item.get("released_at") or ""
                    year = released[:4] if released else str(datetime.now().year)
                    folder = out / year
                    folder.mkdir(parents=True, exist_ok=True)
                    path = folder / f"{item.get('artist', '')} - {item['title']}.mp3"
                    path.write_bytes(b"audio")
                    items.append({
                        "label": item["title"], "status": "downloaded", "media_id": "",
                        "path": str(path), "released_at": released,
                    })
                completed = len(items)
                job = {
                    "id": f"job-{len(self.jobs) + 1}", "state": "complete",
                    "completed": completed, "existing": 0, "failed": 0, "items": items,
                    "message": "Finished.", "total": completed,
                }
                self.jobs[job["id"]] = job
                return dict(job)

            def snapshot(self, job_id):
                return dict(self.jobs[job_id])

            def stop(self, job_id):
                pass

        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            music = root / "Music"
            store = ConfigStore(root / "settings.json")
            store.save({"download_dir": str(music), "github_repository": "example/project"})
            manager = FakeManager()
            tasks = WatchlistTasks(
                store,
                manager,
                WatchlistState(root / "watchlist_state.json"),
                playlist_store=PlaylistStore(root / "playlists.json"),
            )
            tasks.save_configuration([{
                "id": "ape",
                "name": "ape",
                "url": "https://www.youtube.com/playlist?list=PL123",
                "folder": "_inbox/ape",
                "year_folders": True,
            }], rights_confirmed=True)

            manager.tracks = [
                Track(title="One", artist="Artist", direct_url="https://youtu.be/one", released_at="2006-05-01"),
                Track(title="Two", artist="Artist", direct_url="https://youtu.be/two", released_at="2026-02-02"),
            ]
            first = tasks.check_now()[0]
            self.assertEqual(first["status"], "updated")
            cumulative = music / "_playlists" / "ape.m3u8"
            batch = music / "_playlists" / "ape - new.m3u8"
            self.assertTrue(cumulative.is_file())
            self.assertTrue(batch.is_file())
            contents = cumulative.read_text(encoding="utf-8-sig")
            self.assertIn("../2006/Artist - One.mp3", contents)
            self.assertIn("../2026/Artist - Two.mp3", contents)
            self.assertEqual(
                batch.read_text(encoding="utf-8-sig"),
                "#EXTM3U\n../2006/Artist - One.mp3\n../2026/Artist - Two.mp3\n",
            )

            manager.tracks.append(
                Track(title="Three", artist="Artist", direct_url="https://youtu.be/three", released_at="2008-07-07")
            )
            second = tasks.check_now()[0]
            self.assertEqual(second["status"], "updated")
            contents = cumulative.read_text(encoding="utf-8-sig")
            self.assertIn("../2006/Artist - One.mp3", contents)
            self.assertIn("../2026/Artist - Two.mp3", contents)
            self.assertIn("../2008/Artist - Three.mp3", contents)
            self.assertEqual(
                [line for line in batch.read_text(encoding="utf-8-sig").splitlines() if not line.startswith("#")],
                ["../2008/Artist - Three.mp3"],
            )
            state_entry = tasks.state.entry("ape")
            self.assertEqual(state_entry["playlist_path"], str(cumulative))
            self.assertEqual(state_entry["new_playlist_path"], str(batch))
            self.assertEqual(len(tasks.playlist_store.tracks("ape")), 3)
            snapshot_tracks = tasks.snapshot()["playlists"][0]["tracks"]
            self.assertEqual([track["is_new"] for track in snapshot_tracks], [False, False, True])
            self.assertTrue(all(track["available"] for track in snapshot_tracks))
            # An up-to-date check keeps the latest additions visible in the inspector.
            self.assertEqual(tasks.check_now()[0]["status"], "up_to_date")
            snapshot_tracks = tasks.snapshot()["playlists"][0]["tracks"]
            self.assertEqual([track["is_new"] for track in snapshot_tracks], [False, False, True])

    def test_snapshot_exposes_current_download_for_playlist_inspector(self) -> None:
        ready = threading.Event()
        release = threading.Event()

        class GatedManager(DownloadManager):
            def _tracks_for_payload(self, payload, allow_prepared=True):
                return [Track(title="One", artist="Artist", released_at="2006-05-01")]

            def _download_track(self, job_id, track, output_directory, payload):
                ready.set()
                release.wait(timeout=3)
                path = output_directory / "Artist - One.mp3"
                path.write_bytes(b"audio")
                return path

        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            store = ConfigStore(root / "settings.json")
            store.save({"download_dir": str(root / "Music"), "github_repository": "example/project"})
            manager = GatedManager(LibraryHistory(root / "history.json"))
            tasks = WatchlistTasks(
                store, manager, WatchlistState(root / "watchlist_state.json"),
                playlist_store=PlaylistStore(root / "playlists.json"),
            )
            tasks.save_configuration([{
                "id": "ape", "name": "ape", "url": "https://www.youtube.com/playlist?list=PL123",
                "folder": "_inbox/ape", "year_folders": True,
            }], rights_confirmed=True)
            tasks.start_check("ape")
            self.assertTrue(ready.wait(timeout=3))
            active = tasks.snapshot()["download_job"]
            self.assertEqual(active["playlist_id"], "ape")
            self.assertEqual(active["total"], 1)
            self.assertIn("Artist", active["current"])
            release.set()
            for _ in range(200):
                snapshot = tasks.snapshot()
                if not snapshot["checking"]:
                    break
                time.sleep(0.01)
            self.assertFalse(snapshot["checking"])
            self.assertEqual(snapshot["download_job"], {})
            self.assertTrue(snapshot["playlists"][0]["tracks"][0]["is_new"])

    def test_automatic_rbsync_runs_after_check_and_records_result(self) -> None:
        class FakeManager:
            def __init__(self) -> None:
                self.tracks = []
                self.history = None
                self.jobs = {}

            def _tracks_for_payload(self, payload, allow_prepared=True):
                return list(self.tracks)

            def create(self, payload):
                out = Path(payload["output_dir"]) / "2006"
                out.mkdir(parents=True, exist_ok=True)
                path = out / "Artist - One.mp3"
                path.write_bytes(b"audio")
                job = {
                    "id": "job-1", "state": "complete", "completed": 1, "existing": 0,
                    "failed": 0, "items": [{
                        "label": "One", "status": "downloaded", "media_id": "",
                        "path": str(path), "released_at": "2006-05-01",
                    }],
                    "message": "Finished.", "total": 1,
                }
                self.jobs[job["id"]] = job
                return dict(job)

            def snapshot(self, job_id):
                return dict(self.jobs[job_id])

            def stop(self, job_id):
                pass

        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            music = root / "Music"
            store = ConfigStore(root / "settings.json")
            store.save({
                "download_dir": str(music),
                "github_repository": "example/project",
                "rekordbox_sync_enabled": "true",
                "rbsync_allow_untested": "true",
            })
            manager = FakeManager()
            manager.tracks = [Track(
                title="One", artist="Artist", direct_url="https://youtu.be/one", released_at="2006-05-01"
            )]
            tasks = WatchlistTasks(
                store,
                manager,
                WatchlistState(root / "watchlist_state.json"),
                playlist_store=PlaylistStore(root / "playlists.json"),
            )
            tasks.save_configuration([{
                "id": "ape",
                "name": "ape",
                "url": "https://www.youtube.com/playlist?list=PL123",
                "folder": "_inbox/ape",
                "year_folders": True,
            }], rights_confirmed=True)
            sync_result = {
                "status": "updated", "message": "DONE. playlist updated", "added": 1,
                "removed": 0, "unchanged": 0, "not_in_collection": [], "missing_files": [],
            }
            with patch("music_downloader_core.sync_playlist_to_rekordbox", return_value=sync_result) as sync:
                result = tasks.check_now()[0]
            sync.assert_called_once()
            args, kwargs = sync.call_args
            self.assertEqual(args[0], "ape")
            self.assertEqual(args[1], str(music / "_playlists" / "ape.m3u8"))
            self.assertTrue(kwargs["allow_untested"])
            self.assertEqual(result["rekordbox"]["status"], "updated")
            state_entry = tasks.state.entry("ape")
            self.assertEqual(state_entry["last_rekordbox_status"], "updated")
            self.assertEqual(state_entry["last_rekordbox_message"], "DONE. playlist updated")


class OrganizeByYearTests(unittest.TestCase):
    def test_organize_moves_audio_sidecar_stems_updates_history_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            music = root / "Music"
            inbox = music / "_inbox" / "ape"
            inbox.mkdir(parents=True)
            old_audio = inbox / "Artist - Old.mp3"
            old_audio.write_bytes(b"old audio")
            stems = inbox / "Artist - Old.stems"
            stems.mkdir()
            (stems / "vocal.wav").write_bytes(b"wav")
            (inbox / "Artist - Old.dj.json").write_text(
                json.dumps({"stems": {"extracted": {"vocal": str(stems / "vocal.wav")}}}),
                encoding="utf-8",
            )
            # Embedded Year tag for a file with no history release date.
            tagged_audio = inbox / "Artist - Tagged.mp3"
            tagged_audio.write_bytes(b"tagged audio")
            from mutagen.id3 import ID3, TDRC
            tags = ID3()
            tags.add(TDRC(encoding=3, text=["2008"]))
            tags.save(tagged_audio)
            # Target collision must never overwrite an existing file.
            existing_target = music / "2006" / "Artist - Old.mp3"
            existing_target.parent.mkdir(parents=True)
            existing_target.write_bytes(b"keep me")

            history = LibraryHistory(root / "history.json")
            old_entry = history.record(
                old_audio, Track(title="Old", artist="Artist", released_at="2006-05-01"),
                "beatport", "mp3", "ape",
            )
            store = PlaylistStore(root / "playlists.json")
            store.record("ape", "ape", music, [{
                "key": "track:artist old", "title": "Old", "artist": "Artist", "path": str(old_audio),
            }])

            dry = organize_inbox_by_year(
                history, music, "_inbox/ape", playlist_store=store,
                playlist_id="ape", playlist_name="ape", dry_run=True,
            )
            self.assertEqual(dry["planned"], 2)
            self.assertTrue(old_audio.is_file())
            self.assertEqual(dry["by_year"], {"2006": 1, "2008": 1})
            self.assertFalse(any(m["to"].endswith("Artist - Old.mp3") and Path(m["to"]).parent.name == "2006" and Path(m["to"]) == existing_target for m in dry["moves"]))

            result = organize_inbox_by_year(
                history, music, "_inbox/ape", playlist_store=store,
                playlist_id="ape", playlist_name="ape",
            )
            self.assertEqual(result["moved"], 2)
            self.assertFalse(old_audio.exists())
            moved_old = music / "2006" / "Artist - Old (2).mp3"
            self.assertTrue(moved_old.is_file())
            self.assertEqual(existing_target.read_bytes(), b"keep me")
            sidecar = music / "2006" / "Artist - Old (2).dj.json"
            self.assertTrue(sidecar.is_file())
            sidecar_data = json.loads(sidecar.read_text(encoding="utf-8"))
            self.assertEqual(
                Path(sidecar_data["stems"]["extracted"]["vocal"]).resolve(),
                (music / "2006" / "Artist - Old (2).stems" / "vocal.wav").resolve(),
            )
            self.assertTrue((music / "2006" / "Artist - Old (2).stems" / "vocal.wav").is_file())
            moved_tagged = music / "2008" / "Artist - Tagged.mp3"
            self.assertTrue(moved_tagged.is_file())
            entries = {entry["id"]: entry for entry in history.entries()}
            self.assertEqual(Path(entries[old_entry["id"]]["path"]), moved_old.resolve())
            manifest_paths = {Path(item["path"]) for item in store.tracks("ape")}
            self.assertIn(moved_old.resolve(), manifest_paths)
            self.assertIn(moved_tagged.resolve(), manifest_paths)
            self.assertEqual(read_tags(moved_tagged)["year"], "2008")


class GlobalOrganizeByYearTests(unittest.TestCase):
    def test_library_organizer_moves_all_unfiled_audio_and_preserves_year_folders(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            music = root / "Music"
            inbox = music / "_inbox" / "ape"
            inbox.mkdir(parents=True)
            old = inbox / "Artist - Old.mp3"
            old.write_bytes(b"old")
            root_file = music / "Artist - Root.mp3"
            root_file.write_bytes(b"root")
            month = music / "2020" / "05"
            month.mkdir(parents=True)
            month_file = month / "Artist - Month.mp3"
            month_file.write_bytes(b"month")
            already_dir = music / "2006"
            already_dir.mkdir()
            already = already_dir / "Artist - Already.mp3"
            already.write_bytes(b"already")
            stems = inbox / "Artist - Old.stems"
            stems.mkdir()
            (stems / "vocal.wav").write_bytes(b"stem")

            history = LibraryHistory(root / "history.json")
            old_entry = history.record(old, Track(title="Old", artist="Artist", released_at="2006-05-01"), "text", "mp3", "ape")
            root_entry = history.record(root_file, Track(title="Root", artist="Artist", released_at="2008-01-01"), "text", "mp3", "ape")
            month_entry = history.record(month_file, Track(title="Month", artist="Artist", released_at="2020-05-01"), "text", "mp3", "ape")
            store = PlaylistStore(root / "playlists.json")
            store.record("ape", "ape", music, [{"key": "track:artist old", "title": "Old", "artist": "Artist", "path": str(old)}])

            dry = organize_library_by_year(history, music, playlist_store=store, dry_run=True)
            self.assertEqual(dry["planned"], 3)
            self.assertTrue(old.is_file())
            result = organize_library_by_year(history, music, playlist_store=store)
            self.assertEqual(result["moved"], 3)
            self.assertEqual(result["by_year"], {"2006": 1, "2008": 1, "2020": 1})
            self.assertTrue((music / "2006" / "Artist - Old.mp3").is_file())
            self.assertTrue((music / "2008" / "Artist - Root.mp3").is_file())
            self.assertTrue((music / "2020" / "Artist - Month.mp3").is_file())
            self.assertTrue((music / "2006" / "Artist - Old.stems" / "vocal.wav").is_file())
            self.assertEqual(already.read_bytes(), b"already")
            paths = {entry["id"]: Path(entry["path"]) for entry in history.entries()}
            self.assertEqual(paths[old_entry["id"]], (music / "2006" / "Artist - Old.mp3").resolve())
            self.assertEqual(paths[root_entry["id"]], (music / "2008" / "Artist - Root.mp3").resolve())
            self.assertEqual(paths[month_entry["id"]], (music / "2020" / "Artist - Month.mp3").resolve())
            self.assertEqual(Path(store.tracks("ape")[0]["path"]), (music / "2006" / "Artist - Old.mp3").resolve())
            again = organize_library_by_year(history, music, playlist_store=store)
            self.assertEqual(again["moved"], 0)


class RekordboxSyncTests(unittest.TestCase):
    def _plan(self, **overrides):
        plan = {
            "playlist": {"name": "ape", "id": "1", "create": False},
            "add": [], "remove": [], "unchanged": 2,
            "not_in_collection": [], "missing_files": [],
            "duplicate_lines": [], "offline": [], "collection_duplicates": [],
            "reorder_needed": False, "changed": False,
        }
        plan.update(overrides)
        return subprocess.CompletedProcess([], 0, json.dumps(plan), "")

    def test_sync_up_to_date_and_needs_import(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            playlist_file = Path(temporary_directory) / "ape.m3u8"
            playlist_file.write_text("#EXTM3U\na.mp3\n", encoding="utf-8")
            with patch("rekordbox_sync.find_rbsync", return_value="/usr/bin/rbsync"):
                with patch("rekordbox_sync.subprocess.run", return_value=self._plan()) as run:
                    result = sync_playlist_to_rekordbox("ape", playlist_file)
                self.assertEqual(result["status"], "up_to_date")
                self.assertEqual(run.call_count, 1)
                self.assertIn("--json", run.call_args[0][0])
                self.assertIn("--create", run.call_args[0][0])

                needs = self._plan(
                    add=[{"id": "2", "path": "/music/2006/new.mp3", "title": "New", "artist": "A"}],
                    not_in_collection=["/music/2006/new.mp3"],
                    changed=True,
                )
                with patch("rekordbox_sync.subprocess.run", return_value=needs) as run:
                    result = sync_playlist_to_rekordbox("ape", playlist_file)
                self.assertEqual(result["status"], "needs_import")
                self.assertEqual(result["not_in_collection"], ["/music/2006/new.mp3"])
                self.assertEqual(run.call_count, 1)

    def test_sync_blocks_removals_but_applies_additions(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            playlist_file = Path(temporary_directory) / "ape.m3u8"
            playlist_file.write_text("#EXTM3U\na.mp3\n", encoding="utf-8")
            plan = self._plan(
                add=[{"id": "2", "path": "/music/2006/new.mp3", "title": "New", "artist": "A"}],
                remove=[{"id": "1", "song_id": "old"}],
                changed=True,
            )
            applied = subprocess.CompletedProcess([], 0, 'DONE. "ape" now has 3 tracks. +1 / -1.\n', "")
            with patch("rekordbox_sync.find_rbsync", return_value="/usr/bin/rbsync"):
                with patch("rekordbox_sync.subprocess.run", return_value=plan) as run:
                    blocked = sync_playlist_to_rekordbox("ape", playlist_file)
                self.assertEqual(blocked["status"], "blocked")
                self.assertEqual(run.call_count, 1)

                responses = [plan, applied]
                with patch("rekordbox_sync.subprocess.run", side_effect=responses) as run:
                    updated = sync_playlist_to_rekordbox(
                        "ape", playlist_file, allow_removals=True, allow_untested=True
                    )
                self.assertEqual(updated["status"], "updated")
                self.assertEqual(updated["added"], 1)
                self.assertEqual(updated["removed"], 1)
                apply_command = run.call_args_list[1][0][0]
                self.assertIn("apply", apply_command)
                self.assertIn("--strict", apply_command)
                self.assertIn("--allow-untested", apply_command)

    def test_sync_allows_relocating_moved_files_but_blocks_other_removals(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            root = Path(temporary_directory)
            new_audio = root / "2006" / "A - Old.mp3"
            new_audio.parent.mkdir()
            new_audio.write_bytes(b"audio")
            playlist_file = root / "_playlists" / "ape.m3u8"
            playlist_file.parent.mkdir()
            playlist_file.write_text("#EXTM3U\n../2006/A - Old.mp3\n", encoding="utf-8-sig")
            plan = self._plan(
                add=[{"id": "2", "path": str(new_audio), "title": "Old", "artist": "A"}],
                remove=[{"id": "1", "path": str(root / "_inbox" / "ape" / "A - Old.mp3"),
                         "title": "Old", "artist": "A"}],
                changed=True,
            )
            applied = subprocess.CompletedProcess([], 0, 'DONE. "ape" now has 1 tracks. +1 / -1.\n', "")
            with patch("rekordbox_sync.find_rbsync", return_value="/usr/bin/rbsync"):
                with patch("rekordbox_sync.subprocess.run", side_effect=[plan, applied]) as run:
                    result = sync_playlist_to_rekordbox("ape", playlist_file)
            self.assertEqual(result["status"], "updated")
            self.assertIn("moved track location", result["message"])
            self.assertEqual(run.call_count, 2)

    def test_sync_handles_missing_tool_and_untested_version(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            playlist_file = Path(temporary_directory) / "ape.m3u8"
            playlist_file.write_text("#EXTM3U\na.mp3\n", encoding="utf-8")
            with patch("rekordbox_sync.find_rbsync", return_value=""):
                result = sync_playlist_to_rekordbox("ape", playlist_file)
            self.assertEqual(result["status"], "unavailable")

            plan = self._plan(
                add=[{"id": "2", "path": "/music/2006/new.mp3", "title": "New", "artist": "A"}],
                changed=True,
            )
            untested = subprocess.CompletedProcess([], 3, "BLOCKED: rekordbox 6.0 has not been verified.\n", "")
            with patch("rekordbox_sync.find_rbsync", return_value="/usr/bin/rbsync"):
                with patch("rekordbox_sync.subprocess.run", side_effect=[plan, untested]):
                    result = sync_playlist_to_rekordbox("ape", playlist_file)
            self.assertEqual(result["status"], "blocked")
            self.assertIn("Allow untested", result["message"])


if __name__ == "__main__":
    unittest.main()
