"""Shared download, configuration, and update logic for Music Library Downloader.

Service URLs are used for metadata or user-provided YouTube downloads only. This
module does not access Spotify, Beatport, Bandcamp, or Shazam audio streams.
"""

from __future__ import annotations

import copy
import hashlib
import csv
import html
import io
import json
import os
import re
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote_plus, urlparse
from urllib.request import Request, urlopen


from dj_styling import (
    build_dj_card,
    camelot_from_key,
    prepare_dj_assets,
    preview_line,
    rekordbox_key,
)
from playlist_store import PlaylistStore, write_playlist_file
from rekordbox_sync import sync_playlist_to_rekordbox

APP_NAME = "Music Library Downloader"
APP_VERSION = "1.8.0"
DEFAULT_GITHUB_REPOSITORY = "jonno85/XCarPlayer"
DEFAULT_LIBRARY_DIRECTORY = Path.home() / "Music" / "Music Library"
SUPPORTED_SOURCES = {"youtube", "spotify", "beatport", "bandcamp", "shazam", "text", "search"}
SUPPORTED_COOKIE_BROWSERS = {"", "brave", "chrome", "chromium", "edge", "firefox", "opera", "safari", "vivaldi"}
SUPPORTED_AUDIO_FORMATS = {"mp3", "m4a", "flac", "wav", "opus"}
AUDIO_EXTENSIONS = {".mp3", ".m4a", ".flac", ".wav", ".opus", ".ogg", ".aac"}


class InputError(ValueError):
    """A validation error that can be displayed directly in the local UI."""


class DownloadStopped(Exception):
    """Raised when the user stops an in-progress download job."""


class DownloadPaused(Exception):
    """Raised to abort the current file so the job can wait until resume."""


ACTIVE_JOB_STATES = {"preparing", "downloading", "paused"}


def application_data_directory() -> Path:
    """Return the conventional per-user configuration directory for this OS."""
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    elif os.sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "music-library-downloader"


def validate_inbox_folder(value: Any) -> str:
    folder = str(value or "_inbox").strip()
    path = Path(folder)
    if path.is_absolute() or ".." in path.parts or folder in {".", ""}:
        raise InputError("Choose a subfolder inside your music library, for example _inbox.")
    return folder


def inbox_directory(root: Path, payload: Dict[str, Any]) -> Path:
    folder = validate_inbox_folder(payload.get("inbox_folder", "_inbox"))
    target = (root / folder).resolve()
    if target == root.resolve() or not target.is_relative_to(root.resolve()):
        raise InputError("The download inbox must stay inside the library folder.")
    return target


class ConfigStore:
    """Persists non-sensitive preferences outside the repository checkout."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        self.path = config_path or application_data_directory() / "settings.json"

    def defaults(self) -> Dict[str, str]:
        return {
            "download_dir": str(DEFAULT_LIBRARY_DIRECTORY),
            "inbox_folder": "_inbox",
            "history_info": "[]",
            "github_repository": DEFAULT_GITHUB_REPOSITORY,
            "language": "en",
            "audio_format": "mp3",
            "youtube_browser": "",
            "year_folders": "false",
            "year_month_folders": "false",
            "rekordbox_playlist": "true",
            "extract_suggested_stems": "false",
            "rekordbox_sync_enabled": "false",
            "rbsync_command": "",
            "rbsync_allow_untested": "false",
            "watched_playlists": "[]",
            "watchlist_interval_minutes": "0",
            "watchlist_rights_confirmed": "false",
        }

    def load(self) -> Dict[str, str]:
        settings = self.defaults()
        try:
            with self.path.open("r", encoding="utf-8") as config_file:
                saved = json.load(config_file)
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return settings

        if not isinstance(saved, dict):
            return settings
        for key in settings:
            value = saved.get(key)
            if isinstance(value, str) and value.strip():
                settings[key] = value.strip()
        try:
            entries = normalize_watched_playlists(
                _parse_watched_playlist_entries(settings["watched_playlists"])
            )
        except InputError:
            settings["watched_playlists"] = "[]"
        else:
            settings["watched_playlists"] = json.dumps(entries, ensure_ascii=False)
        return settings

    def save(self, values: Dict[str, Any]) -> Dict[str, str]:
        output_directory = str(values.get("download_dir", "")).strip()
        repository = str(values.get("github_repository", "")).strip()
        if not output_directory:
            raise InputError("Choose a default music folder first.")
        if not repository:
            raise InputError("Enter the GitHub repository used for update checks.")

        inbox = validate_inbox_folder(values.get("inbox_folder", "_inbox"))
        try:
            history_info = json.loads(str(values.get("history_info", "[]")))
        except (ValueError, TypeError):
            history_info = []
        if not isinstance(history_info, list):
            history_info = []
        info_fields = ("releaseDate", "downloadDate", "albumInfo", "durationInfo", "sourceInfo", "pathInfo")
        normalized = {
            "download_dir": str(Path(output_directory).expanduser()),
            "inbox_folder": inbox,
            "history_info": json.dumps([field for field in info_fields if field in history_info]),
            "github_repository": repository,
            "language": "it" if values.get("language") == "it" else "en",
            "audio_format": (
                str(values.get("audio_format"))
                if values.get("audio_format") in SUPPORTED_AUDIO_FORMATS
                else "mp3"
            ),
        }
        normalized["youtube_browser"] = str(values.get("youtube_browser", "")) if values.get("youtube_browser", "") in SUPPORTED_COOKIE_BROWSERS else ""
        for key, default in (
            ("year_folders", "false"),
            ("year_month_folders", "false"),
            ("rekordbox_playlist", "true"),
            ("extract_suggested_stems", "false"),
            ("rekordbox_sync_enabled", "false"),
            ("rbsync_allow_untested", "false"),
        ):
            normalized[key] = "true" if str(values.get(key, default)).lower() == "true" else "false"
        if normalized["year_folders"] == "true":
            normalized["year_month_folders"] = "false"
        normalized["rbsync_command"] = str(values.get("rbsync_command", "") or "").strip()[:500]
        normalized["watched_playlists"] = json.dumps(
            normalize_watched_playlists(
                _parse_watched_playlist_entries(values.get("watched_playlists", "[]"))
            ),
            ensure_ascii=False,
        )
        try:
            interval = int(float(str(values.get("watchlist_interval_minutes", "0") or "0").strip()))
        except (TypeError, ValueError):
            interval = 0
        normalized["watchlist_interval_minutes"] = str(max(0, min(10_080, interval)))
        normalized["watchlist_rights_confirmed"] = (
            "true"
            if str(values.get("watchlist_rights_confirmed", "false")).strip().lower() == "true"
            else "false"
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self.path.with_suffix(".tmp")
        with temporary_path.open("w", encoding="utf-8") as config_file:
            json.dump(normalized, config_file, indent=2)
        temporary_path.replace(self.path)
        return normalized


@dataclass(frozen=True)
class Track:
    """A normalized request for one downloadable audio item."""

    title: str
    artist: str = ""
    direct_url: str = ""
    duration_ms: int = 0
    bpm: int = 0
    musical_key: str = ""
    camelot: str = ""
    genre: str = ""
    mix_name: str = ""
    analysis_source: str = ""
    released_at: str = ""

    @property
    def label(self) -> str:
        if self.artist:
            return f"{self.artist} — {self.title}"
        return self.title or "YouTube item"

    @property
    def search_query(self) -> str:
        if self.artist:
            return f"{self.artist} - {self.title}"
        return self.title


def _optional_int(value: Any) -> int:
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return 0
    return number if number > 0 else 0


def _preview_track_payload(track: Track, existing: bool = False) -> Dict[str, Any]:
    card = build_dj_card(
        artist=track.artist,
        title=track.title,
        bpm=track.bpm,
        musical_key=track.musical_key,
        camelot=track.camelot,
        genre=track.genre,
        mix_name=track.mix_name,
        duration_ms=track.duration_ms,
        analysis_source=track.analysis_source,
    )
    return {
        "artist": track.artist,
        "title": track.title,
        "duration_ms": track.duration_ms,
        "bpm": track.bpm,
        "musical_key": track.musical_key,
        "camelot": track.camelot or card.get("camelot") or "",
        "genre": track.genre,
        "mix_name": track.mix_name,
        "analysis_source": track.analysis_source,
        "released_at": track.released_at,
        "dj_hint": preview_line(card),
        "stems_useful": list(card.get("stems", {}).get("useful") or []),
        "existing": existing,
        "included": True,
    }


def _track_from_prepared_item(item: Dict[str, Any]) -> Optional[Track]:
    title = str(item.get("title", "")).strip()
    if not title:
        return None
    return Track(
        title=title,
        artist=str(item.get("artist", "")).strip(),
        direct_url=str(item.get("direct_url") or item.get("url") or "").strip(),
        duration_ms=_optional_int(item.get("duration_ms")),
        bpm=_optional_int(item.get("bpm")),
        musical_key=str(item.get("musical_key") or item.get("key") or "").strip(),
        camelot=str(item.get("camelot") or "").strip(),
        genre=str(item.get("genre") or "").strip(),
        mix_name=str(item.get("mix_name") or "").strip(),
        analysis_source=str(item.get("analysis_source") or "").strip(),
        released_at=release_date_text(item),
    )


def parse_text_tracks(text: str) -> List[Track]:
    """Parse a one-song-per-line text list, ignoring comments and duplicates."""
    tracks: List[Track] = []
    seen = set()
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        key = line.casefold()
        if key in seen:
            continue
        seen.add(key)
        if " - " in line:
            artist, title = (part.strip() for part in line.split(" - ", 1))
            tracks.append(Track(title=title or line, artist=artist))
        else:
            tracks.append(Track(title=line))
    if not tracks:
        raise InputError("Add at least one song. Use one song per line.")
    return tracks


def parse_import_tracks(text: str, filename: str = "") -> List[Track]:
    """Parse exporter TXT or CSV content into normalized tracks."""
    if filename.lower().endswith(".csv") or _looks_like_csv(text):
        tracks = _parse_csv_tracks(text)
        if tracks:
            return _unique_tracks(tracks)
    return parse_text_tracks(text)


def _looks_like_csv(text: str) -> bool:
    first_line = next((line for line in text.splitlines() if line.strip()), "")
    normalized = first_line.casefold()
    return ("," in first_line or ";" in first_line) and any(
        word in normalized for word in ("artist", "title", "track", "song")
    )


def _parse_csv_tracks(text: str) -> List[Track]:
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        rows = list(csv.reader(io.StringIO(text), dialect))
    except (csv.Error, UnicodeError):
        return []
    if not rows:
        return []

    def header_key(value: str) -> str:
        return re.sub(r"[^a-z]", "", value.casefold())

    headers = [header_key(value) for value in rows[0]]
    artist_names = {"artist", "artists", "artistname", "artistnames"}
    title_names = {"title", "track", "trackname", "song", "songtitle", "name"}
    date_names = {"releasedate", "released", "date", "year", "albumreleasedate", "publishdate"}
    artist_index = next((i for i, value in enumerate(headers) if value in artist_names), None)
    title_index = next((i for i, value in enumerate(headers) if value in title_names), None)
    date_index = next((i for i, value in enumerate(headers) if value in date_names), None)
    if artist_index is None or title_index is None:
        return []
    tracks = []
    for row in rows[1:]:
        if max(artist_index, title_index) >= len(row):
            continue
        artist, title = row[artist_index].strip(), row[title_index].strip()
        released_at = ""
        if date_index is not None and date_index < len(row):
            released_at = release_date_text(row[date_index])
        if title:
            tracks.append(Track(title=title, artist=artist, released_at=released_at))
    return tracks


def parse_spotify_url(url: str) -> Tuple[str, str]:
    """Return the Spotify item type and ID for a public track or playlist URL."""
    value = url.strip()
    uri_match = re.fullmatch(r"spotify:(track|playlist):([A-Za-z0-9]+)", value)
    if uri_match:
        return uri_match.group(1), uri_match.group(2)

    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() != "open.spotify.com":
        raise InputError("Paste a Spotify track or playlist link from open.spotify.com.")
    path_match = re.fullmatch(r"/(?:intl-[a-z]{2}/)?(track|playlist)/([A-Za-z0-9]+)", parsed.path)
    if not path_match:
        raise InputError("Use a Spotify track or playlist link, not an artist or album link.")
    return path_match.group(1), path_match.group(2)


_BANDCAMP_PATH = re.compile(r"^/(album|track)/([^/?#]+)/?$")
_BANDCAMP_DATE = re.compile(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})")
_BANDCAMP_MONTHS = {
    name: index
    for index, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
        start=1,
    )
}


def parse_bandcamp_url(url: str) -> Tuple[str, str]:
    """Return 'album' or 'track' and the slug for a public Bandcamp URL."""
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    on_bandcamp = host == "bandcamp.com" or host.endswith(".bandcamp.com")
    if parsed.scheme not in {"http", "https"} or not on_bandcamp:
        raise InputError("Paste a Bandcamp album or track link.")
    match = _BANDCAMP_PATH.fullmatch(parsed.path)
    if not match:
        raise InputError("Use a Bandcamp album or track link, not an artist or label page.")
    return match.group(1), match.group(2)


_SHAZAM_PATH = re.compile(r"^/(song|track)/(\d+)(?:/[^/?#]+)?/?$", re.I)


def parse_shazam_url(url: str) -> Tuple[str, str]:
    """Return 'song' (or legacy 'track') and the ID for a public Shazam song URL."""
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if parsed.scheme not in {"http", "https"} or host != "shazam.com":
        raise InputError("Paste a Shazam song link from shazam.com.")
    match = _SHAZAM_PATH.fullmatch(parsed.path)
    if not match:
        raise InputError("Use a Shazam song link, not an artist or search page.")
    return match.group(1).lower(), match.group(2)


def validate_source_url(source: str, url: str) -> str:
    """Ensure the chosen provider matches a supported public URL."""
    value = url.strip()
    if not value:
        raise InputError("Paste a link first.")
    if source == "spotify":
        parse_spotify_url(value)
        return value
    if source == "bandcamp":
        parse_bandcamp_url(value)
        return value
    if source == "shazam":
        parse_shazam_url(value)
        return value

    parsed = urlparse(value)
    host = parsed.netloc.lower().split(":")[0]
    accepted_hosts = {
        "youtube": {"youtube.com", "www.youtube.com", "music.youtube.com", "youtu.be"},
        "beatport": {"beatport.com", "www.beatport.com"},
    }
    if parsed.scheme not in {"http", "https"} or host not in accepted_hosts.get(source, set()):
        source_name = {"youtube": "YouTube", "beatport": "Beatport"}.get(source, source)
        raise InputError(f"Paste a valid {source_name} link.")
    return value


def spotify_tracks(url: str) -> List[Track]:
    """Read metadata from a public Spotify embed page without API credentials."""
    try:
        import requests
        from bs4 import BeautifulSoup
    except ImportError as error:
        raise InputError("Spotify support is still installing. Restart the app and try again.") from error

    item_type, item_id = parse_spotify_url(url)
    page_urls = [
        f"https://open.spotify.com/embed/{item_type}/{item_id}",
        f"https://open.spotify.com/{item_type}/{item_id}",
    ]
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    last_error: Optional[Exception] = None
    for page_url in page_urls:
        try:
            response = requests.get(page_url, headers=headers, timeout=20)
            response.raise_for_status()
            next_data = BeautifulSoup(response.text, "html.parser").find(
                "script", id="__NEXT_DATA__"
            )
            if not next_data or not next_data.string:
                continue
            tracks = _spotify_tracks_from_embed_data(json.loads(next_data.string), item_type)
            if tracks:
                return _unique_tracks(tracks)
        except (requests.RequestException, json.JSONDecodeError) as error:
            last_error = error
            continue
    raise InputError(
        "Spotify could not read this public link. Make sure the playlist is public, "
        "or import an exporter TXT/CSV file below."
    ) from last_error


def _spotify_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace("\xa0", " ")).strip()


def _spotify_artist_names(node: Dict[str, Any]) -> str:
    artists = node.get("artists") or []
    names = [
        _spotify_text(value.get("name"))
        for value in artists
        if isinstance(value, dict) and value.get("name")
    ]
    if names:
        return ", ".join(names)
    return _spotify_text(node.get("subtitle"))


def _spotify_duration_ms(node: Dict[str, Any]) -> int:
    for key in ("duration", "duration_ms", "durationMs"):
        value = node.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
    return 0


def _spotify_tracks_from_embed_data(data: Dict[str, Any], item_type: str) -> List[Track]:
    """Handle the current Spotify embed payload and its previous playlist shape."""
    try:
        entity = data["props"]["pageProps"]["state"]["data"]["entity"]
    except (KeyError, TypeError):
        entity = {}
    if item_type == "track" and isinstance(entity, dict):
        title = _spotify_text(entity.get("title") or entity.get("name"))
        artist = _spotify_artist_names(entity)
        if title:
            return [Track(
                title=title,
                artist=artist,
                duration_ms=_spotify_duration_ms(entity),
                released_at=release_date_text(entity),
            )]

    track_list = entity.get("trackList", []) if isinstance(entity, dict) else []
    tracks = [
        Track(
            title=_spotify_text(item.get("title")),
            artist=_spotify_artist_names(item),
            duration_ms=_spotify_duration_ms(item),
            released_at=release_date_text(item),
        )
        for item in track_list
        if isinstance(item, dict) and _spotify_text(item.get("title"))
    ]
    if tracks:
        return tracks

    try:
        items = data["props"]["pageProps"]["componentProps"]["tracks"]["items"]
    except (KeyError, TypeError):
        return []
    parsed = []
    for item in items:
        if not isinstance(item, dict):
            continue
        track = item.get("track") or item
        if not isinstance(track, dict):
            continue
        title = _spotify_text(track.get("name") or track.get("title"))
        if not title:
            continue
        parsed.append(
            Track(
                title=title,
                artist=_spotify_artist_names(track),
                duration_ms=_spotify_duration_ms(track),
                released_at=release_date_text(track) or release_date_text(item),
            )
        )
    return parsed


def _beatport_page_html(url: str, timeout: int = 20) -> str:
    """Read public Beatport pages with browser-compatible TLS and HTTP headers."""
    validate_source_url("beatport", url)
    try:
        from curl_cffi import requests as browser_requests
        from curl_cffi.requests.exceptions import RequestException
    except ImportError as error:
        raise InputError("Beatport support needs an update. Restart the app through launch.py to install its browser-compatible connection support.") from error
    try:
        response = browser_requests.get(
            url, impersonate="chrome", headers={"Accept-Language": "en-US,en;q=0.9"}, timeout=timeout
        )
    except RequestException as error:
        raise InputError("Beatport could not be reached. Check your connection and try again.") from error
    status = response.status_code
    challenge = response.headers.get("cf-mitigated", "").lower() == "challenge" or bool(
        re.search(r"<title>\s*(?:Just a moment|Attention Required)", response.text[:5000], re.I)
    )
    if status in {401, 403} or challenge:
        raise InputError("Beatport requires a browser check or sign-in. Open the link in your browser to confirm it is public, then retry later. You can also import its track list as TXT/CSV.")
    if status == 404:
        raise InputError("This Beatport page was not found. Check that the playlist link is public and still exists.")
    if status == 429:
        raise InputError("Too many Beatport requests. Wait a few minutes before trying again.")
    if status >= 500:
        raise InputError("Beatport is temporarily unavailable. Try again later.")
    if not 200 <= status < 300:
        raise InputError(f"Beatport returned HTTP {status}. Try opening the public link in your browser.")
    return response.text


def beatport_tracks(url: str) -> List[Track]:
    """Read track metadata from a public Beatport page without reading audio."""
    page_html = _beatport_page_html(url)
    tracks = _tracks_from_beatport_html(page_html)
    if not tracks:
        raise InputError(
            "No tracks were found on this Beatport page. The page may be private or "
            "Beatport may have changed its public page format."
        )
    return tracks


def bandcamp_tracks(url: str) -> List[Track]:
    """Read track names from a public Bandcamp album or track page."""
    try:
        import requests
    except ImportError as error:
        raise InputError("Bandcamp support is still installing. Restart the app and try again.") from error

    item_type, _slug = parse_bandcamp_url(url)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }
    try:
        response = requests.get(url, headers=headers, timeout=20)
        response.raise_for_status()
    except requests.RequestException as error:
        raise InputError("Bandcamp could not open this link. Check the link and try again.") from error

    tracks = _tracks_from_bandcamp_html(response.text, item_type)
    if not tracks:
        raise InputError(
            "No tracks were found on this Bandcamp page. The page may be private or "
            "Bandcamp may have changed its public page format."
        )
    return tracks


def _tracks_from_bandcamp_html(page_html: str, item_type: str) -> List[Track]:
    """Read catalog tracks from a public Bandcamp page, ignoring stream URLs."""
    data = _bandcamp_tralbum_data(page_html)
    genre = ""
    structured: List[Any] = []
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        soup = None
    else:
        soup = BeautifulSoup(page_html, "html.parser")
        genre = _bandcamp_page_genre(soup)
        if data is None:
            node = soup.find(attrs={"data-tralbum": True})
            if node is not None:
                try:
                    data = json.loads(node.get("data-tralbum") or "")
                except json.JSONDecodeError:
                    data = None
        for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
            if not script.string:
                continue
            try:
                structured.append(json.loads(script.string))
            except json.JSONDecodeError:
                continue
    tracks = _bandcamp_tracks_from_tralbum(data, item_type, genre) if isinstance(data, dict) else []
    if tracks:
        return _unique_tracks(tracks)
    parsed: List[Track] = []
    for node in structured:
        parsed.extend(_bandcamp_tracks_from_structured_data(node, item_type, genre))
    return _unique_tracks(parsed)


def _bandcamp_tralbum_data(page_html: str) -> Optional[Dict[str, Any]]:
    """Pull Bandcamp's embedded TralbumData object without executing the page."""
    attribute = re.search(r"""data-tralbum=(["'])(.*?)\1""", page_html, re.I | re.S)
    if attribute:
        try:
            parsed = json.loads(html.unescape(attribute.group(2)))
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            return parsed
    marker = re.search(r"\bTralbumData\s*=\s*", page_html)
    if not marker:
        return None
    start = page_html.find("{", marker.end())
    if start < 0:
        return None
    blob = _json_object_at(page_html, start)
    if not blob:
        return None
    try:
        parsed = json.loads(blob)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _json_object_at(text: str, start: int) -> str:
    """Return the JSON object that begins at start, respecting quoted braces."""
    depth = 0
    in_string = False
    escape = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
    return ""


