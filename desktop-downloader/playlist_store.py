"""Persistent playlist manifests for watched playlists.

A watched playlist keeps one ordered track list across checks. Audio files can
move into release-year folders without breaking the playlist: the manifest
stores the current path for each track and the cumulative .m3u8 is rewritten
whenever the list or a path changes.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


def write_playlist_file(directory: Path, name: str, paths: Iterable[Path]) -> Path:
    """Write UTF-8 .m3u8 and .m3u playlists with paths relative to the file."""
    from music_downloader_core import safe_filename

    directory.mkdir(parents=True, exist_ok=True)
    filename = safe_filename(name or f"Rekordbox {time.strftime('%Y-%m-%d %H%M')}")
    playlist_path = directory / f"{filename}.m3u8"
    lines = ["#EXTM3U"]
    for path in paths:
        resolved = Path(path).expanduser().resolve()
        try:
            relative = os.path.relpath(resolved, directory.resolve())
            entry = relative.replace(os.sep, "/")
            if os.altsep:
                entry = entry.replace(os.altsep, "/")
        except ValueError:
            entry = str(resolved)
        lines.append(entry)
    contents = "\n".join(lines) + "\n"
    playlist_path.write_text(contents, encoding="utf-8-sig")
    playlist_path.with_suffix(".m3u").write_text(contents, encoding="utf-8")
    return playlist_path


class PlaylistStore:
    """JSON manifest keyed by watched-playlist ID, stored beside settings.json."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or Path.cwd() / "playlists.json"
        self._lock = threading.RLock()

    def _read_unlocked(self) -> Dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return {}

    def _write_unlocked(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def playlist(self, playlist_id: str) -> Dict[str, Any]:
        with self._lock:
            entry = self._read_unlocked().get(str(playlist_id))
            return dict(entry) if isinstance(entry, dict) else {}

    def tracks(self, playlist_id: str) -> List[Dict[str, Any]]:
        return [dict(item) for item in self.playlist(playlist_id).get("tracks", []) if isinstance(item, dict)]

    def record(
        self,
        playlist_id: str,
        name: str,
        library_root: Path,
        tracks: Iterable[Dict[str, Any]],
        run_id: str = "",
    ) -> List[Dict[str, Any]]:
        """Merge newly saved tracks into the playlist's ordered manifest."""
        playlist_id = str(playlist_id)
        added_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self._lock:
            data = self._read_unlocked()
            entry = data.get(playlist_id) if isinstance(data.get(playlist_id), dict) else {}
            existing: List[Dict[str, Any]] = [
                dict(item) for item in entry.get("tracks", []) if isinstance(item, dict)
            ]
            by_key = {str(item.get("key") or ""): item for item in existing if item.get("key")}
            by_path = {str(Path(item["path"]).resolve()): item for item in existing if item.get("path")}
            for item in tracks:
                if not isinstance(item, dict) or not item.get("path"):
                    continue
                path = Path(str(item["path"])).expanduser().resolve()
                path_key = str(path)
                key = str(item.get("key") or "")
                previous = by_key.get(key) or by_path.get(path_key)
                if previous is None:
                    previous = {
                        "key": key,
                        "title": str(item.get("title") or path.stem),
                        "artist": str(item.get("artist") or ""),
                        "added_at": str(item.get("added_at") or added_at),
                    }
                    existing.append(previous)
                    if key:
                        by_key[key] = previous
                previous.update({
                    "path": path_key,
                    "year": str(item.get("year") or previous.get("year") or ""),
                    "title": str(item.get("title") or previous.get("title") or path.stem),
                    "artist": str(item.get("artist") or previous.get("artist") or ""),
                })
                if run_id:
                    previous["batch"] = run_id
                by_path[path_key] = previous
                if key:
                    by_key[key] = previous
            data[playlist_id] = {
                "id": playlist_id,
                "name": str(name or entry.get("name") or ""),
                "library_root": str(Path(library_root).expanduser().resolve()),
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "tracks": existing,
            }
            self._write_unlocked(data)
            return [dict(item) for item in existing]

    def update_paths(self, mapping: Dict[str, str]) -> int:
        """Rewrite manifest paths after files move; returns number of tracks updated."""
        if not mapping:
            return 0
        resolved_map = {str(Path(old).resolve()): str(Path(new).resolve()) for old, new in mapping.items()}
        updated = 0
        with self._lock:
            data = self._read_unlocked()
            changed = False
            for entry in data.values():
                if not isinstance(entry, dict):
                    continue
                for item in entry.get("tracks", []):
                    if not isinstance(item, dict) or not item.get("path"):
                        continue
                    current = str(Path(item["path"]).resolve())
                    if current in resolved_map:
                        item["path"] = resolved_map[current]
                        updated += 1
                        changed = True
            if changed:
                self._write_unlocked(data)
        return updated

    def forget(self, playlist_id: str) -> None:
        with self._lock:
            data = self._read_unlocked()
            if str(playlist_id) in data:
                data.pop(str(playlist_id), None)
                self._write_unlocked(data)
