#!/usr/bin/env python3
"""Local browser UI for Music Library Downloader.

The server deliberately binds only to 127.0.0.1. It never exposes the
downloader, its configuration, or Spotify credentials to the local network.
"""

from __future__ import annotations

from array import array
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Type
from urllib.parse import parse_qs, urlparse

from music_downloader_core import (
    APP_NAME,
    ConfigStore,
    DownloadManager,
    InputError,
    LibraryHistory,
    WatchlistState,
    WatchlistTasks,
    ffmpeg_path,
    get_update_status,
    install_update,
)


SOURCE_ROOT = Path(__file__).resolve().parent
IS_FROZEN = bool(getattr(sys, "frozen", False))


def repository_root(start: Path) -> Path:
    """Find the checkout root so Git updates work from this subproject."""
    for candidate in (start, *start.parents):
        if (candidate / ".git").exists():
            return candidate
    return start


PROJECT_ROOT = (
    Path(sys.executable).resolve().parent
    if IS_FROZEN
    else repository_root(SOURCE_ROOT)
)
WEB_ROOT = Path(getattr(sys, "_MEIPASS", SOURCE_ROOT)) / "web"
MAX_REQUEST_BYTES = 1_500_000
WAVEFORM_POINTS = 180


def audio_waveform(path: Path) -> list[float]:
    """Decode a track once and return normalized amplitude peaks for the player."""
    try:
        result = subprocess.run(
            [
                ffmpeg_path(), "-nostdin", "-v", "error", "-i", str(path),
                "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "8000",
                "-acodec", "pcm_s16le", "-f", "s16le", "pipe:1",
            ],
            capture_output=True,
            timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise InputError("Could not analyze this audio file's waveform.") from error
    if result.returncode or not result.stdout:
        raise InputError("Could not analyze this audio file's waveform.")
    samples = array("h")
    samples.frombytes(result.stdout[:len(result.stdout) - (len(result.stdout) % 2)])
    if sys.byteorder != "little":
        samples.byteswap()
    if not samples:
        raise InputError("Could not analyze this audio file's waveform.")
    peaks = []
    for index in range(WAVEFORM_POINTS):
        start = index * len(samples) // WAVEFORM_POINTS
        end = max(start + 1, (index + 1) * len(samples) // WAVEFORM_POINTS)
        bucket = samples[start:min(end, len(samples))]
        peaks.append(max(abs(min(bucket)), abs(max(bucket))) if bucket else 0)
    loudest = max(peaks) or 1
    return [round(peak / loudest, 4) for peak in peaks]


def request_handler(
    config_store: ConfigStore,
    download_manager: DownloadManager,
    history: LibraryHistory,
    watchlist_tasks: Optional[WatchlistTasks] = None,
) -> Type[BaseHTTPRequestHandler]:
    """Create a request handler with this process's state attached."""

    from library_metadata import MetadataTasks
    metadata_tasks = MetadataTasks(history)
    if watchlist_tasks is None:
        state_path = None
        config_path = getattr(config_store, "path", None)
        if isinstance(config_path, (str, Path)):
            state_path = Path(config_path).parent / "watchlist_state.json"
        watchlist_tasks = WatchlistTasks(
            config_store,
            download_manager,
            WatchlistState(state_path),
        )
    waveform_cache: Dict[tuple, list[float]] = {}
    waveform_cache_lock = threading.Lock()

    def cached_waveform(path: Path) -> list[float]:
        stat = path.stat()
        key = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
        with waveform_cache_lock:
            if key in waveform_cache:
                return waveform_cache[key]
        peaks = audio_waveform(path)
        with waveform_cache_lock:
            if len(waveform_cache) >= 12:
                waveform_cache.pop(next(iter(waveform_cache)))
            waveform_cache[key] = peaks
        return peaks

    class MusicLibraryRequestHandler(BaseHTTPRequestHandler):
        server_version = "MusicLibraryDownloader/1.0"

        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            request = urlparse(self.path)
            if request.path == "/":
                self._serve_index()
            elif request.path.endswith(".js"):
                asset = Path(request.path).name
                if asset.endswith(".js") and (WEB_ROOT / asset).is_file():
                    self._serve_asset(asset, "text/javascript; charset=utf-8")
                else:
                    self._send_json({"error": "Not found."}, HTTPStatus.NOT_FOUND)
            elif request.path == "/api/config":
                self._send_json({"settings": config_store.load()})
            elif request.path == "/api/job":
                job_id = parse_qs(request.query).get("id", [""])[0]
                try:
                    self._send_json({"job": download_manager.snapshot(job_id)})
                except InputError as error:
                    self._send_json({"error": str(error)}, HTTPStatus.NOT_FOUND)
            elif request.path == "/api/library/task":
                self._send_json({"task": metadata_tasks.snapshot()})
            elif request.path == "/api/history":
                self._send_json({"entries": history.entries()})
            elif request.path == "/api/media":
                media_id = parse_qs(request.query).get("id", [""])[0]
                try:
                    self._serve_media(history.resolve_media(media_id))
                except InputError as error:
                    self._send_json({"error": str(error)}, HTTPStatus.NOT_FOUND)
            elif request.path == "/api/waveform":
                media_id = parse_qs(request.query).get("id", [""])[0]
                try:
                    media_path = history.resolve_media(media_id)
                except InputError as error:
                    self._send_json({"error": str(error)}, HTTPStatus.NOT_FOUND)
                    return
                try:
                    peaks = cached_waveform(media_path)
                except (InputError, OSError) as error:
                    self._send_json({"error": str(error)}, HTTPStatus.UNPROCESSABLE_ENTITY)
                    return
                self._send_json({"waveform": {"peaks": peaks}})
            elif request.path == "/api/update-status":
                self._send_json(
                    get_update_status(PROJECT_ROOT, config_store.load()["github_repository"])
                )
            elif request.path == "/api/watchlists":
                self._send_json({"watchlists": watchlist_tasks.snapshot()})
            else:
                self._send_json({"error": "Not found."}, HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            try:
                payload = self._read_json()
                if self.path == "/api/config":
                    self._send_json({"settings": config_store.save(payload)})
                elif self.path == "/api/preview":
                    self._send_json({"preview": download_manager.preview(payload)})
                elif self.path == "/api/history/relink":
                    from library_metadata import relink_entry
                    relink_entry(history, str(payload.get("id", "")), str(payload.get("path", "")))
                    self._send_json({"entries": history.entries()})
                elif self.path == "/api/history/archive":
                    history.set_archived(payload.get("ids"), payload.get("archived"))
                    self._send_json({"entries": history.entries()})
                elif self.path == "/api/library/start":
                    self._send_json({"task": metadata_tasks.start(
                        str(payload.get("directory", "")), bool(payload.get("repair")), payload.get("ids"), str(payload.get("lastfm_api_key", "")))})
                elif self.path == "/api/library/cancel":
                    self._send_json({"task": metadata_tasks.stop()})
                elif self.path == "/api/library/apply":
                    if not isinstance(payload.get("selections"), list):
                        raise InputError("Choose metadata proposals to apply.")
                    saved = metadata_tasks.apply(str(payload.get("id", "")), payload["selections"])
                    self._send_json({"saved": saved, "task": metadata_tasks.snapshot()})
                elif self.path == "/api/tags/read":
                    from library_metadata import refresh_entry
                    self._send_json({"tags": refresh_entry(history, str(payload.get("id", "")))})
                elif self.path == "/api/tags/save":
                    if not isinstance(payload.get("tags"), dict):
                        raise InputError("Supply tag fields to save.")
                    from library_metadata import write_tags
                    self._send_json({"tags": write_tags(history, str(payload.get("id", "")), payload["tags"])})
                elif self.path == "/api/playlist/export":
                    self._send_json({"paths": history.export_playlist(str(payload.get("id", "")), str(payload.get("name", "")))})
                elif self.path == "/api/search":
                    self._send_json({"search": download_manager.search(payload)})
                elif self.path == "/api/watchlists/save":
                    playlists = payload.get("playlists", payload.get("watched_playlists"))
                    if isinstance(playlists, str):
                        playlists = json.loads(playlists or "[]")
                    watchlist_tasks.save_configuration(
                        playlists,
                        interval_minutes=payload.get("interval_minutes"),
                        rights_confirmed=payload.get("rights_confirmed"),
                    )
                    self._send_json({"watchlists": watchlist_tasks.snapshot()})
                elif self.path == "/api/watchlists/check":
                    self._send_json({
                        "watchlists": watchlist_tasks.start_check(
                            str(payload.get("id", "") or "")
                        )
                    })
                elif self.path == "/api/watchlists/stop":
                    self._send_json({"watchlists": watchlist_tasks.stop()})
                elif self.path == "/api/watchlists/organize-by-year":
                    result = watchlist_tasks.organize_playlist(
                        str(payload.get("id", "") or ""),
                        bool(payload.get("dry_run")),
                    )
                    self._send_json({
                        "result": result,
                        "watchlists": watchlist_tasks.snapshot(),
                    })
                elif self.path == "/api/watchlists/rekordbox-sync":
                    result = watchlist_tasks.sync_rekordbox_playlist(
                        str(payload.get("id", "") or "")
                    )
                    self._send_json({
                        "result": result,
                        "watchlists": watchlist_tasks.snapshot(),
                    })
                elif self.path == "/api/download":
                    self._send_json({"job": download_manager.create(payload)}, HTTPStatus.ACCEPTED)
                elif self.path == "/api/job/pause":
                    self._send_json({"job": download_manager.pause(str(payload.get("id", "")))})
                elif self.path == "/api/job/resume":
                    self._send_json({"job": download_manager.resume(str(payload.get("id", "")))})
                elif self.path == "/api/job/stop":
                    self._send_json({"job": download_manager.stop(str(payload.get("id", "")))})
                elif self.path == "/api/pick-folder":
                    selected = choose_destination_folder(
                        str(payload.get("current", config_store.load()["download_dir"]))
                    )
                    self._send_json({"path": selected})
                elif self.path == "/api/scan-library":
                    directory = Path(str(payload.get("directory", "")))
                    self._send_json({"library": history.scan(directory)})
                elif self.path == "/api/library/organize-by-year":
                    result = watchlist_tasks.organize_library(
                        str(payload.get("directory", "") or ""),
                        bool(payload.get("dry_run")),
                    )
                    self._send_json({
                        "result": result,
                        "watchlists": watchlist_tasks.snapshot(),
                    })
                elif self.path == "/api/install-update":
                    self._send_json(
                        install_update(PROJECT_ROOT, config_store.load()["github_repository"])
                    )
                elif self.path == "/api/quit":
                    self._send_json({"message": "Music Library Downloader is closing."})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                else:
                    self._send_json({"error": "Not found."}, HTTPStatus.NOT_FOUND)
            except InputError as error:
                self._send_json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
            except json.JSONDecodeError:
                self._send_json({"error": "The request was not valid JSON."}, HTTPStatus.BAD_REQUEST)

        def _read_json(self) -> Dict[str, Any]:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length <= 0 or content_length > MAX_REQUEST_BYTES:
                raise InputError("That request is empty or too large.")
            payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
            if not isinstance(payload, dict):
                raise InputError("The request must contain an object.")
            return payload

        def _serve_index(self) -> None:
            self._serve_asset("index.html", "text/html; charset=utf-8")

        def _serve_asset(self, filename: str, content_type: str) -> None:
            try:
                page = (WEB_ROOT / filename).read_bytes()
            except OSError:
                self._send_json({"error": "The UI files are missing."}, HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self'",
            )
            self.end_headers()
            self.wfile.write(page)

        def _serve_media(self, path: Path) -> None:
            try:
                self._stream_media(path)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # Seeking, stopping or switching songs can abort an in-flight stream.
                self.close_connection = True

        def _stream_media(self, path: Path) -> None:
            file_size = path.stat().st_size
            start, end = 0, file_size - 1
            range_header = self.headers.get("Range", "")
            if range_header:
                try:
                    if not range_header.startswith("bytes=") or "," in range_header or file_size == 0:
                        raise ValueError("Only one byte range is supported.")
                    start_text, end_text = range_header[6:].split("-", 1)
                    if start_text:
                        if not start_text.isdecimal() or (end_text and not end_text.isdecimal()):
                            raise ValueError("Invalid byte range.")
                        start = int(start_text)
                        end = min(int(end_text), file_size - 1) if end_text else file_size - 1
                    else:
                        if not end_text.isdecimal() or int(end_text) <= 0:
                            raise ValueError("Invalid suffix range.")
                        start = max(0, file_size - int(end_text))
                    if start >= file_size or start > end:
                        raise ValueError("Unsatisfiable byte range.")
                except (ValueError, IndexError):
                    self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    return
            length = max(0, end - start + 1)
            self.send_response(
                HTTPStatus.PARTIAL_CONTENT if range_header else HTTPStatus.OK
            )
            self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "audio/mpeg")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            if range_header:
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
            self.end_headers()
            with path.open("rb") as media_file:
                media_file.seek(start)
                remaining = length
                while remaining:
                    chunk = media_file.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

        def _send_json(self, body: Dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
            encoded = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(encoded)

        def log_message(self, _format: str, *_args: Any) -> None:
            """Keep routine browser polling out of the terminal."""

    return MusicLibraryRequestHandler


def choose_destination_folder(current: str = "") -> str:
    """Open the operating system's native folder chooser."""
    initial = str(Path(current).expanduser())
    try:
        if os.name == "nt":
            script = (
                "Add-Type -AssemblyName System.Windows.Forms; "
                "$d=New-Object System.Windows.Forms.FolderBrowserDialog; "
                f"$d.SelectedPath='{initial.replace(chr(39), chr(39) * 2)}'; "
                "if($d.ShowDialog() -eq 'OK'){$d.SelectedPath}"
            )
            return subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", script],
                text=True,
                timeout=120,
            ).strip()
        if sys.platform == "darwin":
            script = 'POSIX path of (choose folder with prompt "Choose your music library")'
            return subprocess.check_output(
                ["osascript", "-e", script], text=True, timeout=120
            ).strip()
        if shutil.which("zenity"):
            return subprocess.check_output(
                ["zenity", "--file-selection", "--directory", f"--filename={initial}/"],
                text=True,
                timeout=120,
            ).strip()
        if shutil.which("kdialog"):
            return subprocess.check_output(
                ["kdialog", "--getexistingdirectory", initial],
                text=True,
                timeout=120,
            ).strip()
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return ""
    raise InputError(
        "No native folder picker is available on this Linux desktop. "
        "Install zenity or kdialog, then restart the app."
    )


def main() -> int:
    config_store = ConfigStore()
    history = LibraryHistory()
    download_manager = DownloadManager(history)
    watchlist_tasks = WatchlistTasks(
        config_store,
        download_manager,
        WatchlistState(config_store.path.parent / "watchlist_state.json"),
    )
    watchlist_tasks.start_scheduler()
    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        request_handler(config_store, download_manager, history, watchlist_tasks),
    )
    server.daemon_threads = True
    address = f"http://127.0.0.1:{server.server_port}"
    print(f"{APP_NAME} is ready at {address}")
    if not IS_FROZEN:
        print("Keep this terminal open while downloading. Press Ctrl+C to stop.")
    webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Music Library Downloader.")
    finally:
        watchlist_tasks.stop_scheduler()
        watchlist_tasks.stop()
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