def _bandcamp_page_genre(soup: Any) -> str:
    container = soup.select_one(".tralbum-tags") if soup is not None else None
    if container is None:
        return ""
    for link in container.select("a.tag"):
        genre = _spotify_text(link.get_text())
        if genre:
            return genre
    return ""


def _bandcamp_artist_name(value: Any, fallback: str = "") -> str:
    if isinstance(value, dict):
        value = value.get("name") or value.get("title")
    if isinstance(value, list):
        names = [_bandcamp_artist_name(item) for item in value]
        names = [name for name in names if name]
        return ", ".join(names) or fallback
    text = _spotify_text(value)
    return text or fallback


def _bandcamp_release_date(*values: Any) -> str:
    for value in values:
        if isinstance(value, dict):
            iso = release_date_text(value)
            if iso:
                return iso
            continue
        text = _spotify_text(value)
        if not text:
            continue
        iso = release_date_text(text)
        if iso:
            return iso
        match = _BANDCAMP_DATE.search(text)
        if not match:
            continue
        month = _BANDCAMP_MONTHS.get(match.group(2)[:3].casefold())
        if not month:
            continue
        try:
            return datetime(int(match.group(3)), month, int(match.group(1))).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


def _bandcamp_duration_ms(value: Any) -> int:
    """Bandcamp trackinfo stores duration in seconds."""
    if isinstance(value, str) and value.upper().startswith("P"):
        return _iso8601_duration_ms(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    if number <= 0:
        return 0
    if number >= 20_000:
        return int(number)
    return int(round(number * 1000))


def _iso8601_duration_ms(value: str) -> int:
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        value.strip(),
        re.I,
    )
    if not match or not any(match.groups()):
        return 0
    days, hours, minutes, seconds = match.groups()
    total = (
        int(days or 0) * 86400
        + int(hours or 0) * 3600
        + int(minutes or 0) * 60
        + float(seconds or 0)
    )
    return int(round(total * 1000)) if total > 0 else 0


def _bandcamp_tracks_from_tralbum(data: Dict[str, Any], item_type: str, genre: str) -> List[Track]:
    trackinfo = data.get("trackinfo")
    if not isinstance(trackinfo, list):
        return []
    album_artist = _bandcamp_artist_name(data.get("artist"))
    current = data.get("current") if isinstance(data.get("current"), dict) else {}
    released_at = _bandcamp_release_date(
        data.get("album_release_date"),
        current.get("release_date"),
    )
    entries: List[Tuple[Any, int, int, Track]] = []
    for index, item in enumerate(trackinfo, start=1):
        if not isinstance(item, dict):
            continue
        title = _spotify_text(item.get("title"))
        if not title:
            continue
        track_num = _optional_int(item.get("track_num")) or index
        entries.append((
            item.get("id"),
            track_num,
            index,
            Track(
                title=title,
                artist=_bandcamp_artist_name(item.get("artist"), album_artist),
                duration_ms=_bandcamp_duration_ms(item.get("duration")),
                genre=genre,
                released_at=released_at,
            ),
        ))
    if item_type == "track":
        entries = _bandcamp_current_entry(entries, current)
    entries.sort(key=lambda row: (row[1], row[2]))
    return [row[3] for row in entries]


def _bandcamp_current_entry(
    entries: List[Tuple[Any, int, int, Track]],
    current: Dict[str, Any],
) -> List[Tuple[Any, int, int, Track]]:
    """Keep the requested song when a track page also lists the rest of the album."""
    if len(entries) <= 1:
        return entries
    current_id = current.get("id")
    if current_id is not None:
        matched = [entry for entry in entries if entry[0] == current_id]
        if matched:
            return matched[:1]
    current_title = _spotify_text(current.get("title")).casefold()
    if current_title:
        matched = [entry for entry in entries if entry[3].title.casefold() == current_title]
        if matched:
            return matched[:1]
    return entries[:1]


def _bandcamp_tracks_from_structured_data(data: Any, item_type: str, genre: str) -> List[Track]:
    tracks: List[Track] = []
    for node in _bandcamp_structured_nodes(data):
        kind_value = node.get("@type")
        kind = " ".join(str(item) for item in kind_value) if isinstance(kind_value, list) else str(kind_value or "")
        if "MusicAlbum" in kind or kind == "MusicPlaylist":
            released_at = _bandcamp_release_date(node)
            album_artist = _bandcamp_artist_name(node.get("byArtist"))
            listing = node.get("track") or {}
            elements = listing.get("itemListElement") if isinstance(listing, dict) else listing
            if not isinstance(elements, list):
                continue
            for element in elements:
                if not isinstance(element, dict):
                    continue
                item = element.get("item") if isinstance(element.get("item"), dict) else element
                title = _spotify_text(item.get("name") or item.get("title"))
                if not title:
                    continue
                tracks.append(Track(
                    title=title,
                    artist=_bandcamp_artist_name(item.get("byArtist"), album_artist),
                    duration_ms=_bandcamp_duration_ms(item.get("duration")),
                    genre=genre,
                    released_at=released_at or _bandcamp_release_date(item),
                ))
        elif item_type == "track" and "MusicRecording" in kind and not tracks:
            title = _spotify_text(node.get("name"))
            if title:
                tracks.append(Track(
                    title=title,
                    artist=_bandcamp_artist_name(node.get("byArtist")),
                    duration_ms=_bandcamp_duration_ms(node.get("duration")),
                    genre=genre,
                    released_at=_bandcamp_release_date(node),
                ))
    return tracks


def _bandcamp_structured_nodes(data: Any) -> List[Dict[str, Any]]:
    if isinstance(data, list):
        nodes: List[Dict[str, Any]] = []
        for item in data:
            nodes.extend(_bandcamp_structured_nodes(item))
        return nodes
    if not isinstance(data, dict):
        return []
    nodes = []
    graph = data.get("@graph")
    if isinstance(graph, list):
        for item in graph:
            nodes.extend(_bandcamp_structured_nodes(item))
    nodes.append(data)
    return nodes


def shazam_tracks(url: str) -> List[Track]:
    """Read song metadata from a public Shazam song page without reading audio."""
    _item_type, song_id = parse_shazam_url(url)
    page_html, final_url = _shazam_page_html(url)
    try:
        _final_type, final_id = parse_shazam_url(final_url)
    except InputError:
        final_id = song_id
    tracks = _tracks_from_shazam_html(page_html, final_id)
    if not tracks:
        raise InputError(
            "No song details were found on this Shazam page. The page may be private or "
            "Shazam may have changed its public page format."
        )
    return tracks


def _shazam_page_html(url: str, timeout: int = 20) -> Tuple[str, str]:
    """Fetch a public Shazam page, retrying and falling back to browser TLS."""
    try:
        import requests
    except ImportError as error:
        raise InputError("Shazam support is still installing. Restart the app and try again.") from error

    try:
        from curl_cffi import requests as browser_requests
    except ImportError:
        browser_requests = None

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "sec-ch-ua": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"macOS"',
    }
    last_error: Optional[Exception] = None
    for attempt in range(3):
        try:
            response = requests.get(url, headers=headers, timeout=timeout)
            if response.status_code == 404:
                raise InputError("This Shazam song page was not found. Check that the link still exists.")
            if 200 <= response.status_code < 300:
                final_url = response.url if isinstance(getattr(response, "url", None), str) else url
                return response.text, final_url
            last_error = RuntimeError(f"Shazam returned HTTP {response.status_code}.")
        except requests.RequestException as error:
            last_error = error

        if browser_requests is not None:
            try:
                response = browser_requests.get(
                    url,
                    impersonate="chrome",
                    headers={"Accept-Language": "en-US,en;q=0.9"},
                    timeout=timeout,
                )
                if response.status_code == 404:
                    raise InputError("This Shazam song page was not found. Check that the link still exists.")
                if 200 <= response.status_code < 300:
                    final_url = response.url if isinstance(getattr(response, "url", None), str) else url
                    return response.text, final_url
                last_error = RuntimeError(f"Shazam returned HTTP {response.status_code}.")
            except InputError:
                raise
            except Exception as error:
                last_error = error
        if attempt < 2:
            time.sleep(0.4 * (attempt + 1))
    raise InputError(
        "Shazam could not open this link. Check your connection and that the song link is "
        "public, then try again."
    ) from last_error


_JSON_LD_SCRIPT = re.compile(
    r"""<script[^>]*type=["']application/ld\+json["'][^>]*>(.*?)</script>""",
    re.I | re.S,
)


def _tracks_from_shazam_html(page_html: str, song_id: str = "") -> List[Track]:
    """Read the song's schema.org MusicRecording metadata from a Shazam page."""
    recordings = [
        node for node in _shazam_structured_nodes(page_html)
        if _is_music_recording(node)
    ]
    if song_id:
        identified = [
            node for node in recordings
            if str(node.get("@id") or node.get("url") or "")
        ]
        if identified:
            recordings = [
                node for node in identified
                if song_id in str(node.get("@id") or node.get("url") or "")
            ]
    for node in recordings:
        track = _shazam_track_from_node(node)
        if track is not None:
            return [track]
    return []


def _shazam_structured_nodes(page_html: str) -> List[Dict[str, Any]]:
    nodes: List[Dict[str, Any]] = []
    for body in _JSON_LD_SCRIPT.findall(page_html):
        try:
            data = json.loads(html.unescape(body.strip()))
        except json.JSONDecodeError:
            continue
        nodes.extend(_bandcamp_structured_nodes(data))
    return nodes


def _is_music_recording(node: Dict[str, Any]) -> bool:
    kind = node.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return any("MusicRecording" in str(item or "") for item in kinds)


def _shazam_track_from_node(node: Dict[str, Any]) -> Optional[Track]:
    title = _spotify_text(node.get("name") or node.get("title"))
    if not title:
        return None
    duration = node.get("duration")
    duration_ms = (
        _optional_int(duration)
        if isinstance(duration, (int, float))
        else _iso8601_duration_ms(str(duration or ""))
    )
    return Track(
        title=title,
        artist=_shazam_artist_name(node.get("byArtist") or node.get("creator")),
        duration_ms=duration_ms,
        genre=_shazam_genre(node.get("genre") or node.get("genres")),
        released_at=release_date_text(node),
    )


def _shazam_artist_name(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("name") or value.get("title")
    if isinstance(value, list):
        names = [_shazam_artist_name(item) for item in value]
        return ", ".join(name for name in names if name)
    return _spotify_text(value)


def _shazam_genre(value: Any) -> str:
    if isinstance(value, list):
        for item in value:
            genre = _shazam_genre(item)
            if genre:
                return genre
        return ""
    if isinstance(value, dict):
        return _spotify_text(value.get("name") or value.get("title"))
    return _spotify_text(value)


def _tracks_from_beatport_html(html: str) -> List[Track]:
    """Read catalog tracks from a public Beatport HTML page."""
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return []
    soup = BeautifulSoup(html, "html.parser")
    tracks: List[Track] = []
    next_data = soup.find("script", id="__NEXT_DATA__")
    if next_data and next_data.string:
        try:
            tracks.extend(_beatport_tracks_from_data(json.loads(next_data.string)))
        except json.JSONDecodeError:
            pass
    for structured_data in soup.find_all("script", attrs={"type": "application/ld+json"}):
        if structured_data.string:
            try:
                tracks.extend(_beatport_tracks_from_structured_data(json.loads(structured_data.string)))
            except json.JSONDecodeError:
                pass
    return _unique_tracks(tracks)


def beatport_catalog_match(track: Track) -> Optional[Track]:
    """Find genre, BPM, and key for a track on Beatport's public search page."""
    query = track.search_query.strip()
    if not query:
        return None
    url = "https://www.beatport.com/search/tracks?q=" + quote_plus(query)
    try:
        page_html = _beatport_page_html(url, timeout=12)
    except InputError:
        return None
    return pick_catalog_track(track, _tracks_from_beatport_html(page_html))


def pick_catalog_track(wanted: Track, candidates: List[Track]) -> Optional[Track]:
    """Choose the Beatport row that matches this artist and title."""
    want_title = normalized_track_key(wanted.title)
    want_artist = normalized_track_key(wanted.artist)
    if not want_title:
        return None
    best: Optional[Track] = None
    best_score = 0
    for candidate in candidates:
        if not (candidate.bpm or candidate.genre or candidate.musical_key or candidate.camelot):
            continue
        title = normalized_track_key(candidate.title)
        artist = normalized_track_key(candidate.artist)
        if title != want_title and want_title not in title and title not in want_title:
            continue
        if want_artist and artist and want_artist not in artist and artist not in want_artist:
            continue
        score = 5 if title == want_title else 3
        if want_artist and artist and (want_artist == artist or want_artist in artist or artist in want_artist):
            score += 4
        elif want_artist and not artist:
            score -= 2
        if "original mix" in candidate.mix_name.casefold():
            score += 1
        if score > best_score:
            best = candidate
            best_score = score
    if best is None or best_score < 3:
        return None
    return best


def merge_catalog_track(track: Track, match: Track) -> Track:
    """Fill missing genre, BPM, key, and release date from a catalog match."""
    from genre_sources import useful_genre
    return replace(
        track,
        bpm=track.bpm or match.bpm,
        musical_key=track.musical_key or match.musical_key,
        camelot=track.camelot or match.camelot,
        genre=track.genre if useful_genre(track.genre) else match.genre if useful_genre(match.genre) else "",
        mix_name=track.mix_name or match.mix_name,
        released_at=track.released_at or match.released_at,
        analysis_source=track.analysis_source or match.analysis_source or "beatport",
    )


def _beatport_tracks_from_data(data: Any) -> List[Track]:
    """Collect catalog tracks from Beatport page JSON, ignoring related albums."""
    queries = _beatport_dehydrated_queries(data)
    tracks: List[Track] = []
    if queries:
        for query in queries:
            if _is_beatport_recommendation_query(query.get("queryKey")):
                continue
            tracks.extend(_collect_beatport_tracks(query.get("state", {}).get("data")))
        if tracks:
            return tracks
    return _collect_beatport_tracks(data, skip_recommendations=True)


def _beatport_dehydrated_queries(data: Any) -> List[Dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    queries = (
        data.get("props", {})
        .get("pageProps", {})
        .get("dehydratedState", {})
        .get("queries")
    )
    if not isinstance(queries, list):
        return []
    return [query for query in queries if isinstance(query, dict)]


def _is_beatport_recommendation_query(query_key: Any) -> bool:
    try:
        text = json.dumps(query_key).casefold()
    except (TypeError, ValueError):
        text = str(query_key or "").casefold()
    return "recommend" in text


def _collect_beatport_tracks(node: Any, skip_recommendations: bool = False) -> List[Track]:
    tracks: List[Track] = []

    def walk(value: Any, path: str = "") -> None:
        if skip_recommendations and "recommend" in path.casefold():
            return
        track = _beatport_track_from_node(value)
        if track is not None:
            tracks.append(track)
            return
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, f"{path}.{key}" if path else str(key))
        elif isinstance(value, list):
            for child in value:
                walk(child, path)

    walk(node)
    return tracks


def _beatport_artist_names(node: Dict[str, Any]) -> List[str]:
    names: List[str] = []
    seen = set()
    for key in ("artists", "remixers"):
        artists = node.get(key)
        if not isinstance(artists, list):
            continue
        for artist in artists:
            if isinstance(artist, dict):
                name = str(artist.get("name") or artist.get("artist_name") or "").strip()
            elif isinstance(artist, str):
                name = artist.strip()
            else:
                continue
            folded = name.casefold()
            if name and folded not in seen:
                seen.add(folded)
                names.append(name)
    return names


def _beatport_duration_ms(node: Dict[str, Any]) -> int:
    for key in ("track_length_ms", "length_ms"):
        value = node.get(key)
        if isinstance(value, (int, float)) and value > 0:
            return int(value)
    length = node.get("length")
    if isinstance(length, (int, float)) and length > 1000:
        return int(length)
    if isinstance(length, str) and ":" in length:
        try:
            parts = [int(part) for part in length.split(":")]
        except ValueError:
            return 0
        if len(parts) == 2:
            return (parts[0] * 60 + parts[1]) * 1000
        if len(parts) == 3:
            return (parts[0] * 3600 + parts[1] * 60 + parts[2]) * 1000
    return 0


def _beatport_track_from_node(node: Any) -> Optional[Track]:
    if not isinstance(node, dict):
        return None
    if "track_count" in node and "mix_name" not in node:
        return None
    artists = _beatport_artist_names(node)
    title = str(node.get("track_name") or node.get("name") or "").strip()
    if not title or not artists:
        return None
    has_mix = "mix_name" in node
    has_duration = any(key in node for key in ("length", "length_ms", "track_length_ms"))
    if not has_mix and not has_duration:
        return None
    mix = str(node.get("mix_name") or "").strip()
    if _should_append_beatport_mix(title, mix):
        title = f"{title} ({mix})"
    musical_key, camelot = _beatport_key_fields(node)
    return Track(
        title=title,
        artist=", ".join(artists),
        duration_ms=_beatport_duration_ms(node),
        bpm=_beatport_bpm(node),
        musical_key=musical_key,
        camelot=camelot,
        genre=_beatport_genre(node),
        mix_name=mix,
        analysis_source="beatport",
        released_at=release_date_text(node),
    )


def _beatport_bpm(node: Dict[str, Any]) -> int:
    value = node.get("bpm")
    try:
        bpm = int(round(float(value)))
    except (TypeError, ValueError):
        return 0
    return bpm if 50 <= bpm <= 220 else 0


def _beatport_genre(node: Dict[str, Any]) -> str:
    for key in ("genre", "genres", "sub_genre", "subgenre"):
        value = node.get(key)
        if isinstance(value, dict):
            name = str(value.get("name") or "").strip()
            if name:
                return name
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict) and item.get("name"):
                    return str(item["name"]).strip()
                if isinstance(item, str) and item.strip():
                    return item.strip()
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _beatport_key_fields(node: Dict[str, Any]) -> Tuple[str, str]:
    raw = node.get("key") or node.get("key_name") or ""
    if isinstance(raw, dict):
        name = str(raw.get("name") or raw.get("standard") or raw.get("short_name") or "").strip()
    else:
        name = str(raw or "").strip()
    camelot = camelot_from_key(raw) or camelot_from_key(name)
    return name, camelot


def _should_append_beatport_mix(title: str, mix: str) -> bool:
    if not mix or mix.casefold() in title.casefold():
        return False
    generic_mix = mix.casefold() in {"original mix", "original"}
    title_already_versioned = re.search(r"\b(mix|remix|edit|rework)\b", title, re.I)
    return not (generic_mix and title_already_versioned)


def _beatport_tracks_from_structured_data(data: Any) -> List[Track]:
    nodes = data if isinstance(data, list) else [data]
    tracks: List[Track] = []
    for node in nodes:
        if not isinstance(node, dict):
            continue
        node_type = node.get("@type")
        if node_type not in {"MusicRecording", "MusicPlaylist", "ItemList"}:
            continue
        items = node.get("track") or node.get("itemListElement") or [node]
        if not isinstance(items, list):
            items = [items]
        for item in items:
            item = item.get("item", item) if isinstance(item, dict) else {}
            if not isinstance(item, dict):
                continue
            title = str(item.get("name", "")).strip()
            artist = item.get("byArtist") or item.get("artist") or ""
            if isinstance(artist, dict):
                artist = artist.get("name", "")
            elif isinstance(artist, list):
                artist = ", ".join(
                    entry.get("name", "") if isinstance(entry, dict) else str(entry) for entry in artist
                )
            if title and str(artist).strip():
                tracks.append(Track(
                    title=title,
                    artist=str(artist).strip(),
                    released_at=release_date_text(item) or release_date_text(node),
                ))
    return tracks


def _unique_tracks(tracks: List[Track]) -> List[Track]:
    unique: List[Track] = []
    seen = set()
    for track in tracks:
        if not track.title:
            continue
        key = (track.artist.casefold(), track.title.casefold(), track.direct_url.casefold())
        if key not in seen:
            seen.add(key)
            unique.append(track)
    return unique


YOUTUBE_SEARCH_RESULTS = 5
_YOUTUBE_LONG_SET_HINTS = (
    "dj set",
    "full set",
    "live at",
    "live from",
    "hour mix",
    "hours mix",
    "1 hour",
    "continuous mix",
    "megamix",
    "compilation",
    "karaoke",
)


_YOUTUBE_OFFICIAL_VIDEO = re.compile(
    r"\bofficial\s+(?:music\s+)?video\b|\bofficial\s+visuali[sz]er\b",
    re.I,
)


def is_official_video_title(title: Any) -> bool:
    """Return True for YouTube results explicitly marked as an official video."""
    return bool(_YOUTUBE_OFFICIAL_VIDEO.search(str(title or "")))


def _normalized_search_tokens(value: str) -> set:
    return set(re.findall(r"[a-z0-9]+", value.casefold()))


def choose_youtube_result(track: Track, entries: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Pick the YouTube search hit that best matches the requested mix and length."""
    scored: List[Tuple[float, Dict[str, Any]]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if is_official_video_title(entry.get("title")):
            continue
        scored.append((_youtube_match_score(track, entry), entry))
    if not scored:
        return None
    scored.sort(key=lambda item: item[0], reverse=True)
    return scored[0][1]


def _youtube_match_score(track: Track, entry: Dict[str, Any]) -> float:
    video_title = str(entry.get("title") or "").strip()
    if is_official_video_title(video_title):
        return -999.0
    query_tokens = _normalized_search_tokens(track.search_query)
    title_tokens = _normalized_search_tokens(video_title)
    score = (len(query_tokens & title_tokens) / len(query_tokens)) if query_tokens else 0.0
    title_cf = video_title.casefold()
    if any(hint in title_cf for hint in _YOUTUBE_LONG_SET_HINTS):
        score -= 0.6
    duration = entry.get("duration") or 0
    try:
        duration = float(duration)
    except (TypeError, ValueError):
        duration = 0
    expected = track.duration_ms / 1000 if track.duration_ms else 0
    if expected and duration:
        delta = abs(duration - expected)
        if delta <= 15:
            score += 0.5
        elif delta <= 45:
            score += 0.25
        elif duration > expected * 2.5 or (expected < 600 and duration > 900):
            score -= 0.8
    elif duration > 900:
        score -= 0.4
    return score


def _youtube_result_url(entry: Dict[str, Any]) -> str:
    url = str(entry.get("webpage_url") or entry.get("url") or "").strip()
    if entry.get("ie_key") == "Youtube" and url and not url.startswith("http"):
        return f"https://www.youtube.com/watch?v={url}"
    return url


YOUTUBE_MANUAL_SEARCH_RESULTS = 8


def _format_clock_duration(seconds: float) -> str:
    total = int(seconds)
    if total <= 0:
        return ""
    minutes, secs = divmod(total, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def youtube_search_hits(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Normalize yt-dlp search entries into picker rows for the local UI."""
    hits: List[Dict[str, Any]] = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        url = _youtube_result_url(entry)
        if not url or url in seen:
            continue
        seen.add(url)
        duration = entry.get("duration") or 0
        try:
            duration = float(duration)
        except (TypeError, ValueError):
            duration = 0
        title = str(entry.get("title") or "YouTube item").strip()
        if is_official_video_title(title):
            continue
        hits.append({
            "title": title,
            "channel": str(entry.get("uploader") or entry.get("channel") or "").strip(),
            "duration": int(duration) if duration else 0,
            "duration_ms": int(duration * 1000) if duration else 0,
            "duration_label": _format_clock_duration(duration),
            "url": url,
            "released_at": release_date_text(entry),
        })
    return hits


def search_youtube(query: str, browser: str = "") -> List[Dict[str, Any]]:
    """Search YouTube for a free-text artist/title query without downloading."""
    value = " ".join(str(query or "").split()).strip()
    if not value:
        raise InputError("Enter a song title or artist to search.")
    try:
        import yt_dlp
    except ImportError as error:
        raise InputError("Download support is still installing. Restart the app and try again.") from error
    options: Dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": "in_playlist",
        "noplaylist": True,
    }
    if browser:
        options["cookiesfrombrowser"] = (browser,)
    try:
        with yt_dlp.YoutubeDL(options) as searcher:
            info = searcher.extract_info(
                f"ytsearch{YOUTUBE_MANUAL_SEARCH_RESULTS}:{value}",
                download=False,
            )
    except Exception as error:
        raise InputError("YouTube could not search for this song. Check the query or sign-in option.") from error
    entries = [
        entry for entry in (info.get("entries") or [] if isinstance(info, dict) else [])
        if isinstance(entry, dict)
    ]
    hits = youtube_search_hits(entries)
    if not hits:
        raise InputError("YouTube did not return any videos for this search.")
    return hits


def safe_filename(value: str, fallback: str = "audio") -> str:
    """Create a cross-platform filename stem from service metadata."""
    normalized = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value)
    normalized = re.sub(r"\s+", " ", normalized).strip(" .")
    return (normalized[:160].rstrip(" .") or fallback)


def output_filename_stem(track: Track, payload: Dict[str, Any]) -> str:
    """Name search downloads from the YouTube video, not the typed query."""
    if str(payload.get("source", "")).lower() == "search" and track.direct_url:
        return "%(title)s"
    if track.artist:
        return safe_filename(f"{track.artist} - {track.title}")
    if track.direct_url:
        return "%(title)s"
    return safe_filename(track.title)


def year_month_save_directory(
    root: Path,
    enabled: bool,
    when: Optional[datetime] = None,
) -> Path:
    """Return the music folder, or root/YYYY/MM for the given date."""
    if not enabled:
        return root
    stamp = when or datetime.now()
    return root / f"{stamp:%Y}" / f"{stamp:%m}"


def year_save_directory(root: Path, when: Optional[datetime] = None) -> Path:
    """Return the parent year folder <library>/YYYY."""
    stamp = when or datetime.now()
    return root / f"{stamp:%Y}"


def track_release_year(
    track: Track,
    fallback: Optional[datetime] = None,
) -> Tuple[int, bool]:
    """Return (year, known). Providers supply the date; otherwise use fallback."""
    parsed = parse_provider_datetime(track.released_at)
    if parsed and 1900 <= parsed.year <= 2100:
        return parsed.year, True
    return (fallback or datetime.now()).year, False


_PROVIDER_DATE_KEYS = (
    "publish_date",
    "new_release_date",
    "release_date",
    "releaseDate",
    "released_at",
    "releasedAt",
    "date_published",
    "datePublished",
    "upload_date",
    "uploadDate",
    "release_year",
    "year",
    "timestamp",
    "date",
)


def parse_provider_datetime(value: Any) -> Optional[datetime]:
    """Parse a provider release or upload date into year/month (and day when known)."""
    if value in (None, False, ""):
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, dict):
        for key in _PROVIDER_DATE_KEYS + ("isoString", "iso"):
            parsed = parse_provider_datetime(value.get(key))
            if parsed:
                return parsed
        year = _optional_int(value.get("year"))
        if 1900 <= year <= 2100:
            month = _optional_int(value.get("month"))
            return datetime(year, month if 1 <= month <= 12 else 1, 1)
        return None
    if isinstance(value, (int, float)):
        number = int(value)
        if number >= 1_000_000_000_000:
            number = number // 1000
        if number >= 1_000_000_000:
            try:
                return datetime.fromtimestamp(number)
            except (OSError, OverflowError, ValueError):
                return None
        text = str(number)
    else:
        text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{8}", text):
        try:
            return datetime.strptime(text, "%Y%m%d")
        except ValueError:
            return None
    match = re.match(r"^(\d{4})(?:[-/.](\d{1,2}))?(?:[-/.](\d{1,2}))?", text)
    if match and (match.group(2) or re.fullmatch(r"\d{4}", text)):
        year = int(match.group(1))
        month = int(match.group(2) or 1)
        day = int(match.group(3) or 1)
        if 1900 <= year <= 2100 and 1 <= month <= 12:
            try:
                return datetime(year, month, day)
            except ValueError:
                return datetime(year, month, 1)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00")[:19])
        return parsed.replace(tzinfo=None)
    except ValueError:
        return None


def provider_datetime_from_node(node: Any) -> Optional[datetime]:
    """Read a release/upload date from a Spotify, Beatport, or YouTube metadata object."""
    if not isinstance(node, dict):
        return parse_provider_datetime(node)
    for key in _PROVIDER_DATE_KEYS:
        parsed = parse_provider_datetime(node.get(key))
        if parsed:
            return parsed
    for nested_key in ("album", "release", "track"):
        nested = node.get(nested_key)
        if isinstance(nested, dict):
            parsed = provider_datetime_from_node(nested)
            if parsed:
                return parsed
    return None


def release_date_text(value: Any) -> str:
    """Normalize provider metadata to YYYY-MM-DD, or empty when unknown."""
    parsed = provider_datetime_from_node(value)
    return parsed.strftime("%Y-%m-%d") if parsed else ""


def crate_datetime(track: Track, fallback: Optional[datetime] = None) -> datetime:
    """Prefer the provider release date; otherwise use the current (or given) date."""
    parsed = parse_provider_datetime(track.released_at)
    if parsed:
        return parsed
    return fallback or datetime.now()


def playlist_crate_directory(
    root: Path,
    enabled: bool,
    saved_paths: List[Path],
    fallback: datetime,
) -> Path:
    """Keep the playlist with the tracks when they share a month; otherwise use today."""
    if not enabled:
        return root
    by_folder: Dict[Path, Path] = {}
    for path in saved_paths:
        if not path:
            continue
        by_folder.setdefault(path.resolve().parent, path.parent)
    if len(by_folder) == 1:
        return next(iter(by_folder.values()))
    return year_month_save_directory(root, True, fallback)


def rekordbox_file_tags(track: Track, payload: Dict[str, Any]) -> Dict[str, str]:
    """Build file tags Rekordbox reads on import.

    MP3 frames: Genre (TCON), BPM (TBPM), Key (TKEY), Year (date), Grouping, Comments.
    TKEY uses classic notation (Am, F#) so Rekordbox can display it as Camelot.
    My Tags and colour labels live only in Rekordbox's database.
    """
    tags: Dict[str, str] = {}
    source = str(payload.get("source", "")).lower()
    if source != "search":
        if track.title and track.title != "YouTube item":
            tags["title"] = track.title
        if track.artist:
            tags["artist"] = track.artist
    from genre_sources import useful_genre
    if useful_genre(track.genre):
        tags["genre"] = track.genre
    if track.bpm:
        tags["TBPM"] = str(track.bpm)
    classic_key = rekordbox_key(track.musical_key, track.camelot)
    if classic_key:
        tags["TKEY"] = classic_key
    playlist_name = str(payload.get("playlist_name") or "").strip()
    crate = str(payload.get("crate") or "").strip()
    grouping = playlist_name or crate
    if grouping:
        tags["grouping"] = grouping
    camelot = camelot_from_key(track.camelot) or camelot_from_key(track.musical_key)
    comment_parts: List[str] = []
    for part in (playlist_name, crate, track.genre, str(track.bpm) if track.bpm else "", camelot):
        if part and part not in comment_parts:
            comment_parts.append(part)
    if comment_parts:
        tags["comment"] = " | ".join(comment_parts)
    released = parse_provider_datetime(track.released_at)
    if released:
        tags["date"] = f"{released:%Y}"
    return tags


def tags_for_container(audio_path: Path, tags: Dict[str, str]) -> Dict[str, str]:
    """Rename BPM and key keys for containers other than MP3."""
    mapped = {key: value for key, value in tags.items() if value}
    suffix = audio_path.suffix.lower()
    if suffix in {".flac", ".opus"}:
        if mapped.get("TBPM"):
            mapped["BPM"] = mapped.pop("TBPM")
        if mapped.get("TKEY"):
            mapped["INITIALKEY"] = mapped.pop("TKEY")
    elif suffix in {".m4a", ".mp4"}:
        if mapped.get("TBPM"):
            mapped["tmpo"] = mapped.pop("TBPM")
    return mapped


def write_rekordbox_tags(audio_path: Path, tags: Dict[str, str]) -> None:
    """Rewrite tags in place without re-encoding the audio."""
    mapped = tags_for_container(audio_path, tags)
    if not mapped or not audio_path.is_file():
        return
    temporary = audio_path.with_name(f".{audio_path.stem}.retag{audio_path.suffix}")
    command = [
        ffmpeg_path(),
        "-y",
        "-i",
        str(audio_path),
        "-map",
        "0:a",
        "-c",
        "copy",
    ]
    if audio_path.suffix.lower() == ".mp3":
        command.extend(["-id3v2_version", "3"])
    command.extend(ffmpeg_metadata_args(mapped))
    command.append(str(temporary))
    try:
        result = subprocess.run(command, capture_output=True, text=True)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    if result.returncode != 0 or not temporary.is_file():
        temporary.unlink(missing_ok=True)
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        raise InputError(detail[-1] if detail else "Could not write Rekordbox tags.")
    temporary.replace(audio_path)


def ffmpeg_metadata_args(tags: Dict[str, str]) -> List[str]:
    """Turn tag names into ffmpeg -metadata arguments."""
    args: List[str] = []
    for key, value in tags.items():
        if value:
            args.extend(["-metadata", f"{key}={value}"])
    return args


def ffmpeg_path() -> str:
    """Locate the per-platform ffmpeg binary installed by imageio-ffmpeg."""
    try:
        import imageio_ffmpeg
    except ImportError as error:
        raise InputError("Audio conversion support is still installing. Restart the app and try again.") from error
    return imageio_ffmpeg.get_ffmpeg_exe()


def normalized_track_key(value: str) -> str:
    """Normalize a title or filename for conservative duplicate detection."""
    value = Path(value).stem
    value = re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", value, flags=re.UNICODE))
    return value.casefold().strip()


class LibraryHistory:
    """Persistent, non-destructive index of downloads and existing library files."""

    def __init__(self, history_path: Optional[Path] = None) -> None:
        self.path = history_path or application_data_directory() / "history.json"
        self._lock = threading.RLock()

    def entries(self) -> List[Dict[str, Any]]:
        with self._lock:
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError, OSError):
                return []
        if not isinstance(raw, list):
            return []
        entries = []
        for item in raw:
            if not isinstance(item, dict) or not item.get("path"):
                continue
            path = Path(str(item["path"]))
            entry = dict(item)
            entry["available"] = path.is_file()
            entries.append(entry)
        return sorted(entries, key=lambda item: str(item.get("downloaded_at", "")), reverse=True)

    def record(
        self,
        path: Path,
        track: Track,
        source: str,
        audio_format: str,
        playlist_id: str,
        source_url: str = "",
    ) -> Dict[str, Any]:
        resolved = path.expanduser().resolve()
        entry = {
            "id": uuid.uuid4().hex,
            "title": track.title or resolved.stem,
            "artist": track.artist,
            "label": track.label if track.title != "YouTube item" else resolved.stem,
            "path": str(resolved),
            "format": audio_format,
            "source": source,
            "source_url": source_url,
            "playlist_id": playlist_id,
            "downloaded_at": datetime.now(timezone.utc).isoformat() if source != "existing" else "",
            "download_confirmed": source != "existing",
            "released_at": track.released_at,
            "available": True,
        }
        with self._lock:
            existing = self._read_unlocked()
            previous = next((item for item in existing if str(item.get("path")) == str(resolved)), None)
            if previous:
                if source == "existing":
                    confirmed = previous.get("download_confirmed", previous.get("source") != "existing")
                    entry["download_confirmed"] = confirmed
                    entry["downloaded_at"] = previous.get("downloaded_at", "") if confirmed else ""
                entry["released_at"] = track.released_at or previous.get("released_at", "")
                entry = {**previous, **entry, "id": previous["id"], "archived": previous.get("archived", False)}
            existing = [item for item in existing if str(item.get("path")) != str(resolved)]
            existing.insert(0, entry)
            self._write_unlocked(existing)
        return entry

    def set_archived(self, entry_ids: List[str], archived: bool) -> None:
        """Persist history visibility without touching the audio files."""
        if not isinstance(entry_ids, list) or not entry_ids or any(not isinstance(item, str) for item in entry_ids):
            raise InputError("Choose one or more history items.")
        if not isinstance(archived, bool):
            raise InputError("Archive state must be true or false.")
        with self._lock:
            entries = self._read_unlocked()
            selected = set(entry_ids)
            if not selected.issubset({entry.get("id") for entry in entries}):
                raise InputError("A history item was not found. Refresh the library and try again.")
            for entry in entries:
                if entry.get("id") in selected:
                    entry["archived"] = archived
            self._write_unlocked(entries)

    def scan(self, directory: Path) -> Dict[str, Any]:
        from library_metadata import scan_library
        return scan_library(self, directory)

    def audio_index(self, directory: Path) -> Dict[str, Path]:
        """Map normalized artist-title keys to audio files under a library root."""
        index: Dict[str, Path] = {}
        if not directory.is_dir():
            return index
        for path in directory.rglob("*"):
            if path.is_file() and path.suffix.casefold() in AUDIO_EXTENSIONS:
                index.setdefault(normalized_track_key(path.name), path)
                from library_metadata import read_tags
                tags = read_tags(path)
                if tags.get("title") and tags.get("artist"):
                    key = normalized_track_key(f"{tags['artist']} {tags['title']}")
                    index.setdefault(key, path)
        return index

    def find_existing(
        self,
        directory: Path,
        track: Track,
        index: Optional[Dict[str, Path]] = None,
    ) -> Optional[Path]:
        if track.title == "YouTube item":
            return None
        desired = normalized_track_key(
            f"{track.artist} {track.title}" if track.artist else track.title
        )
        lookup = index if index is not None else self.audio_index(directory)
        candidate = lookup.get(desired)
        if candidate and track.duration_ms:
            from library_metadata import read_tags
            duration = read_tags(candidate).get("duration_ms", 0)
            if duration and abs(duration - track.duration_ms) > 5000:
                return None
        return candidate

    def resolve_media(self, entry_id: str) -> Path:
        for entry in self.entries():
            if entry.get("id") == entry_id:
                path = Path(str(entry["path"])).resolve()
                if path.is_file() and path.suffix.casefold() in AUDIO_EXTENSIONS:
                    return path
                raise InputError("That audio file is no longer available.")
        raise InputError("That history item was not found.")

    def mp3_tags(self, entry_id: str, updates: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
        """Read or edit embedded ID3, preserving unrelated frames and artwork."""
        path = self.resolve_media(entry_id)
        if path.suffix.lower() != ".mp3":
            raise InputError("ID3 editing is available for MP3 files.")
        try:
            from mutagen.id3 import ID3, ID3NoHeaderError, Frames, COMM
        except ImportError as error:
            raise InputError("Tag editing needs mutagen. Restart the app to install dependencies.") from error
        fields = {"title": "TIT2", "artist": "TPE1", "album": "TALB", "genre": "TCON",
                  "bpm": "TBPM", "key": "TKEY", "year": "TDRC", "grouping": "TIT1", "comment": "COMM"}
        with self._lock:
            try:
                try:
                    tags = ID3(path)
                except ID3NoHeaderError:
                    tags = ID3()
                if updates is not None:
                    values = {name: str(updates[name]).strip() for name in fields if name in updates}
                    bpm = values.get("bpm", "")
                    if bpm and (not re.fullmatch(r"\d+(?:\.\d+)?", bpm) or not 0 < float(bpm) <= 999):
                        raise InputError("BPM must be a number between 0 and 999.")
                    if values.get("key"):
                        key = rekordbox_key(values["key"])
                        if not key:
                            raise InputError("Use a musical key such as Am or a Camelot key such as 8A.")
                        values["key"] = key
                    before = {name: str(tags.get(frame, "")) for name, frame in fields.items()}
                    before["comment"] = str(next(iter(tags.getall("COMM")), ""))
                    changed_fields = [name for name in values if values[name] != before[name]]
                    for name, value in values.items():
                        frame = fields[name]
                        tags.delall(frame)
                        if value:
                            tags.add(COMM(encoding=1, lang="eng", desc="", text=[value]) if frame == "COMM"
                                     else Frames[frame](encoding=1, text=[value]))
                    tags.save(path, v2_version=3)
                    entries = self._read_unlocked()
                    for entry in entries:
                        if entry.get("id") == entry_id:
                            for name in ("title", "artist"):
                                if name in values:
                                    entry[name] = values[name]
                            entry["label"] = " - ".join(filter(None, (entry.get("artist"), entry.get("title")))) or path.stem
                            from library_metadata import cache_tags, read_tags
                            cache_tags(entry, read_tags(path), "manual", changed_fields)
                    self._write_unlocked(entries)
                result = {name: str(tags.get(frame, "")) for name, frame in fields.items()}
                result["comment"] = str(next(iter(tags.getall("COMM")), ""))
                result["camelot"] = camelot_from_key(result["key"])
                return result
            except (OSError, ValueError) as error:
                raise InputError(str(error)) from error

    def export_playlist(self, entry_id: str, name: str = "") -> Dict[str, str]:
        entries = self.entries()
        selected = next((item for item in entries if item["id"] == entry_id), None)
        if selected is None:
            raise InputError("That history item was not found.")
        paths = [Path(item["path"]) for item in reversed(entries)
                 if item.get("playlist_id") == selected.get("playlist_id") and item["available"]]
        if not paths:
            raise InputError("No files are available for this playlist.")
        path = DownloadManager(self)._write_m3u8(paths[0].parent, name or "DJ Playlist", paths)
        return {"rekordbox": str(path), "serato": str(path.with_suffix(".m3u"))}

    def _read_unlocked(self) -> List[Dict[str, Any]]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, list) else []
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return []

    def _write_unlocked(self, entries: List[Dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)


class DownloadManager:
    """Runs yt-dlp jobs in background threads and exposes safe status snapshots."""

    catalog_match = staticmethod(beatport_catalog_match)

    def __init__(self, history: Optional[LibraryHistory] = None) -> None:
        self._jobs: Dict[str, Dict[str, Any]] = {}
        self._controls: Dict[str, Dict[str, threading.Event]] = {}
        self._lock = threading.Lock()
        self.history = history or LibraryHistory()

    def create(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        source = str(payload.get("source", "")).lower()
        if source not in SUPPORTED_SOURCES:
            raise InputError("Choose YouTube, Spotify, Beatport, Bandcamp, Shazam, Search, or a text list.")
        audio_format = str(payload.get("audio_format", "mp3")).lower()
        if audio_format not in SUPPORTED_AUDIO_FORMATS:
            raise InputError("Choose MP3, M4A, FLAC, WAV, or Opus.")
        if not payload.get("rights_confirmed"):
            raise InputError("Confirm that you have the rights or permission to download these tracks.")

        output_value = str(payload.get("output_dir", "")).strip()
        if not output_value:
            raise InputError("Choose a music folder first.")
        output_directory = Path(output_value).expanduser()
        inbox_directory(output_directory, payload)
        if bool(payload.get("single_folder")):
            playlist_folder = str(payload.get("playlist_folder") or "").strip()
            if playlist_folder:
                inbox_directory(output_directory, {"inbox_folder": playlist_folder})
        job_id = str(uuid.uuid4())
        job = {
            "id": job_id,
            "source": source,
            "state": "preparing",
            "message": "Preparing your download…",
            "current": "",
            "total": 0,
            "completed": 0,
            "failed": 0,
            "existing": 0,
            "output_dir": str(output_directory),
            "audio_format": audio_format,
            "log": [],
            "items": [],
            "playlist_path": "",
            "needs_browser_cookies": False,
        }
        with self._lock:
            self._jobs[job_id] = job
            self._controls[job_id] = {
                "pause": threading.Event(),
                "stop": threading.Event(),
            }
        thread = threading.Thread(
            target=self._run,
            args=(job_id, payload, output_directory),
            name=f"music-download-{job_id[:8]}",
            daemon=True,
        )
        thread.start()
        return self.snapshot(job_id)

    def preview(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Resolve editable metadata and compare it to the destination library."""
        tracks = self._tracks_for_payload(payload, allow_prepared=False)
        output_value = str(payload.get("output_dir", "")).strip()
        output_directory = Path(output_value).expanduser() if output_value else None
        library_index = (
            self.history.audio_index(output_directory) if output_directory else {}
        )
        return {
            "source": str(payload.get("source", "")).lower(),
            "source_url": str(payload.get("url", "")).strip(),
            "total": len(tracks),
            "tracks": [
                _preview_track_payload(
                    track,
                    existing=bool(
                        output_directory
                        and self.history.find_existing(
                            output_directory, track, library_index
                        )
                    ),
                )
                for track in tracks
            ],
        }

    def search(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Return YouTube hits for a typed artist/title query so the user can pick one."""
        artist = str(payload.get("artist", "")).strip()
        title = str(payload.get("title", "")).strip()
        query = f"{artist} - {title}" if artist and title else (artist or title)
        browser = self._youtube_cookie_browser(payload)
        return {"query": query, "results": search_youtube(query, browser)}

    def snapshot(self, job_id: str) -> Dict[str, Any]:
        with self._lock:
            if job_id not in self._jobs:
                raise InputError("That download session no longer exists.")
            return dict(
                self._jobs[job_id],
                log=list(self._jobs[job_id]["log"]),
                items=[dict(item) for item in self._jobs[job_id]["items"]],
            )

    def pause(self, job_id: str) -> Dict[str, Any]:
        """Hold the job after the current file check; remaining tracks wait until resume."""
        job = self.snapshot(job_id)
        if job["state"] not in ACTIVE_JOB_STATES:
            raise InputError("That download has already finished.")
        if self._is_stopped(job_id):
            raise InputError("That download is already stopping.")
        with self._lock:
            self._controls[job_id]["pause"].set()
            self._jobs[job_id].update(
                state="paused",
                message="Download paused. Resume to continue, or stop to cancel the rest.",
            )
        self._log(job_id, "Paused")
        return self.snapshot(job_id)

    def resume(self, job_id: str) -> Dict[str, Any]:
        job = self.snapshot(job_id)
        if job["state"] != "paused":
            raise InputError("That download is not paused.")
        if self._is_stopped(job_id):
            raise InputError("That download is already stopping.")
        with self._lock:
            self._controls[job_id]["pause"].clear()
            completed = self._jobs[job_id]["completed"]
            existing = self._jobs[job_id]["existing"]
            failed = self._jobs[job_id]["failed"]
            total = self._jobs[job_id]["total"]
            remaining = max(0, total - completed - existing - failed)
            self._jobs[job_id].update(
                state="downloading",
                message=(
                    f"Downloading {remaining} remaining track{'s' if remaining != 1 else ''}…"
                    if total
                    else "Downloading…"
                ),
            )
        self._log(job_id, "Resumed")
        return self.snapshot(job_id)

    def stop(self, job_id: str) -> Dict[str, Any]:
        """Cancel remaining tracks. Files already saved are kept."""
        job = self.snapshot(job_id)
        if job["state"] not in ACTIVE_JOB_STATES:
            raise InputError("That download has already finished.")
        with self._lock:
            self._controls[job_id]["stop"].set()
            self._controls[job_id]["pause"].clear()
            self._jobs[job_id].update(message="Stopping…")
        self._log(job_id, "Stop requested")
        return self.snapshot(job_id)

    def _is_stopped(self, job_id: str) -> bool:
        with self._lock:
            control = self._controls.get(job_id)
            return bool(control and control["stop"].is_set())

    def _is_paused(self, job_id: str) -> bool:
        with self._lock:
            control = self._controls.get(job_id)
            return bool(control and control["pause"].is_set())

    def _checkpoint(self, job_id: str, *, abort_current: bool = False) -> None:
        if self._is_stopped(job_id):
            raise DownloadStopped()
        if self._is_paused(job_id):
            if abort_current:
                raise DownloadPaused()
            while self._is_paused(job_id) and not self._is_stopped(job_id):
                time.sleep(0.05)
            if self._is_stopped(job_id):
                raise DownloadStopped()

    def _update(self, job_id: str, **changes: Any) -> None:
        with self._lock:
            self._jobs[job_id].update(changes)

    def _log(self, job_id: str, message: str) -> None:
        with self._lock:
            log = self._jobs[job_id]["log"]
            log.append(message)
            del log[:-80]

    def _run(self, job_id: str, payload: Dict[str, Any], output_directory: Path) -> None:
        try:
            library_root = output_directory
            single_folder = bool(payload.get("single_folder"))
            playlist_folder = str(payload.get("playlist_folder") or "").strip()
            download_root = inbox_directory(
                library_root,
                {"inbox_folder": playlist_folder} if single_folder and playlist_folder else payload,
            )
            started_at = datetime.now()
            use_year_folders = bool(payload.get("year_folders")) and not single_folder
            use_year_month = (
                bool(payload.get("year_month_folders"))
                and not use_year_folders
                and not single_folder
            )
            if use_year_folders:
                default_directory = year_save_directory(library_root, started_at)
            else:
                default_directory = year_month_save_directory(download_root, use_year_month, started_at)
            work_payload = dict(payload)
            history_playlist_id = str(work_payload.get("playlist_id") or "").strip() or job_id
            tracks = self._tracks_for_payload(work_payload)
            self._checkpoint(job_id)
            self._update(
                job_id,
                state="paused" if self._is_paused(job_id) else "downloading",
                total=len(tracks),
                output_dir=str(default_directory),
                message=f"Downloading {len(tracks)} track{'s' if len(tracks) != 1 else ''}…",
            )
            if use_year_folders:
                self._log(
                    job_id,
                    "Saving in year folders inside the music library from the release date, or this year if unknown",
                )
            elif use_year_month:
                self._log(
                    job_id,
                    "Saving in year/month folders from the provider date, or today if unknown",
                )
            elif single_folder:
                self._log(job_id, "Saving all tracks in a single folder")
            self._log(job_id, f"Saving to {default_directory}")
            saved_paths: List[Path] = []
            stem_paths: List[Path] = []
            stopped_early = False
            library_index = self.history.audio_index(library_root)
            for index, track in enumerate(tracks, start=1):
                try:
                    self._checkpoint(job_id)
                except DownloadStopped:
                    stopped_early = True
                    remaining = len(tracks) - index + 1
                    self._log(job_id, f"Stopped with {remaining} track{'s' if remaining != 1 else ''} remaining")
                    break
                track = self._enrich_track(job_id, track)
                stamp = crate_datetime(track, started_at)
                track_payload = dict(work_payload)
                if use_year_folders:
                    year, year_known = track_release_year(track, started_at)
                    save_directory = year_save_directory(library_root, datetime(year, 1, 1))
                    track_payload["crate"] = f"{year:04d}"
                    save_directory.mkdir(parents=True, exist_ok=True)
                    if not year_known:
                        self._log(job_id, f"Release year unknown for {track.label}; using {year}")
                    elif save_directory != default_directory:
                        self._log(job_id, f"Release year {year}: {save_directory}")
                elif use_year_month:
                    save_directory = year_month_save_directory(download_root, True, stamp)
                    track_payload["crate"] = f"{stamp:%Y-%m}"
                    save_directory.mkdir(parents=True, exist_ok=True)
                    if save_directory != default_directory:
                        self._log(job_id, f"Provider date {stamp:%Y-%m}: {save_directory}")
                else:
                    save_directory = year_month_save_directory(download_root, False, stamp)
                    save_directory.mkdir(parents=True, exist_ok=True)
                self._update(job_id, current=track.label, message=f"Downloading {index} of {len(tracks)}")
                self._log(job_id, f"[{index}/{len(tracks)}] {track.label}")
                existing_path = self.history.find_existing(library_root, track, library_index)
                if existing_path:
                    history_entry = self.history.record(
                        existing_path,
                        track,
                        "existing",
                        existing_path.suffix.lstrip("."),
                        history_playlist_id,
                        str(work_payload.get("url", "")),
                    )
                    with self._lock:
                        self._jobs[job_id]["existing"] += 1
                        self._jobs[job_id]["items"].append({
                            "label": track.label,
                            "status": "existing",
                            "media_id": history_entry["id"],
                            "path": str(existing_path),
                            "released_at": track.released_at,
                        })
                    saved_paths.append(existing_path)
                    from library_metadata import refresh_entry
                    refresh_entry(self.history, history_entry["id"])
                    # Existing audio and manual tags are left untouched during duplicate checks.
                    self._log(job_id, f"Already in library: {existing_path.name}")
                    continue
                try:
                    saved_path = self._download_until_saved(job_id, track, save_directory, track_payload)
                    library_index.setdefault(normalized_track_key(saved_path.name), saved_path)
                    history_entry = self.history.record(
                        saved_path,
                        track,
                        str(work_payload.get("source")),
                        str(work_payload.get("audio_format", "mp3")),
                        history_playlist_id,
                        str(work_payload.get("url", "")),
                    )
                    with self._lock:
                        self._jobs[job_id]["completed"] += 1
                        self._jobs[job_id]["items"].append({
                            "label": track.label,
                            "status": "downloaded",
                            "media_id": history_entry["id"],
                            "path": str(saved_path),
                            "released_at": track.released_at,
                        })
                    saved_paths.append(saved_path)
                    stem_paths.extend(self._write_dj_assets(job_id, saved_path, track, track_payload))
                    from library_metadata import refresh_entry
                    refresh_entry(self.history, history_entry["id"],
                                  "catalog:" + track.analysis_source if track.analysis_source else "file",
                                  ["genre", "bpm", "key"])
                    self._log(job_id, f"Saved: {saved_path.name}")
                except DownloadStopped:
                    stopped_early = True
                    remaining = len(tracks) - index + 1
                    self._log(job_id, f"Stopped with {remaining} track{'s' if remaining != 1 else ''} remaining")
                    break
                except Exception as error:  # Keep processing a list after a failed match.
                    if self._is_control_error(error, DownloadStopped):
                        stopped_early = True
                        remaining = len(tracks) - index + 1
                        self._log(job_id, f"Stopped with {remaining} track{'s' if remaining != 1 else ''} remaining")
                        break
                    with self._lock:
                        self._jobs[job_id]["failed"] += 1
                        self._jobs[job_id]["items"].append({
                            "label": track.label,
                            "status": "failed",
                            "media_id": "",
                        })
                        if "sign in to confirm you're not a bot" in str(error).lower():
                            self._jobs[job_id]["needs_browser_cookies"] = True
                    self._log(job_id, f"Could not download {track.label}: {error}")
            if use_year_folders:
                playlist_directory = library_root / "_playlists"
            else:
                playlist_directory = playlist_crate_directory(
                    download_root, use_year_month, saved_paths, started_at
                )
            if (use_year_folders or use_year_month) and saved_paths:
                playlist_directory.mkdir(parents=True, exist_ok=True)
                self._update(job_id, output_dir=str(playlist_directory))
            if work_payload.get("rekordbox_playlist") and saved_paths:
                playlist_path = self._write_m3u8(
                    playlist_directory,
                    str(work_payload.get("playlist_name", "")).strip(),
                    saved_paths,
                )
                self._update(job_id, playlist_path=str(playlist_path), output_dir=str(playlist_directory))
                self._log(job_id, f"Rekordbox playlist: {playlist_path.name}")
            if work_payload.get("rekordbox_playlist") and stem_paths:
                stem_playlist = self._write_m3u8(
                    playlist_directory,
                    f"{str(work_payload.get('playlist_name', '')).strip() or 'Rekordbox'} Stems",
                    stem_paths,
                )
                self._log(job_id, f"Rekordbox stem playlist: {stem_playlist.name}")
            result = self.snapshot(job_id)
            remaining = max(
                0,
                result["total"] - result["completed"] - result["existing"] - result["failed"],
            )
            if stopped_early:
                self._update(
                    job_id,
                    state="stopped",
                    current="",
                    message=(
                        f"Stopped: {result['completed']} saved"
                        + (f", {result['existing']} already in library" if result["existing"] else "")
                        + (f", {remaining} cancelled." if remaining else ".")
                    ),
                )
            elif result["completed"] or result["existing"]:
                self._update(
                    job_id,
                    state="complete",
                    current="",
                    message=(
                        f"Finished: {result['completed']} saved"
                        + (f", {result['existing']} already in library" if result["existing"] else "")
                        + (f", {result['failed']} skipped." if result["failed"] else ".")
                    ),
                )
            else:
                if result["needs_browser_cookies"]:
                    message = (
                        "YouTube asked you to sign in. Under the YouTube link, choose the "
                        "browser where you are signed in, then try again."
                    )
                else:
                    message = "No tracks were downloaded. See details below."
                self._update(
                    job_id,
                    state="failed",
                    current="",
                    message=message,
                )
        except DownloadStopped:
            result = self.snapshot(job_id)
            remaining = max(
                0,
                result["total"] - result["completed"] - result["existing"] - result["failed"],
            )
            self._update(
                job_id,
                state="stopped",
                current="",
                message=(
                    "Stopped before any tracks were saved."
                    if not result["completed"] and not result["existing"]
                    else f"Stopped: {result['completed']} saved"
                    + (f", {result['existing']} already in library" if result["existing"] else "")
                    + (f", {remaining} cancelled." if remaining else ".")
                ),
            )
            self._log(job_id, "Stopped")
        except InputError as error:
            self._update(job_id, state="failed", message=str(error), current="")
            self._log(job_id, str(error))
        except Exception as error:
            self._update(job_id, state="failed", message="The download stopped unexpectedly.", current="")
            self._log(job_id, f"Unexpected error: {error}")

    def _download_until_saved(
        self,
        job_id: str,
        track: Track,
        output_directory: Path,
        payload: Dict[str, Any],
    ) -> Path:
        while True:
            self._checkpoint(job_id)
            try:
                return self._download_track(job_id, track, output_directory, payload)
            except DownloadPaused:
                self._log(job_id, f"Paused during {track.label}; will retry this track after resume")
                continue
            except Exception as error:
                if self._is_control_error(error, DownloadPaused):
                    self._log(job_id, f"Paused during {track.label}; will retry this track after resume")
                    continue
                if self._is_control_error(error, DownloadStopped):
                    raise DownloadStopped() from error
                raise

    def _is_control_error(self, error: BaseException, control_type: type) -> bool:
        current: Optional[BaseException] = error
        seen: set = set()
        while current is not None and id(current) not in seen:
            if isinstance(current, control_type):
                return True
            seen.add(id(current))
            current = current.__cause__ or current.__context__
        return False

    def _tracks_for_payload(
        self, payload: Dict[str, Any], allow_prepared: bool = True
    ) -> List[Track]:
        if allow_prepared and isinstance(payload.get("prepared_tracks"), list):
            tracks = []
            for item in payload["prepared_tracks"][:5000]:
                if not isinstance(item, dict) or item.get("included") is False:
                    continue
                track = _track_from_prepared_item(item)
                if track is not None:
                    tracks.append(track)
            if not tracks:
                raise InputError("Select at least one track from the preview.")
            return _unique_tracks(tracks)
        source = str(payload.get("source", "")).lower()
        if source == "text":
            return parse_import_tracks(
                str(payload.get("tracks", "")),
                str(payload.get("filename", "")),
            )
        if source == "search":
            raise InputError("Search YouTube and choose a result first.")
        url = str(payload.get("url", ""))
        if source == "youtube":
            validate_source_url("youtube", url)
            browser = self._youtube_cookie_browser(payload)
            if str(payload.get("download_type", "single")) == "playlist":
                return self._youtube_playlist_tracks(url, browser)
            return [self._youtube_single_track(url, browser)]
        if source == "spotify":
            return spotify_tracks(url)
        if source == "bandcamp":
            return bandcamp_tracks(url)
        if source == "shazam":
            return shazam_tracks(url)
        return beatport_tracks(url)

    def _youtube_cookie_browser(self, payload: Dict[str, Any]) -> str:
        browser = str(payload.get("youtube_browser", "")).strip().lower()
        if browser not in SUPPORTED_COOKIE_BROWSERS:
            raise InputError("Choose a supported browser for YouTube sign-in, or leave it set to none.")
        return browser

    def _youtube_playlist_tracks(self, url: str, browser: str) -> List[Track]:
        """Expand a playlist once so the UI can report useful item progress."""
        try:
            import yt_dlp
        except ImportError as error:
            raise InputError("Download support is still installing. Restart the app and try again.") from error

        options = {"extract_flat": "in_playlist", "quiet": True, "no_warnings": True}
        if browser:
            options["cookiesfrombrowser"] = (browser,)
        try:
            with yt_dlp.YoutubeDL(options) as downloader:
                playlist = downloader.extract_info(url, download=False)
        except Exception as error:
            raise InputError("YouTube could not read this playlist. Check the link and try again.") from error

        tracks = []
        for entry in playlist.get("entries") or []:
            if not entry:
                continue
            title = str(entry.get("title") or "YouTube item")
            if is_official_video_title(title):
                continue
            entry_url = entry.get("webpage_url") or entry.get("url")
            if entry.get("ie_key") == "Youtube" and entry_url and not str(entry_url).startswith("http"):
                entry_url = f"https://www.youtube.com/watch?v={entry_url}"
            if entry_url:
                tracks.append(Track(
                    title=title,
                    direct_url=str(entry_url),
                    released_at=release_date_text(entry),
                ))
        if not tracks:
            raise InputError("YouTube did not return any playable items from this playlist.")
        return tracks

    def _youtube_single_track(self, url: str, browser: str) -> Track:
        try:
            import yt_dlp
        except ImportError as error:
            raise InputError("Download support is still installing. Restart the app and try again.") from error
        options: Dict[str, Any] = {"quiet": True, "no_warnings": True, "noplaylist": True}
        if browser:
            options["cookiesfrombrowser"] = (browser,)
        try:
            with yt_dlp.YoutubeDL(options) as downloader:
                info = downloader.extract_info(url, download=False)
        except Exception as error:
            raise InputError("YouTube could not read this item. Check the link or sign-in option.") from error
        return Track(
            title=str(info.get("track") or info.get("title") or "YouTube item"),
            artist=str(info.get("artist") or info.get("uploader") or ""),
            direct_url=url,
            released_at=release_date_text(info),
        )

    def _download_track(
        self,
        job_id: str,
        track: Track,
        output_directory: Path,
        payload: Dict[str, Any],
    ) -> Path:
        try:
            import yt_dlp
        except ImportError as error:
            raise InputError("Download support is still installing. Restart the app and try again.") from error

        filename = output_filename_stem(track, payload)
        is_youtube_playlist = (
            bool(track.direct_url)
            and str(payload.get("download_type", "single")) == "playlist"
            and track.title == "YouTube item"
        )
        audio_format = str(payload.get("audio_format", "mp3")).lower()
        postprocessor: Dict[str, Any] = {
            "key": "FFmpegExtractAudio",
            "preferredcodec": audio_format,
        }
        if audio_format == "mp3":
            postprocessor["preferredquality"] = "320"
        options = {
            "format": "bestaudio/best",
            "outtmpl": str(output_directory / f"{filename}.%(ext)s"),
            "ffmpeg_location": ffmpeg_path(),
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "windowsfilenames": True,
            "overwrites": False,
            "noplaylist": not is_youtube_playlist,
            "postprocessors": [
                postprocessor,
                {"key": "FFmpegMetadata", "add_metadata": True},
            ],
            "progress_hooks": [self._progress_hook(job_id, track.label)],
        }
        browser = self._youtube_cookie_browser(payload)
        if browser:
            options["cookiesfrombrowser"] = (browser,)
        metadata_args = ffmpeg_metadata_args(rekordbox_file_tags(track, payload))
        if metadata_args:
            options["postprocessor_args"] = {"FFmpegMetadata": metadata_args}
        with yt_dlp.YoutubeDL(options) as downloader:
            downloader.download([self._youtube_source_for_track(track, options)])
        expected_path = output_directory / f"{filename}.{audio_format}"
        if expected_path.is_file():
            return expected_path
        candidates = sorted(
            (
                path for path in output_directory.iterdir()
                if path.is_file() and path.suffix.casefold() == f".{audio_format}"
            ),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            raise InputError("The converter finished but the output file could not be found.")
        return candidates[0]

    def _youtube_source_for_track(self, track: Track, options: Dict[str, Any]) -> str:
        if track.direct_url:
            return track.direct_url
        try:
            import yt_dlp
        except ImportError as error:
            raise InputError("Download support is still installing. Restart the app and try again.") from error
        search_options = dict(options)
        search_options.pop("postprocessors", None)
        search_options.pop("progress_hooks", None)
        search_options["extract_flat"] = "in_playlist"
        try:
            with yt_dlp.YoutubeDL(search_options) as searcher:
                info = searcher.extract_info(
                    f"ytsearch{YOUTUBE_SEARCH_RESULTS}:{track.search_query}",
                    download=False,
                )
        except Exception as error:
            raise InputError("YouTube could not find a matching video for this track.") from error
        entries = [
            entry for entry in (info.get("entries") or [] if isinstance(info, dict) else [])
            if isinstance(entry, dict)
        ]
        chosen = choose_youtube_result(track, entries)
        url = _youtube_result_url(chosen) if chosen else ""
        if not url:
            raise InputError("YouTube could not find a matching video for this track.")
        return url

    def _enrich_track(self, job_id: str, track: Track) -> Track:
        """Fill missing genre, BPM, and key from Beatport before the file is saved."""
        from genre_sources import useful_genre
        if track.bpm and useful_genre(track.genre) and (track.musical_key or track.camelot):
            return track
        try:
            match = self.catalog_match(track)
        except Exception as error:
            self._log(job_id, f"Beatport catalog lookup failed for {track.label}: {error}")
            return track
        if not match:
            return track
        enriched = merge_catalog_track(track, match)
        bits = [part for part in (enriched.genre, f"{enriched.bpm} BPM" if enriched.bpm else "", enriched.camelot or rekordbox_key(enriched.musical_key, enriched.camelot)) if part]
        if bits:
            self._log(job_id, f"Beatport catalog: {' · '.join(bits)}")
        return enriched

    def _write_dj_assets(
        self,
        job_id: str,
        audio_path: Path,
        track: Track,
        payload: Dict[str, Any],
    ) -> List[Path]:
        """Write a DJ sidecar and optionally extract Rekordbox-importable stem WAVs."""
        try:
            card = prepare_dj_assets(
                audio_path,
                artist=track.artist,
                title=track.title,
                bpm=track.bpm,
                musical_key=track.musical_key,
                camelot=track.camelot,
                genre=track.genre,
                mix_name=track.mix_name,
                duration_ms=track.duration_ms,
                analysis_source=track.analysis_source,
                extract_stems=bool(payload.get("extract_suggested_stems")),
            )
        except Exception as error:
            self._log(job_id, f"Could not write DJ sidecar for {track.label}: {error}")
            return []
        tagged = replace(
            track,
            bpm=int(card.get("bpm") or 0) or track.bpm,
            musical_key=str(card.get("key") or "") or track.musical_key,
            camelot=str(card.get("camelot") or "") or track.camelot,
            genre=str(card.get("genre") or "") or track.genre,
        )
        try:
            write_rekordbox_tags(audio_path, rekordbox_file_tags(tagged, payload))
        except Exception as error:
            self._log(job_id, f"Could not write Rekordbox tags for {track.label}: {error}")
        sidecar = Path(str(card.get("sidecar_path") or ""))
        if sidecar.is_file():
            self._log(job_id, f"DJ sidecar: {sidecar.name}")
        skipped = (card.get("stems") or {}).get("skipped_reason")
        if skipped:
            self._log(job_id, skipped)
        extracted = (card.get("stems") or {}).get("extracted") or {}
        paths: List[Path] = []
        for stem, path_value in extracted.items():
            path = Path(str(path_value))
            if path.is_file():
                paths.append(path)
                self._log(job_id, f"Rekordbox stem WAV ({stem}): {path.name}")
        return paths

    def _write_m3u8(self, directory: Path, name: str, paths: List[Path]) -> Path:
        playlist_name = safe_filename(name or f"Rekordbox {datetime.now():%Y-%m-%d %H%M}")
        playlist_path = directory / f"{playlist_name}.m3u8"
        lines = ["#EXTM3U"]
        for path in paths:
            try:
                lines.append(path.resolve().relative_to(directory.resolve()).as_posix())
            except ValueError:
                lines.append(str(path.resolve()))
        playlist_path.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")
        playlist_path.with_suffix(".m3u").write_text("\n".join(lines) + "\n", encoding="utf-8")
        return playlist_path

    def _progress_hook(self, job_id: str, label: str) -> Callable[[Dict[str, Any]], None]:
        def update_progress(status: Dict[str, Any]) -> None:
            if status.get("status") != "downloading":
                return
            self._checkpoint(job_id, abort_current=True)
            downloaded = status.get("downloaded_bytes") or 0
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            if total:
                percentage = min(99, int((downloaded / total) * 100))
                self._update(job_id, current=f"{label} · {percentage}%")

        return update_progress


# ---------------------------------------------------------------------------
# Watched playlists
# ---------------------------------------------------------------------------

def detect_playlist_source(url: str) -> str:
    """Return the provider name for a public playlist link, or an empty string."""
    value = str(url or "").strip()
    if not value:
        return ""
    if value.casefold().startswith("spotify:"):
        return "spotify"
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"}:
        return ""
    host = parsed.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if host == "open.spotify.com":
        return "spotify"
    if host in {"youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}:
        return "youtube"
    if host == "beatport.com":
        return "beatport"
    if host == "bandcamp.com" or host.endswith(".bandcamp.com"):
        return "bandcamp"
    return ""


def youtube_playlist_id(url: str) -> str:
    """Return the list ID from a YouTube playlist link, or an empty string."""
    parsed = urlparse(str(url or "").strip())
    host = parsed.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    if parsed.scheme not in {"http", "https"} or host not in {
        "youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"
    }:
        return ""
    values = parse_qs(parsed.query).get("list", [])
    return values[0].strip() if values else ""


def validate_watchlist_url(url: str) -> Tuple[str, str]:
    """Validate that a watched link is a playlist/album and return its source."""
    value = str(url or "").strip()
    if not value:
        raise InputError("Paste a playlist link first.")
    source = detect_playlist_source(value)
    if not source:
        raise InputError("Paste a public YouTube, Spotify, Beatport, or Bandcamp playlist link.")
    if source == "spotify":
        item_type, _item_id = parse_spotify_url(value)
        if item_type != "playlist":
            raise InputError("Use a Spotify playlist link, not a single track.")
    elif source == "youtube":
        validate_source_url("youtube", value)
        if not youtube_playlist_id(value):
            raise InputError("Use a YouTube playlist link that contains a playlist ID.")
    elif source == "beatport":
        validate_source_url("beatport", value)
        if "/playlist" not in urlparse(value).path.casefold():
            raise InputError("Use a Beatport playlist link, not a single track.")
    elif source == "bandcamp":
        item_type, _slug = parse_bandcamp_url(value)
        if item_type != "album":
            raise InputError("Use a Bandcamp album link as the playlist.")
    return source, value


def _watchlist_folder_fallback(source: str, url: str) -> str:
    token = ""
    try:
        if source == "spotify":
            _item_type, token = parse_spotify_url(url)
        elif source == "youtube":
            token = youtube_playlist_id(url)
        elif source == "beatport":
            token = Path(urlparse(url).path).name
        elif source == "bandcamp":
            _item_type, token = parse_bandcamp_url(url)
    except InputError:
        token = ""
    return f"{source}-{token or uuid.uuid4().hex[:8]}"


def validate_watchlist_folder(value: Any) -> str:
    """Validate the relative subfolder used for a watched playlist."""
    try:
        return validate_inbox_folder(value)
    except InputError as error:
        raise InputError(
            "Choose a playlist subfolder inside your music library, for example Chill Mix."
        ) from error


def _watchlist_enabled(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in {"false", "0", "no", "off"}


def normalize_watched_playlist(
    item: Dict[str, Any],
    used_ids: Optional[set] = None,
) -> Dict[str, Any]:
    """Validate and normalize one watched playlist configuration."""
    if not isinstance(item, dict):
        raise InputError("Each watched playlist must be a list entry.")
    source, url = validate_watchlist_url(str(item.get("url") or ""))
    name = str(item.get("name") or "").strip()
    folder_value = str(item.get("folder") or "").strip()
    if not folder_value:
        fallback = name or _watchlist_folder_fallback(source, url)
        folder_value = safe_filename(fallback, "playlist")
    folder = validate_watchlist_folder(folder_value)
    playlist_id = str(item.get("id") or "").strip()
    if not playlist_id or (used_ids is not None and playlist_id in used_ids):
        playlist_id = uuid.uuid5(uuid.NAMESPACE_URL, url).hex[:12]
    return {
        "id": playlist_id,
        "name": name or folder,
        "url": url,
        "source": source,
        "folder": folder,
        "enabled": _watchlist_enabled(item.get("enabled"), True),
        "year_folders": _watchlist_enabled(item.get("year_folders"), False),
    }


def _parse_watched_playlist_entries(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    text = str(value or "[]").strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError) as error:
        raise InputError("The watched playlists configuration is not valid.") from error
    if not isinstance(parsed, list):
        raise InputError("The watched playlists configuration must be a list.")
    return parsed


def normalize_watched_playlists(entries: Any) -> List[Dict[str, Any]]:
    """Validate a watched playlist list, including unique IDs, URLs, and folders."""
    if not isinstance(entries, list):
        raise InputError("Watched playlists must be a list.")
    normalized: List[Dict[str, Any]] = []
    used_ids: set = set()
    used_urls: set = set()
    used_folders: set = set()
    for item in entries:
        playlist = normalize_watched_playlist(item, used_ids)
        url_key = playlist["url"].casefold()
        if url_key in used_urls:
            raise InputError(f"This playlist is already in the watched list: {playlist['url']}")
        folder_key = playlist["folder"].strip("/").casefold()
        if folder_key in used_folders:
            raise InputError(
                f"Each watched playlist needs a different subfolder; '{playlist['folder']}' is already used."
            )
        used_ids.add(playlist["id"])
        used_urls.add(url_key)
        used_folders.add(folder_key)
        normalized.append(playlist)
    return normalized


def load_watched_playlists(settings: Dict[str, str]) -> List[Dict[str, Any]]:
    """Read the validated watched playlist list from loaded settings."""
    try:
        raw = json.loads(settings.get("watched_playlists") or "[]")
    except (TypeError, ValueError):
        return []
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict) and item.get("id") and item.get("url")]


def watchlist_track_key(track: Track) -> str:
    """Stable identity for a track inside a watched playlist snapshot."""
    if track.direct_url:
        return "url:" + track.direct_url.strip().casefold()
    value = f"{track.artist} {track.title}"
    value = re.sub(r"[^\w]+", " ", value, flags=re.UNICODE)
    return "track:" + re.sub(r"\s+", " ", value).strip().casefold()


def watchlist_prepared_track(track: Track) -> Dict[str, Any]:
    """Serialize a Track for DownloadManager's prepared_tracks payload."""
    return {
        "title": track.title,
        "artist": track.artist,
        "direct_url": track.direct_url,
        "duration_ms": track.duration_ms,
        "bpm": track.bpm,
        "musical_key": track.musical_key,
        "camelot": track.camelot,
        "genre": track.genre,
        "mix_name": track.mix_name,
        "analysis_source": track.analysis_source,
        "released_at": track.released_at,
        "included": True,
    }


def _watchlist_interval_minutes(settings: Dict[str, str]) -> int:
    try:
        return max(0, min(10_080, int(float(str(settings.get("watchlist_interval_minutes", "0") or "0")))))
    except (TypeError, ValueError):
        return 0


def _utc_now_iso(moment: Optional[datetime] = None) -> str:
    value = moment or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse_utc_datetime(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def watchlist_download_payload(
    playlist: Dict[str, Any],
    settings: Dict[str, str],
    tracks: List[Track],
) -> Dict[str, Any]:
    """Build a DownloadManager payload that saves into the playlist's subfolder."""
    folder = str(playlist.get("folder") or "").strip()
    if not folder:
        fallback = playlist.get("name") or _watchlist_folder_fallback(
            str(playlist.get("source") or ""), str(playlist.get("url") or "")
        )
        folder = validate_watchlist_folder(safe_filename(fallback, "playlist"))
    output_dir = Path(str(settings.get("download_dir") or DEFAULT_LIBRARY_DIRECTORY)).expanduser()
    use_year_folders = (
        playlist.get("year_folders") is True
        or str(playlist.get("year_folders", "")).strip().lower() == "true"
        or str(settings.get("year_folders", "false")).lower() == "true"
    )
    return {
        "source": str(playlist.get("source") or ""),
        "url": str(playlist.get("url") or ""),
        "output_dir": str(output_dir),
        "inbox_folder": folder,
        "rights_confirmed": True,
        "audio_format": str(settings.get("audio_format") or "mp3"),
        "year_folders": use_year_folders,
        "year_month_folders": (
            False if use_year_folders
            else str(settings.get("year_month_folders", "false")).lower() == "true"
        ),
        "rekordbox_playlist": str(settings.get("rekordbox_playlist", "true")).lower() == "true",
        "extract_suggested_stems": str(settings.get("extract_suggested_stems", "false")).lower() == "true",
        "youtube_browser": str(settings.get("youtube_browser", "")),
        "download_type": "playlist" if playlist.get("source") == "youtube" else "single",
        "playlist_name": str(playlist.get("name") or folder),
        "playlist_id": str(playlist.get("id") or ""),
        "prepared_tracks": [watchlist_prepared_track(track) for track in tracks],
    }


class WatchlistState:
    """Persistent snapshot and downloaded-track keys for watched playlists."""

    def __init__(self, state_path: Optional[Path] = None) -> None:
        self.path = state_path or application_data_directory() / "watchlist_state.json"
        self._lock = threading.RLock()

    def _read_unlocked(self) -> Dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return {"playlists": {}}
        if not isinstance(raw, dict) or not isinstance(raw.get("playlists"), dict):
            return {"playlists": {}}
        return raw

    def _write_unlocked(self, data: Dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def entry(self, playlist_id: str) -> Dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._read_unlocked()["playlists"].get(playlist_id) or {})

    def entries(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._read_unlocked()["playlists"])

    def update(self, playlist_id: str, **fields: Any) -> Dict[str, Any]:
        with self._lock:
            data = self._read_unlocked()
            entry = dict(data["playlists"].get(playlist_id) or {})
            entry.update(fields)
            data["playlists"][playlist_id] = entry
            self._write_unlocked(data)
            return copy.deepcopy(entry)

    def forget(self, playlist_id: str) -> None:
        with self._lock:
            data = self._read_unlocked()
            if playlist_id in data["playlists"]:
                del data["playlists"][playlist_id]
                self._write_unlocked(data)


class WatchlistTasks:
    """Detect additions to watched playlists and download them in the background."""

    def __init__(
        self,
        config_store: ConfigStore,
        download_manager: DownloadManager,
        state: Optional[WatchlistState] = None,
        tick_seconds: float = 15.0,
        playlist_store: Optional[PlaylistStore] = None,
    ) -> None:
        self.config_store = config_store
        self.download_manager = download_manager
        self.state = state or WatchlistState()
        config_path = getattr(config_store, "path", None)
        base_directory = (
            Path(config_path).parent
            if isinstance(config_path, (str, Path))
            else application_data_directory()
        )
        self.playlist_store = playlist_store or PlaylistStore(base_directory / "playlists.json")
        self.tick_seconds = max(0.05, float(tick_seconds))
        self._lock = threading.RLock()
        self._checking = False
        self._task: Optional[Dict[str, Any]] = None
        self._current_job_id = ""
        self._current_playlist_id = ""
        self._cancel_check = threading.Event()
        self._scheduler_stop = threading.Event()
        self._scheduler_thread: Optional[threading.Thread] = None

    def playlists(self) -> List[Dict[str, Any]]:
        return load_watched_playlists(self.config_store.load())

    def save_playlists(self, entries: Any) -> List[Dict[str, Any]]:
        return self.save_configuration(entries)

    def save_configuration(
        self,
        entries: Any,
        interval_minutes: Any = None,
        rights_confirmed: Any = None,
    ) -> List[Dict[str, Any]]:
        """Persist watched playlists, interval, and rights confirmation together."""
        normalized = normalize_watched_playlists(entries)
        settings = self.config_store.load()
        settings["watched_playlists"] = json.dumps(normalized, ensure_ascii=False)
        if interval_minutes is not None:
            try:
                interval = int(float(str(interval_minutes).strip() or "0"))
            except (TypeError, ValueError) as error:
                raise InputError("Enter a check interval in whole minutes.") from error
            settings["watchlist_interval_minutes"] = str(max(0, min(10_080, interval)))
        if rights_confirmed is not None:
            settings["watchlist_rights_confirmed"] = (
                "true" if _watchlist_enabled(rights_confirmed, False) else "false"
            )
        saved = self.config_store.save(settings)
        active_ids = {item["id"] for item in load_watched_playlists(saved)}
        for playlist_id in list(self.state.entries()):
            if playlist_id not in active_ids:
                self.state.forget(playlist_id)
                self.playlist_store.forget(playlist_id)
        return load_watched_playlists(saved)

    def snapshot(self) -> Dict[str, Any]:
        settings = self.config_store.load()
        states = self.state.entries()
        history_by_path: Dict[str, Dict[str, Any]] = {}
        history = getattr(self.download_manager, "history", None)
        if history is not None:
            try:
                history_by_path = {
                    str(Path(entry["path"]).resolve()): entry
                    for entry in history.entries()
                }
            except Exception:
                history_by_path = {}
        with self._lock:
            task = copy.deepcopy(self._task)
            checking = self._checking
            current_job_id = self._current_job_id
            current_playlist_id = self._current_playlist_id
        download_job: Dict[str, Any] = {}
        if current_job_id and current_playlist_id:
            try:
                job = self.download_manager.snapshot(current_job_id)
                download_job = {
                    "playlist_id": current_playlist_id,
                    "id": current_job_id,
                    "state": job.get("state", ""),
                    "current": job.get("current", ""),
                    "total": job.get("total", 0),
                    "completed": job.get("completed", 0),
                    "existing": job.get("existing", 0),
                    "failed": job.get("failed", 0),
                    "items": job.get("items") or [],
                }
            except InputError:
                download_job = {}
        rows = []
        for playlist in load_watched_playlists(settings):
            state_entry = states.get(playlist["id"], {})
            recent_batch = str(state_entry.get("last_batch_id") or state_entry.get("last_job_id") or "")
            tracks = []
            for track in self.playlist_store.tracks(playlist["id"]):
                raw_path = str(track.get("path") or "")
                resolved = str(Path(raw_path).resolve()) if raw_path else ""
                track["is_new"] = bool(
                    recent_batch and str(track.get("batch") or "") == recent_batch
                )
                track["available"] = bool(raw_path and Path(raw_path).is_file())
                history_entry = history_by_path.get(resolved, {})
                track["media_id"] = str(history_entry.get("id") or "")
                track["tags"] = dict(history_entry.get("tags") or {})
                track["camelot"] = str(history_entry.get("camelot") or "")
                track["duration_ms"] = int(history_entry.get("duration_ms") or 0)
                tracks.append(track)
            rows.append({**playlist, "state": state_entry, "tracks": tracks})
        return {
            "playlists": rows,
            "task": task,
            "checking": checking,
            "download_job": download_job,
            "interval_minutes": _watchlist_interval_minutes(settings),
            "rights_confirmed": settings.get("watchlist_rights_confirmed") == "true",
            "rekordbox_sync_enabled": settings.get("rekordbox_sync_enabled") == "true",
            "rbsync_command": settings.get("rbsync_command", ""),
            "rbsync_allow_untested": settings.get("rbsync_allow_untested") == "true",
            "scheduler_running": bool(
                self._scheduler_thread and self._scheduler_thread.is_alive()
            ),
        }

    def _require_rights(self, settings: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        loaded = settings or self.config_store.load()
        if loaded.get("watchlist_rights_confirmed") != "true":
            raise InputError(
                "Confirm that you have the rights or permission to download tracks from watched playlists first."
            )
        return loaded

    def check_now(self, playlist_id: str = "") -> List[Dict[str, Any]]:
        """Synchronously check one playlist, or every enabled playlist."""
        settings = self._require_rights()
        playlists = load_watched_playlists(settings)
        if playlist_id:
            selected = [item for item in playlists if item["id"] == playlist_id]
            if not selected:
                raise InputError("That watched playlist was not found.")
        else:
            selected = [item for item in playlists if item.get("enabled", True)]
            if not selected:
                raise InputError("Add and enable a watched playlist first.")
        return [
            self._check_playlist(playlist, settings=settings, trigger="manual")
            for playlist in selected
        ]

    def start_check(self, playlist_id: str = "") -> Dict[str, Any]:
        """Start an asynchronous check for one playlist or all enabled ones."""
        settings = self._require_rights()
        playlists = load_watched_playlists(settings)
        if playlist_id:
            selected = [item for item in playlists if item["id"] == playlist_id]
            if not selected:
                raise InputError("That watched playlist was not found.")
        else:
            selected = [item for item in playlists if item.get("enabled", True)]
            if not selected:
                raise InputError("Add and enable a watched playlist first.")
        return self._start_async([item["id"] for item in selected], "manual")

    def stop(self) -> Dict[str, Any]:
        """Cancel the active check and stop its current download job."""
        with self._lock:
            active = self._checking
            job_id = self._current_job_id
        if not active:
            return self.snapshot()
        self._cancel_check.set()
        if job_id:
            try:
                self.download_manager.stop(job_id)
            except InputError:
                pass
        return self.snapshot()

    def start_scheduler(self) -> None:
        """Run due checks periodically while the app is open."""
        with self._lock:
            if self._scheduler_thread and self._scheduler_thread.is_alive():
                return
            self._scheduler_stop.clear()
            self._scheduler_thread = threading.Thread(
                target=self._scheduler_loop,
                name="music-watchlist-scheduler",
                daemon=True,
            )
            self._scheduler_thread.start()

    def stop_scheduler(self) -> None:
        self._scheduler_stop.set()
        thread = self._scheduler_thread
        if thread and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2)

    def due_playlists(self, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
        """Return enabled playlists whose interval has elapsed since the last check."""
        settings = self.config_store.load()
        interval = _watchlist_interval_minutes(settings)
        if interval <= 0 or settings.get("watchlist_rights_confirmed") != "true":
            return []
        moment = now or datetime.now(timezone.utc)
        states = self.state.entries()
        due: List[Dict[str, Any]] = []
        for playlist in load_watched_playlists(settings):
            if not playlist.get("enabled", True):
                continue
            last_checked = _parse_utc_datetime(
                states.get(playlist["id"], {}).get("last_checked")
            )
            if last_checked is None or (moment - last_checked).total_seconds() >= interval * 60:
                due.append(playlist)
        return due

    def run_due_checks(self, now: Optional[datetime] = None) -> List[str]:
        """Start a background check for playlists that are due, returning their IDs."""
        with self._lock:
            if self._checking:
                return []
        due = self.due_playlists(now)
        if not due:
            return []
        try:
            self._start_async([item["id"] for item in due], "schedule")
        except InputError:
            return []
        return [item["id"] for item in due]

    def _scheduler_loop(self) -> None:
        while not self._scheduler_stop.is_set():
            try:
                self.run_due_checks()
            except Exception:
                pass
            self._scheduler_stop.wait(self.tick_seconds)

    def _start_async(self, playlist_ids: List[str], trigger: str) -> Dict[str, Any]:
        with self._lock:
            if self._checking:
                raise InputError("A watched playlist check is already running.")
            self._checking = True
            self._cancel_check.clear()
            task_id = uuid.uuid4().hex
            self._task = {
                "id": task_id,
                "state": "running",
                "trigger": trigger,
                "total": len(playlist_ids),
                "completed": 0,
                "current": "",
                "results": [],
                "started_at": _utc_now_iso(),
                "finished_at": "",
                "error": "",
            }
        threading.Thread(
            target=self._run_check_ids,
            args=(list(playlist_ids), trigger),
            name=f"music-watchlist-{task_id[:8]}",
            daemon=True,
        ).start()
        return self.snapshot()

    def _update_task(self, **values: Any) -> None:
        with self._lock:
            if self._task is not None:
                self._task.update(values)

    def _run_check_ids(self, playlist_ids: List[str], trigger: str) -> None:
        try:
            settings = self._require_rights()
            for index, playlist_id in enumerate(playlist_ids):
                if self._cancel_check.is_set():
                    break
                playlist = next(
                    (
                        item for item in load_watched_playlists(settings)
                        if item["id"] == playlist_id
                    ),
                    None,
                )
                if playlist is None:
                    continue
                self._update_task(current=str(playlist.get("name") or playlist_id))
                try:
                    result = self._check_playlist(playlist, settings=settings, trigger=trigger)
                except Exception as error:
                    message = str(error)
                    self.state.update(
                        playlist_id,
                        last_status="failed",
                        last_error=message,
                        last_checked=_utc_now_iso(),
                    )
                    result = {
                        "id": playlist_id,
                        "name": str(playlist.get("name") or ""),
                        "status": "failed",
                        "error": message,
                    }
                with self._lock:
                    if self._task is not None:
                        self._task["results"].append(result)
                        self._task["completed"] = index + 1
            with self._lock:
                if self._task is not None:
                    self._task.update(
                        state="cancelled" if self._cancel_check.is_set() else "ready",
                        current="",
                        finished_at=_utc_now_iso(),
                    )
        except Exception as error:
            with self._lock:
                if self._task is not None:
                    self._task.update(
                        state="failed",
                        current="",
                        error=str(error),
                        finished_at=_utc_now_iso(),
                    )
        finally:
            with self._lock:
                self._checking = False
                self._current_job_id = ""
                self._cancel_check.clear()

    def _playlist_tracks(
        self,
        playlist: Dict[str, Any],
        settings: Dict[str, str],
    ) -> List[Track]:
        payload = {
            "source": playlist["source"],
            "url": playlist["url"],
            "download_type": "playlist" if playlist["source"] == "youtube" else "single",
            "youtube_browser": settings.get("youtube_browser", ""),
        }
        return self.download_manager._tracks_for_payload(payload)

    def _library_root(self, settings: Dict[str, str]) -> Path:
        return Path(str(settings.get("download_dir") or DEFAULT_LIBRARY_DIRECTORY)).expanduser()

    def _manifest_year(self, path_value: str, track: Track, root: Path) -> str:
        try:
            relative = Path(path_value).resolve().relative_to(root.resolve())
            if relative.parts and re.fullmatch(r"\d{4}", relative.parts[0]):
                return relative.parts[0]
        except (ValueError, OSError):
            pass
        parsed = parse_provider_datetime(track.released_at)
        return f"{parsed.year:04d}" if parsed else ""

    def _write_playlist_outputs(
        self,
        playlist: Dict[str, Any],
        settings: Dict[str, str],
        batch_paths: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        playlist_id = str(playlist.get("id") or "")
        name = str(playlist.get("name") or playlist.get("folder") or playlist_id)
        root = self._library_root(settings)
        manifest = self.playlist_store.tracks(playlist_id)
        existing_paths: List[Path] = []
        seen = set()
        for item in manifest:
            raw = str(item.get("path") or "")
            if not raw:
                continue
            path = Path(raw).expanduser()
            if not path.is_file():
                continue
            resolved = str(path.resolve())
            if resolved in seen:
                continue
            seen.add(resolved)
            existing_paths.append(path.resolve())
        if not existing_paths:
            return {"playlist_path": "", "new_playlist_path": "", "playlist_tracks": 0}
        directory = root / "_playlists"
        cumulative = write_playlist_file(directory, name, existing_paths)
        batch_file = ""
        if batch_paths:
            batch_valid = []
            for raw in batch_paths:
                path = Path(raw).expanduser()
                if path.is_file():
                    batch_valid.append(path.resolve())
            if batch_valid:
                batch_file = str(write_playlist_file(directory, f"{name} - new", batch_valid))
        state_fields: Dict[str, Any] = {"playlist_path": str(cumulative)}
        if batch_file:
            state_fields["new_playlist_path"] = batch_file
        self.state.update(playlist_id, **state_fields)
        return {
            "playlist_path": str(cumulative),
            "new_playlist_path": batch_file,
            "playlist_tracks": len(existing_paths),
        }

    def _record_rekordbox_result(self, playlist_id: str, result: Dict[str, Any]) -> None:
        self.state.update(
            playlist_id,
            last_rekordbox_status=str(result.get("status") or ""),
            last_rekordbox_message=str(result.get("message") or ""),
            last_rekordbox_added=int(result.get("added", 0) or 0),
            last_rekordbox_removed=int(result.get("removed", 0) or 0),
            last_rekordbox_at=_utc_now_iso(),
        )

    def _sync_rekordbox(
        self,
        playlist: Dict[str, Any],
        settings: Dict[str, str],
        playlist_file: str,
    ) -> Dict[str, Any]:
        playlist_id = str(playlist.get("id") or "")
        name = str(playlist.get("name") or playlist.get("folder") or playlist_id)
        result = sync_playlist_to_rekordbox(
            name,
            playlist_file,
            command=str(settings.get("rbsync_command", "")),
            allow_untested=str(settings.get("rbsync_allow_untested", "false")).lower() == "true",
            create=True,
        )
        self._record_rekordbox_result(playlist_id, result)
        return result

    def _refresh_playlist_outputs(
        self,
        playlist: Dict[str, Any],
        settings: Dict[str, str],
        batch_paths: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        outputs = self._write_playlist_outputs(playlist, settings, batch_paths)
        result: Dict[str, Any] = {}
        if (
            str(settings.get("rekordbox_sync_enabled", "false")).lower() == "true"
            and outputs.get("playlist_path")
        ):
            result = self._sync_rekordbox(playlist, settings, outputs["playlist_path"])
        outputs["rekordbox"] = result
        return outputs

    def organize_playlist(self, playlist_id: str, dry_run: bool = False) -> Dict[str, Any]:
        """Move a watched playlist's inbox files into <library>/<YYYY> folders."""
        settings = self.config_store.load()
        playlist = next(
            (item for item in load_watched_playlists(settings) if item["id"] == playlist_id),
            None,
        )
        if playlist is None:
            raise InputError("That watched playlist was not found.")
        from library_metadata import organize_inbox_by_year
        history = getattr(self.download_manager, "history", None)
        if history is None:
            config_path = getattr(self.config_store, "path", None)
            history_path = (
                Path(config_path).parent / "history.json"
                if isinstance(config_path, (str, Path))
                else None
            )
            history = LibraryHistory(history_path)
        root = self._library_root(settings)
        name = str(playlist.get("name") or playlist.get("folder") or playlist_id)
        result = organize_inbox_by_year(
            history,
            root,
            str(playlist.get("folder") or ""),
            playlist_store=self.playlist_store,
            playlist_id=playlist_id,
            playlist_name=name,
            dry_run=dry_run,
        )
        if not dry_run:
            outputs = self._write_playlist_outputs(playlist, settings)
            if outputs.get("playlist_path"):
                result["playlist_path"] = outputs["playlist_path"]
            if (
                outputs.get("playlist_path")
                and str(settings.get("rekordbox_sync_enabled", "false")).lower() == "true"
            ):
                result["rekordbox"] = self._sync_rekordbox(
                    playlist, settings, outputs["playlist_path"]
                )
        return result

    def organize_library(self, directory: str = "", dry_run: bool = False) -> Dict[str, Any]:
        """Move every library file not already in a year folder into <library>/<YYYY>."""
        settings = self.config_store.load()
        root = Path(str(directory or settings.get("download_dir") or DEFAULT_LIBRARY_DIRECTORY)).expanduser()
        from library_metadata import organize_library_by_year
        history = getattr(self.download_manager, "history", None)
        if history is None:
            config_path = getattr(self.config_store, "path", None)
            history_path = (
                Path(config_path).parent / "history.json"
                if isinstance(config_path, (str, Path))
                else None
            )
            history = LibraryHistory(history_path)
        result = organize_library_by_year(
            history,
            root,
            playlist_store=self.playlist_store,
            dry_run=dry_run,
        )
        if not dry_run:
            for playlist in load_watched_playlists(settings):
                self._write_playlist_outputs(playlist, settings)
        return result

    def sync_rekordbox_playlist(self, playlist_id: str) -> Dict[str, Any]:
        """Run rbsync now for one watched playlist using its cumulative manifest."""
        settings = self.config_store.load()
        playlist = next(
            (item for item in load_watched_playlists(settings) if item["id"] == playlist_id),
            None,
        )
        if playlist is None:
            raise InputError("That watched playlist was not found.")
        outputs = self._write_playlist_outputs(playlist, settings)
        if not outputs.get("playlist_path"):
            raise InputError(
                "No saved tracks are recorded for this playlist yet. Run a check first."
            )
        result = self._sync_rekordbox(playlist, settings, outputs["playlist_path"])
        return {**result, "playlist_path": outputs["playlist_path"]}

    def _check_playlist(
        self,
        playlist: Dict[str, Any],
        settings: Optional[Dict[str, str]] = None,
        trigger: str = "manual",
        now: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        settings = settings or self.config_store.load()
        playlist_id = str(playlist["id"])
        name = str(playlist.get("name") or playlist.get("folder") or playlist_id)
        moment = now or datetime.now(timezone.utc)
        previous = self.state.entry(playlist_id)
        previous_seen = {str(key) for key in (previous.get("seen") or [])}
        previous_snapshot = {str(key) for key in (previous.get("snapshot") or [])}
        self.state.update(playlist_id, last_status="checking", last_error="", last_trigger=trigger)
        try:
            tracks = self._playlist_tracks(playlist, settings)
        except Exception as error:
            message = str(error)
            self.state.update(
                playlist_id,
                last_status="failed",
                last_error=message,
                last_checked=_utc_now_iso(moment),
                last_new=0,
                last_added=0,
                last_removed=0,
                last_job_id="",
                last_message=message,
            )
            return {
                "id": playlist_id, "name": name, "status": "failed", "error": message,
                "added": 0, "removed": 0, "downloaded": 0, "existing": 0, "failed": 0,
                "job_id": "",
            }

        current_tracks: List[Track] = []
        current_keys: List[str] = []
        seen_current_keys: set = set()
        for track in tracks:
            key = watchlist_track_key(track)
            if key in seen_current_keys:
                continue
            seen_current_keys.add(key)
            current_tracks.append(track)
            current_keys.append(key)
        added_keys = [key for key in current_keys if key not in previous_snapshot]
        removed_keys = sorted(previous_snapshot - set(current_keys))
        pending = [
            (track, key)
            for track, key in zip(current_tracks, current_keys)
            if key not in previous_seen or key not in previous_snapshot
        ]
        common = {
            "snapshot": sorted(current_keys),
            "last_trigger": trigger,
            "last_added": len(added_keys),
            "last_removed": len(removed_keys),
        }
        if not pending:
            outputs = self._refresh_playlist_outputs(playlist, settings)
            self.state.update(
                playlist_id,
                **common,
                seen=sorted(previous_seen),
                last_status="up_to_date",
                last_error="",
                last_checked=_utc_now_iso(moment),
                last_new=0,
                last_job_id="",
                last_completed=0,
                last_existing=0,
                last_failed=0,
                last_message="",
            )
            return {
                "id": playlist_id, "name": name, "status": "up_to_date",
                "added": len(added_keys), "removed": len(removed_keys),
                "downloaded": 0, "existing": 0, "failed": 0, "job_id": "",
                "playlist_path": outputs.get("playlist_path", ""),
                "new_playlist_path": outputs.get("new_playlist_path", ""),
                "rekordbox": outputs.get("rekordbox") or {},
            }

        if self._cancel_check.is_set():
            self.state.update(
                playlist_id,
                **common,
                seen=sorted(previous_seen),
                last_status="cancelled",
                last_error="",
                last_checked=_utc_now_iso(moment),
                last_new=len(pending),
                last_job_id="",
                last_completed=0,
                last_existing=0,
                last_failed=0,
                last_message="Stopped before downloading.",
            )
            return {
                "id": playlist_id, "name": name, "status": "cancelled",
                "added": len(added_keys), "removed": len(removed_keys),
                "downloaded": 0, "existing": 0, "failed": 0, "job_id": "",
            }

        payload = watchlist_download_payload(
            playlist, settings, [track for track, _key in pending]
        )
        self.state.update(
            playlist_id,
            **common,
            seen=sorted(previous_seen),
            last_status="downloading",
            last_error="",
            last_new=len(pending),
            last_message=f"Downloading {len(pending)} new track{'s' if len(pending) != 1 else ''}…",
        )
        job_id = ""
        try:
            job = self.download_manager.create(payload)
            job_id = str(job.get("id") or "")
            with self._lock:
                self._current_job_id = job_id
                self._current_playlist_id = playlist_id
            finished = self._wait_for_job(job_id)
        except Exception as error:
            message = str(error)
            self.state.update(
                playlist_id,
                last_status="failed",
                last_error=message,
                last_message=message,
                last_checked=_utc_now_iso(),
                last_job_id=job_id,
                last_completed=0,
                last_existing=0,
                last_failed=len(pending),
            )
            return {
                "id": playlist_id, "name": name, "status": "failed", "error": message,
                "added": len(added_keys), "removed": len(removed_keys),
                "downloaded": 0, "existing": 0, "failed": len(pending), "job_id": job_id,
            }
        finally:
            with self._lock:
                self._current_job_id = ""
                self._current_playlist_id = ""

        items = finished.get("items") or []
        successful_keys: List[str] = []
        successful_entries: List[Dict[str, Any]] = []
        job_paths: List[str] = []
        history_paths: Dict[str, str] = {}
        history = getattr(self.download_manager, "history", None)
        if history is not None:
            try:
                history_paths = {
                    str(entry.get("id") or ""): str(entry.get("path") or "")
                    for entry in history.entries()
                }
            except Exception:
                history_paths = {}
        root = self._library_root(settings)
        for index, (track, key) in enumerate(pending):
            item = items[index] if index < len(items) and isinstance(items[index], dict) else {}
            status = str(item.get("status") or "")
            if status in {"downloaded", "existing"}:
                successful_keys.append(key)
                path_value = str(item.get("path") or history_paths.get(str(item.get("media_id") or ""), "") or "")
                if path_value:
                    successful_entries.append({
                        "key": key,
                        "title": track.title,
                        "artist": track.artist,
                        "path": path_value,
                        "year": self._manifest_year(path_value, track, root),
                    })
                    job_paths.append(path_value)
        if successful_entries:
            self.playlist_store.record(
                playlist_id,
                name,
                root,
                successful_entries,
                run_id=job_id,
            )
        outputs = self._refresh_playlist_outputs(playlist, settings, job_paths)
        seen_after = sorted(previous_seen | set(successful_keys))
        failed = int(finished.get("failed", 0) or 0)
        completed = int(finished.get("completed", 0) or 0)
        existing = int(finished.get("existing", 0) or 0)
        if self._cancel_check.is_set() and not successful_keys:
            status = "cancelled"
            last_error = ""
        elif len(successful_keys) == len(pending):
            status = "updated"
            last_error = ""
        elif successful_keys:
            status = "partial"
            last_error = (
                "The check was stopped before all new tracks finished."
                if self._cancel_check.is_set()
                else str(finished.get("message") or "")
            )
        else:
            status = "failed"
            last_error = str(
                finished.get("message") or "The download did not add any new tracks."
            )
        last_message = (
            f"Added {len(successful_keys)} of {len(pending)} "
            f"new track{'s' if len(pending) != 1 else ''}."
        )
        self.state.update(
            playlist_id,
            seen=seen_after,
            last_status=status,
            last_error=last_error,
            last_message=last_message,
            last_checked=_utc_now_iso(),
            last_new=len(pending),
            last_job_id=job_id,
            last_batch_id=job_id if successful_entries else str(previous.get("last_batch_id") or ""),
            last_completed=completed,
            last_existing=existing,
            last_failed=failed,
        )
        return {
            "id": playlist_id, "name": name, "status": status, "error": last_error,
            "added": len(added_keys), "removed": len(removed_keys),
            "downloaded": completed, "existing": existing, "failed": failed,
            "job_id": job_id,
            "playlist_path": outputs.get("playlist_path", ""),
            "new_playlist_path": outputs.get("new_playlist_path", ""),
            "rekordbox": outputs.get("rekordbox") or {},
        }

    def _wait_for_job(self, job_id: str) -> Dict[str, Any]:
        while True:
            snapshot = self.download_manager.snapshot(job_id)
            if snapshot.get("state") in {"complete", "failed", "stopped"}:
                return snapshot
            if self._cancel_check.is_set():
                try:
                    self.download_manager.stop(job_id)
                except InputError:
                    pass
            time.sleep(0.05)


def get_update_status(
    project_root: Path, github_repository: str = DEFAULT_GITHUB_REPOSITORY
) -> Dict[str, Any]:
    """Compare this checkout to its tracked remote without modifying it."""
    if not (project_root / ".git").exists():
        return _github_release_status(github_repository)
    try:
        branch = _git(project_root, "branch", "--show-current")
        if not branch:
            return {"supported": False, "message": "Updates need a normal Git branch checkout."}
        dirty = bool(_git(project_root, "status", "--porcelain"))
        _git(project_root, "fetch", "origin", branch)
        local = _git(project_root, "rev-parse", "HEAD")
        remote = _git(project_root, "rev-parse", f"origin/{branch}")
        if local == remote:
            message = "Your copy is up to date."
        elif dirty:
            message = "An update is available, but local changes must be committed or moved first."
        else:
            message = "An update is ready to install."
        return {
            "supported": True,
            "available": local != remote,
            "can_install": local != remote and not dirty,
            "message": message,
        }
    except (OSError, subprocess.CalledProcessError):
        return {"supported": False, "message": "Could not reach the GitHub update source right now."}


def install_update(
    project_root: Path, github_repository: str = DEFAULT_GITHUB_REPOSITORY
) -> Dict[str, Any]:
    """Fast-forward a clean Git checkout to its current remote branch."""
    status = get_update_status(project_root, github_repository)
    if not status.get("supported"):
        return status
    if not status.get("available"):
        return status
    if not status.get("can_install"):
        return status
    try:
        branch = _git(project_root, "branch", "--show-current")
        _git(project_root, "pull", "--ff-only", "origin", branch)
        return {
            "supported": True,
            "updated": True,
            "message": "Update installed. Close this window and launch the app again.",
        }
    except (OSError, subprocess.CalledProcessError):
        return {"supported": False, "message": "The update could not be installed. Your files were left unchanged."}


def _git(project_root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=project_root,
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.stdout.strip()


def _github_release_status(github_repository: str) -> Dict[str, Any]:
    """Check the latest public GitHub release for packaged, no-install copies."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", github_repository):
        return {"supported": False, "message": "The configured GitHub repository is not valid."}
    url = f"https://api.github.com/repos/{github_repository}/releases/latest"
    try:
        request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": APP_NAME})
        with urlopen(request, timeout=10) as response:  # nosec B310 - fixed GitHub API URL
            release = json.load(response)
    except OSError:
        return {
            "supported": False,
            "message": "Could not check GitHub releases right now. Your app is unchanged.",
        }

    tag = str(release.get("tag_name", "")).lstrip("v")
    release_url = str(release.get("html_url", ""))
    if tag == APP_VERSION:
        return {"supported": False, "available": False, "message": "Your packaged app is up to date."}
    if tag:
        return {
            "supported": False,
            "available": True,
            "message": f"Version {tag} is available. Download it from the GitHub Releases page to update.",
            "release_url": release_url,
        }
    return {
        "supported": False,
        "message": "Updates are published on GitHub Releases. Download the latest release to update this copy.",
    }


def requirements_hash(requirements_path: Path) -> str:
    """Expose a stable requirements checksum for the bootstrapper and tests."""
    return hashlib.sha256(requirements_path.read_bytes()).hexdigest()
