"""Library indexing and reviewable metadata repair; scans never modify audio."""
from __future__ import annotations

import copy
import os
import json
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path

from genre_sources import field_missing, useful_genre, lookup_entry, same_recording

FIELDS = ('title', 'artist', 'album', 'genre', 'bpm', 'key', 'year', 'grouping', 'comment')
DJ_FIELDS = ('genre', 'bpm', 'key')
REQUIRED_FIELDS = ('title', 'artist', *DJ_FIELDS)
ID3_FIELDS = dict(zip(FIELDS, ('TIT2', 'TPE1', 'TALB', 'TCON', 'TBPM', 'TKEY', 'TDRC', 'TIT1', 'COMM')))


def read_tags(path):
    from music_downloader_core import InputError
    from dj_styling import camelot_from_key
    result = dict.fromkeys(FIELDS, '')
    result.update(duration_ms=0, error='')
    try:
        import mutagen
        from mutagen.id3 import ID3, ID3NoHeaderError
        if path.suffix.lower() in {'.mp3', '.wav'}:
            try:
                tags = ID3(path) if path.suffix.lower() == '.mp3' else (mutagen.File(path).tags or {})
            except ID3NoHeaderError:
                tags = {}
            for name, frame in ID3_FIELDS.items():
                result[name] = str(tags.get(frame, ''))
            if hasattr(tags, 'getall'):
                result['comment'] = str(next(iter(tags.getall('COMM')), ''))
        elif path.suffix.lower() in {'.m4a', '.mp4'}:
            audio = mutagen.File(path)
            atoms = {'title':'\xa9nam', 'artist':'\xa9ART', 'album':'\xa9alb', 'genre':'\xa9gen', 'bpm':'tmpo', 'key':'----:com.apple.iTunes:initialkey', 'year':'\xa9day', 'grouping':'\xa9grp', 'comment':'\xa9cmt'}
            for name, atom in atoms.items():
                values = audio.get(atom, [])
                if values:
                    result[name] = values[0].decode('utf-8') if isinstance(values[0], bytes) else str(values[0])
        else:
            audio = mutagen.File(path, easy=True)
            if audio is None:
                raise ValueError('Unsupported or unreadable audio file')
            for name in FIELDS:
                aliases = {'key': ('initialkey', 'key'), 'year': ('date',), 'grouping': ('grouping',), 'comment': ('comment', 'description')}.get(name, (name,))
                for alias in aliases:
                    values = audio.get(alias, [])
                    if values:
                        result[name] = str(values[0])
                        break
        try:
            audio = mutagen.File(path)
            if audio and audio.info:
                result['duration_ms'] = int(audio.info.length * 1000)
        except Exception:
            pass
    except ImportError as error:
        raise InputError('Tag reading needs mutagen. Restart the app to install dependencies.') from error
    except Exception as error:
        result['error'] = str(error)
    result['camelot'] = camelot_from_key(result['key'])
    return result


def write_tags(history, entry_id, updates):
    with history._lock:
        return _write_tags(history, entry_id, updates)


def _write_tags(history, entry_id, updates):
    from music_downloader_core import InputError
    from dj_styling import rekordbox_key
    import mutagen
    path = history.resolve_media(entry_id)
    values = {key: str(updates[key]).strip() for key in FIELDS if key in updates}
    bpm = values.get('bpm', '')
    if bpm and (not re.fullmatch(r"\d+(?:\.\d+)?", bpm) or not 0 < float(bpm) <= 999):
        raise InputError('BPM must be a number between 0 and 999.')
    if values.get('key'):
        values['key'] = rekordbox_key(values['key'])
        if not values['key']:
            raise InputError('Use a musical key such as Am or a Camelot key such as 8A.')
    before = read_tags(path)
    changed = [key for key in values if values[key] != before.get(key, '')]
    if path.suffix.lower() == '.mp3':
        history.mp3_tags(entry_id, values)
    else:
        try:
            audio = mutagen.File(path)
            if audio is None:
                raise InputError('This audio format does not support editing here.')
            if audio.tags is None:
                audio.add_tags()
            if path.suffix.lower() == '.wav':
                from mutagen.id3 import Frames, COMM
                for key, value in values.items():
                    frame = ID3_FIELDS[key]
                    audio.tags.delall(frame)
                    if value:
                        audio.tags.add(COMM(encoding=1, lang='eng', desc='', text=[value]) if key == 'comment' else Frames[frame](encoding=1, text=[value]))
            elif path.suffix.lower() in {'.m4a', '.mp4'}:
                from mutagen.mp4 import MP4FreeForm
                atoms = {'title':'\xa9nam','artist':'\xa9ART','album':'\xa9alb','genre':'\xa9gen','bpm':'tmpo','key':'----:com.apple.iTunes:initialkey','year':'\xa9day','grouping':'\xa9grp','comment':'\xa9cmt'}
                for key, value in values.items():
                    audio.tags.pop(atoms[key], None)
                    if value:
                        audio.tags[atoms[key]] = [int(round(float(value))) if key == 'bpm' else MP4FreeForm(value.encode()) if key == 'key' else value]
            else:
                aliases = {'key':'initialkey','year':'date'}
                for key, value in values.items():
                    field = aliases.get(key,key)
                    if field in audio.tags:
                        del audio.tags[field]
                    if value:
                        audio.tags[field] = [value]
            audio.save()
        except Exception as error:
            raise InputError(str(error)) from error
    return refresh_entry(history, entry_id, 'manual', changed)


def cache_tags(entry, tags, source=None, changed=()):
    previous = entry.get('tags', {})
    entry['tags'] = {key: tags.get(key, '') for key in FIELDS}
    entry['camelot'] = tags.get('camelot', '')
    entry['duration_ms'] = tags.get('duration_ms', 0)
    entry['tag_error'] = tags.get('error', '')
    entry['missing_fields'] = [key for key in REQUIRED_FIELDS if field_missing(key, tags.get(key))]
    entry['needs_review'] = bool(entry['tag_error']) or bool(entry['missing_fields'])
    sources = entry.setdefault('tag_sources', {})
    for name in FIELDS:
        if source and name in changed:
            sources[name] = source if tags.get(name) else 'missing'
        elif field_missing(name, tags.get(name)):
            sources[name] = 'unhelpful' if name == 'genre' and tags.get(name) else 'missing'
        elif previous and previous.get(name) != tags.get(name):
            sources[name] = 'file'
        elif not sources.get(name) or sources[name] == 'missing':
            sources[name] = 'file'
    for name in ('title', 'artist'):
        if tags.get(name):
            entry[name] = tags[name]
    entry['label'] = ' - '.join(filter(None, (entry.get('artist'), entry.get('title')))) or Path(entry['path']).stem


def scan_library(history, directory, cancel=None, progress=None):
    from music_downloader_core import AUDIO_EXTENSIONS, InputError
    root = directory.expanduser().resolve()
    if not root.is_dir():
        raise InputError('The selected music folder does not exist yet.')
    files = sorted((p for p in root.rglob('*') if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS and not p.is_symlink()), key=str)
    old_paths = {str(Path(e['path']).resolve()) for e in history.entries()}
    # Read files outside the history lock; merge by path so concurrent downloads survive.
    inspected = []
    for index, path in enumerate(files):
        if cancel is not None and cancel.is_set():
            break
        if progress:
            progress(total=len(files), completed=index, current=path.name)
        inspected.append((path.resolve(), read_tags(path)))
    if progress:
        progress(total=len(files), completed=len(inspected), current='')
    with history._lock:
        entries = history._read_unlocked()
        by_path = {str(Path(e['path']).resolve()): e for e in entries}
        missing_by_name = {}
        for item in entries:
            if not Path(item['path']).is_file():
                missing_by_name.setdefault(Path(item['path']).name, []).append(item)
        current_by_name = {}
        for path, tags in inspected:
            current_by_name.setdefault(path.name, []).append(path)
        relinked = 0
        for path, tags in inspected:
            old = missing_by_name.get(path.name, [])
            if len(old) == 1 and len(current_by_name[path.name]) == 1:
                candidate = old[0]
                old_tags = candidate.get('tags', {})
                identity_ok = not all(old_tags.get(k) and tags.get(k) for k in ('title','artist')) or same_recording(
                    {'title': old_tags.get('title'), 'artist': old_tags.get('artist'), 'duration_ms':candidate.get('duration_ms',0)},
                    tags.get('title'), tags.get('artist'), tags.get('duration_ms',0))
                duration_ok = not candidate.get('duration_ms') or not tags.get('duration_ms') or abs(candidate['duration_ms']-tags['duration_ms']) <= 5000
                if identity_ok and duration_ok:
                    target = by_path.get(str(path))
                    if target is not None and target is not candidate:
                        entries.remove(target)
                    candidate['path'] = str(path)
                    candidate['format'] = path.suffix[1:].lower()
                    by_path[str(path)] = candidate
                    relinked += 1

            entry = by_path.get(str(path))
            if entry is None:
                parts = path.stem.split(' - ', 1)
                entry = {'id': uuid.uuid4().hex, 'path': str(path), 'title': parts[-1],
                         'artist': parts[0] if len(parts) > 1 else '', 'format': path.suffix[1:].lower(),
                         'source': 'existing', 'source_url': '', 'playlist_id': f'library:{root}',
                         'downloaded_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(path.stat().st_mtime))}
                entries.append(entry)
            cache_tags(entry, tags)
        history._write_unlocked(entries)
    return {'directory': str(root), 'total': len(files), 'relinked': relinked, 'tracked': sum(str(p) in old_paths for p, _ in inspected),
            'untracked': sum(str(p) not in old_paths for p, _ in inspected),
            'needs_review': sum(any(field_missing(k, tags.get(k)) for k in REQUIRED_FIELDS) or bool(tags['error']) for _, tags in inspected),
            'files': [{'name': p.name, 'path': str(p), 'format': p.suffix[1:], 'tracked': str(p) in old_paths} for p, _ in inspected[:500]]}


def relink_entry(history, entry_id, new_path):
    from music_downloader_core import InputError, AUDIO_EXTENSIONS
    path = Path(new_path).expanduser().resolve()
    if not path.is_file() or path.suffix.lower() not in AUDIO_EXTENSIONS:
        raise InputError('Choose an existing audio file path.')
    tags = read_tags(path)
    with history._lock:
        entries = history._read_unlocked()
        entry = next((item for item in entries if item.get('id') == entry_id), None)
        if entry is None:
            raise InputError('That history item was not found.')
        entries = [item for item in entries if item is entry or Path(item['path']).resolve() != path]
        entry['path'] = str(path)
        entry['format'] = path.suffix[1:].lower()
        cache_tags(entry, tags)
        history._write_unlocked(entries)
    return entry


def refresh_entry(history, entry_id, source=None, changed=()):
    path = history.resolve_media(entry_id)
    tags = read_tags(path)
    with history._lock:
        entries = history._read_unlocked()
        for entry in entries:
            if entry['id'] == entry_id:
                cache_tags(entry, tags, source, changed)
        history._write_unlocked(entries)
    return tags


class MusicBrainzUnavailable(Exception):
    """A provider outage; stop contacting it for the remainder of this task."""


def _musicbrainz_response(params, cancel):
    import requests
    from datetime import datetime, timezone
    from email.utils import parsedate_to_datetime
    for attempt in range(3):
        if cancel.is_set():
            return None
        response = None
        try:
            response = requests.get('https://musicbrainz.org/ws/2/recording/', params=params,
                headers={'User-Agent': 'MusicLibraryDownloader/1.8 (https://github.com/jonno85/XCarPlayer)'}, timeout=12)
            response.raise_for_status()
            return response
        except requests.RequestException as error:
            status = response.status_code if response is not None else None
            transient = status is None or status in {429, 500, 502, 503, 504}
            if not transient:
                raise MusicBrainzUnavailable(f'MusicBrainz lookup unavailable (HTTP {status}).') from error
            if attempt == 2:
                raise MusicBrainzUnavailable('MusicBrainz is temporarily unavailable after 3 attempts. Skipping its remaining lookups for this task; Beatport and local analysis can continue.') from error
            delay = 2 ** (attempt + 1)
            retry_after = response.headers.get('Retry-After', '') if response is not None else ''
            try:
                delay = max(delay, float(retry_after))
            except (ValueError, TypeError):
                try:
                    date = parsedate_to_datetime(retry_after)
                    delay = max(delay, (date - datetime.now(timezone.utc)).total_seconds())
                except (ValueError, TypeError, OverflowError):
                    pass
            if delay > 30:
                raise MusicBrainzUnavailable('MusicBrainz requested a longer cooldown. Skipping its remaining lookups for this task; try again later.') from error
            if cancel.wait(delay):
                return None


def musicbrainz_match(entry, cancel):
    from music_downloader_core import normalized_track_key
    query = ' '.join(filter(None, (entry.get('artist'), entry.get('title'))))
    if not query or not entry.get('artist') or not entry.get('title'):
        return {}
    response = _musicbrainz_response({'query': query, 'dismax': 'true', 'fmt': 'json', 'limit': 5}, cancel)
    if response is None:
        return {}
    for item in response.json().get('recordings', []):
        artist = ', '.join(a.get('name', '') for a in item.get('artist-credit', []) if isinstance(a, dict))
        if not same_recording(entry, item.get('title',''), artist, item.get('length',0)):
            continue
        releases = item.get('releases', [])
        from genre_sources import recognized_genre
        tags = [tag for tag in sorted(item.get('tags', []), key=lambda t: t.get('count', 0), reverse=True) if recognized_genre(tag.get('name',''))]
        return {'album': releases[0].get('title', '') if releases else '',
                'year': item.get('first-release-date', ''), 'genre': tags[0].get('name', '') if tags else '',
                '_url': 'https://musicbrainz.org/recording/' + item['id']}
    return {}


def analyze_audio(path):
    """Estimate tempo and tonal key on a bounded sample; results require review."""
    import numpy as np
    from music_downloader_core import ffmpeg_path, InputError
    result = subprocess.run([ffmpeg_path(), '-v', 'error', '-i', str(path), '-t', '120', '-ac', '1', '-ar', '11025', '-f', 'f32le', '-'], capture_output=True, timeout=90)
    if result.returncode:
        raise InputError('Could not decode audio for analysis.')
    y = np.frombuffer(result.stdout, dtype='<f4')
    if len(y) < 11025 * 5 or np.max(np.abs(y)) < 0.0001:
        return {}
    hop, size, sr = 256, 2048, 11025
    frames = np.lib.stride_tricks.sliding_window_view(y, size)[::hop]
    spectra = np.abs(np.fft.rfft(frames * np.hanning(size), axis=1))
    flux = np.maximum(np.diff(spectra, axis=0), 0).sum(axis=1)
    flux -= flux.mean()
    nfft = 1 << (2 * len(flux) - 1).bit_length()
    ac = np.fft.irfft(np.abs(np.fft.rfft(flux, n=nfft)) ** 2)[:len(flux)]
    lags = np.arange(int(sr / hop * 60 / 200), int(sr / hop * 60 / 60) + 1)
    tempos = 60 * sr / hop / lags
    # Resolve octave ambiguity toward common dance tempos, while retaining the estimate label.
    prior = np.exp(-0.5 * (np.log2(tempos / 120) / 0.65) ** 2)
    best_lag = lags[np.argmax(ac[lags] * prior)]
    tempo = str(round(60 * sr / hop / best_lag))
    frequencies = np.fft.rfftfreq(size, 1 / sr)
    mask = (frequencies >= 65) & (frequencies <= 2000)
    pitches = np.rint(69 + 12 * np.log2(frequencies[mask] / 440)).astype(int) % 12
    chroma = np.bincount(pitches, weights=spectra[:, mask].sum(axis=0), minlength=12)
    major = np.array([6.35,2.23,3.48,2.33,4.38,4.09,2.52,5.19,2.39,3.66,2.29,2.88])
    minor = np.array([6.33,2.68,3.52,5.38,2.60,3.53,2.54,4.75,3.98,2.69,3.34,3.17])
    candidates = [(float(np.corrcoef(chroma, np.roll(profile, tonic))[0,1]), tonic, suffix) for profile, suffix in ((major,''),(minor,'m')) for tonic in range(12)]
    score, tonic, suffix = max(candidates)
    output = {'bpm': tempo} if ac[0] > 0 and ac[best_lag] / ac[0] > 0.1 else {}
    if score > 0.5:
        output['key'] = ('C','C#','D','D#','E','F','F#','G','G#','A','A#','B')[tonic] + suffix
    return output


class MetadataTasks:
    """One bounded background scan/repair at a time with review before writes."""
    def __init__(self, history):
        self.history = history
        self.lock = threading.RLock()
        self.task = None
        self.cancel = threading.Event()
        self.last_mb = 0.0
        self.last_apple = 0.0
        self.last_lastfm = 0.0
        self.lookup_cache = {}
        self.lastfm_key = ""

    def snapshot(self):
        with self.lock:
            return copy.deepcopy(self.task)

    def start(self, directory, repair=False, ids=None, lastfm_api_key=""):
        from music_downloader_core import InputError
        if ids is not None and (not isinstance(ids, list) or any(not isinstance(item, str) for item in ids)):
            raise InputError('Choose songs from the library.')
        root = Path(directory).expanduser().resolve()
        if not root.is_dir():
            raise InputError('Choose an existing library folder first.')
        with self.lock:
            if self.task and self.task['state'] in {'running', 'applying'}:
                raise InputError('A library task is already running.')
            self.task = {'id': uuid.uuid4().hex, 'state': 'running', 'kind': 'repair' if repair else 'scan',
                         'completed': 0, 'total': 0, 'current': '', 'proposals': [], 'errors': [], 'warnings': [], 'unresolved': [], 'summary': {}, 'directory': str(root)}
            lastfm_key = str(lastfm_api_key or os.environ.get("LASTFM_API_KEY", "")).strip()
            if lastfm_key != self.lastfm_key:
                self.lookup_cache = {key: value for key, value in self.lookup_cache.items() if key[0] != 'lastfm'}
            self.lastfm_key = lastfm_key
            self.cancel.clear()
        threading.Thread(target=self._run, args=(root, repair, ids), daemon=True).start()
        return self.snapshot()

    def stop(self):
        self.cancel.set()
        return self.snapshot()

    def _update(self, **values):
        with self.lock:
            self.task.update(values)

    def _run(self, root, repair, ids):
        from music_downloader_core import Track, beatport_catalog_match
        from genre_sources import apple_match, lastfm_match, filename_genre_hint, GenreSourceUnavailable
        try:
            summary = scan_library(self.history, root, self.cancel, self._update)
            self._update(summary=summary)
            if repair and not self.cancel.is_set():
                entries = [e for e in self.history.entries() if e['available'] and Path(e['path']).is_relative_to(root) and (not ids or e['id'] in ids) and e.get('needs_review') and e['format'] in {'mp3','flac','m4a','wav','opus','ogg'}]
                self._update(total=len(entries), completed=0)
                musicbrainz_available = True
                available_sources = {"apple": True, "lastfm": True}
                for i, entry in enumerate(entries):
                    if self.cancel.is_set():
                        break
                    self._update(current=entry['label'])
                    current = read_tags(Path(entry['path']))
                    wanted = lookup_entry(entry)
                    proposed = {}
                    def add(values, source, url=''):
                        for key in FIELDS:
                            if values.get(key) and field_missing(key, current.get(key)) and key not in proposed and (key != 'genre' or useful_genre(values[key])):
                                proposed[key] = {'value': str(values[key]), 'source': source, 'url': url, 'review': True, 'previous': str(current.get(key) or '')}
                    identity = {key: entry.get(key, '') for key in ('title', 'artist')}
                    if identity['title'] in {'YouTube item', 'Unknown title'}:
                        identity['title'] = ''
                    add(identity, 'library-index')
                    try:
                        match = beatport_catalog_match(Track(title=wanted['title'], artist=wanted.get('artist',''), duration_ms=entry.get('duration_ms',0)))
                        # Exact artist/title only; broader search matches are not applied silently.
                        if match and same_recording(wanted, match.title, match.artist, match.duration_ms):
                            add({'genre': match.genre, 'bpm': match.bpm, 'key': match.musical_key or match.camelot, 'year': match.released_at}, 'catalog:beatport')
                    except Exception as error:
                        self._error(entry, 'Beatport', error)
                    if self.cancel.is_set():
                        break
                    for provider, lookup, interval in (
                        ('apple', lambda: apple_match(wanted), 3.1),
                        ('lastfm', lambda: lastfm_match(wanted, self.lastfm_key), 1.1),
                    ):
                        if not field_missing('genre', current.get('genre')) or 'genre' in proposed or not available_sources[provider]:
                            continue
                        if not wanted.get('artist') or not wanted.get('title') or (provider == 'lastfm' and not self.lastfm_key):
                            continue
                        cache_key = (provider, wanted['artist'], wanted['title'], wanted.get('duration_ms',0))
                        values = self.lookup_cache.get(cache_key)
                        if values is None:
                            delay = max(0, interval - (time.monotonic() - getattr(self, 'last_' + provider)))
                            if self.cancel.wait(delay):
                                break
                            try:
                                values = lookup()
                                self.lookup_cache[cache_key] = values
                            except GenreSourceUnavailable as error:
                                available_sources[provider] = False
                                with self.lock:
                                    self.task['warnings'].append(str(error))
                                continue
                            except Exception:
                                available_sources[provider] = False
                                with self.lock:
                                    self.task['warnings'].append(f'{provider.title()} lookup failed. Skipping it for this task.')
                                continue
                            finally:
                                setattr(self, 'last_' + provider, time.monotonic())
                        add(values, 'catalog:' + provider, values.get('_url',''))
                    if self.cancel.is_set():
                        break
                    if musicbrainz_available and field_missing('genre', current.get('genre')) and 'genre' not in proposed:
                        delay = max(0, 1.1 - (time.monotonic() - self.last_mb))
                        if self.cancel.wait(delay):
                            break
                        self.last_mb = time.monotonic()
                        try:
                            values = musicbrainz_match(wanted, self.cancel)
                            add(values, 'catalog:musicbrainz', values.get('_url',''))
                        except MusicBrainzUnavailable as error:
                            musicbrainz_available = False
                            with self.lock:
                                self.task['warnings'].append(str(error))
                        except Exception as error:
                            self._error(entry, 'MusicBrainz', error)
                        finally:
                            self.last_mb = time.monotonic()
                    if self.cancel.is_set():
                        break
                    if 'genre' not in proposed:
                        add({'genre': filename_genre_hint(entry)}, 'filename-hint')
                    if any(not current.get(k) and k not in proposed for k in ('bpm', 'key')):
                        try:
                            add(analyze_audio(Path(entry['path'])), 'audio-analysis')
                        except Exception as error:
                            self._error(entry, 'Audio analysis', error)
                    if proposed:
                        with self.lock:
                            self.task['proposals'].append({'id': entry['id'], 'label': entry['label'], 'fields': proposed})
                    unresolved = [key for key in REQUIRED_FIELDS if field_missing(key, current.get(key)) and key not in proposed]
                    if unresolved:
                        reasons = {}
                        for key in unresolved:
                            if key == 'genre':
                                reasons[key] = 'catalog-unavailable' if not musicbrainz_available else 'no-catalog-match'
                            elif key in {'key', 'bpm'}:
                                reasons[key] = 'no-audio-estimate'
                            else:
                                reasons[key] = 'no-identity'
                        with self.lock:
                            self.task['unresolved'].append({'id': entry['id'], 'label': entry['label'], 'fields': unresolved, 'reasons': reasons})
                    self._update(completed=i+1)
            self._update(state='cancelled' if self.cancel.is_set() else 'ready', current='')
        except Exception as error:
            self._update(state='failed', current='', errors=[str(error)])

    def _error(self, entry, source, error):
        with self.lock:
            self.task['errors'].append(f'{entry["label"]}: {source}: {error}')

    def apply(self, task_id, selections):
        with self.lock:
            return self._apply(task_id, selections)

    def _apply(self, task_id, selections):
        from music_downloader_core import InputError
        with self.lock:
            if not self.task or self.task['id'] != task_id or self.task['state'] in {'running', 'applying'}:
                raise InputError('Wait for the metadata task to finish before applying changes.')
            proposals = {p['id']: p for p in self.task['proposals']}
        if any(not isinstance(item, dict) or not isinstance(item.get('fields', []), list) or any(not isinstance(key, str) for key in item.get('fields', [])) for item in selections):
            raise InputError('Choose the proposed fields to save.')
        saved = 0
        for selection in selections:
            entry_id = selection.get('id')
            proposal = proposals.get(entry_id)
            if not proposal:
                continue
            with self.history._lock:
                current = read_tags(self.history.resolve_media(entry_id))
                values = {key: proposal['fields'][key]['value'] for key in selection.get('fields', []) if key in proposal['fields'] and field_missing(key, current.get(key))}
                if values:
                    write_tags(self.history, entry_id, values)
                    for key in values:
                        refresh_entry(self.history, entry_id, proposal['fields'][key]['source'], [key])
                    saved += 1
                for key in selection.get('fields', []):
                    proposal['fields'].pop(key, None)
        self.task['proposals'] = [p for p in self.task['proposals'] if p['fields']]
        root = Path(self.task['directory'])
        self.task['summary']['needs_review'] = sum(e.get('needs_review', True) for e in self.history.entries() if e['available'] and Path(e['path']).is_relative_to(root))
        return saved


def _organize_files_by_year(history, root, files, *, source, dry_run=False, now=None):
    """Shared year-folder move planner/executor; returns (result, moved_pairs)."""
    import shutil
    from datetime import datetime
    from music_downloader_core import parse_provider_datetime
    from dj_styling import sidecar_path, stems_directory

    entries = history.entries()
    by_path = {str(Path(entry['path']).resolve()): entry for entry in entries}
    fallback_year = (now or datetime.now()).year
    reserved = set()
    moves = []
    for path in files:
        tags = read_tags(Path(path))
        entry = by_path.get(str(path.resolve()))
        year = None
        year_source = ''
        if entry:
            parsed = parse_provider_datetime(entry.get('released_at'))
            if parsed and 1900 <= parsed.year <= 2100:
                year, year_source = parsed.year, 'release date'
        if year is None:
            parsed = parse_provider_datetime(tags.get('year'))
            if parsed and 1900 <= parsed.year <= 2100:
                year, year_source = parsed.year, 'year tag'
        if year is None:
            year, year_source = fallback_year, 'today'

        target_directory = root / f'{year:04d}'
        if path.parent.resolve() == target_directory.resolve():
            continue
        target = target_directory / path.name
        counter = 2
        while target.exists() or str(target.resolve()) in reserved:
            target = target_directory / f'{path.stem} ({counter}){path.suffix}'
            counter += 1
        reserved.add(str(target.resolve()))
        sidecar = sidecar_path(path)
        stems = stems_directory(path)
        target_sidecar = sidecar_path(target)
        target_stems = stems_directory(target)
        moves.append({
            'from': str(path),
            'to': str(target),
            'year': year,
            'year_source': year_source,
            'title': str(tags.get('title') or '').strip() or path.stem,
            'artist': str(tags.get('artist') or '').strip(),
            'has_sidecar': sidecar.is_file(),
            'has_stems': stems.is_dir(),
            'sidecar_from': str(sidecar) if sidecar.is_file() else '',
            'sidecar_to': str(target_sidecar) if sidecar.is_file() else '',
            'stems_from': str(stems) if stems.is_dir() else '',
            'stems_to': str(target_stems) if stems.is_dir() else '',
        })

    by_year = {}
    for move in moves:
        by_year[str(move['year'])] = by_year.get(str(move['year']), 0) + 1
    result = {
        'directory': str(root),
        'inbox': str(source),
        'dry_run': bool(dry_run),
        'moved': 0 if dry_run else len(moves),
        'planned': len(moves),
        'by_year': by_year,
        'moves': moves[:500],
        'playlist_path': '',
    }
    if dry_run or not moves:
        return result, []

    moved_pairs = []
    for move in moves:
        old = Path(move['from'])
        target = Path(move['to'])
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(old), str(target))
        if move['sidecar_from'] and Path(move['sidecar_from']).is_file():
            Path(move['sidecar_to']).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(move['sidecar_from'], move['sidecar_to'])
            try:
                sidecar_document = json.loads(Path(move['sidecar_to']).read_text(encoding='utf-8'))
            except (OSError, ValueError):
                sidecar_document = None
            if sidecar_document is not None:
                replacements = [
                    (move['from'], move['to']),
                    (move['stems_from'], move['stems_to']),
                    (move['sidecar_from'], move['sidecar_to']),
                ]
                resolved_replacements = [
                    (Path(old_value).resolve(), new_value)
                    for old_value, new_value in replacements
                    if old_value and new_value and (Path(old_value).exists() or Path(old_value).parent.exists())
                ]
                def rewrite_paths(value):
                    if isinstance(value, str):
                        for old_value, new_value in replacements:
                            if old_value and new_value:
                                value = value.replace(old_value, new_value)
                        if os.path.isabs(value):
                            try:
                                resolved_value = Path(value).resolve()
                                for old_path, new_value in resolved_replacements:
                                    if resolved_value == old_path or resolved_value.is_relative_to(old_path):
                                        suffix = resolved_value.relative_to(old_path)
                                        return str(Path(new_value) if str(suffix) == '.' else Path(new_value) / suffix)
                            except (OSError, ValueError):
                                pass
                        return value
                    if isinstance(value, list):
                        return [rewrite_paths(item) for item in value]
                    if isinstance(value, dict):
                        return {key: rewrite_paths(item) for key, item in value.items()}
                    return value
                try:
                    Path(move['sidecar_to']).write_text(
                        json.dumps(rewrite_paths(sidecar_document), ensure_ascii=False, indent=2) + '\n',
                        encoding='utf-8',
                    )
                except OSError:
                    pass
        if move['stems_from'] and Path(move['stems_from']).is_dir():
            Path(move['stems_to']).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(move['stems_from'], move['stems_to'])
        moved_pairs.append((old.resolve(), target.resolve(), move, read_tags(target)))

    with history._lock:
        current = history._read_unlocked()
        indexed = {str(Path(entry['path']).resolve()): entry for entry in current}
        for old, new, move, tags in moved_pairs:
            entry = indexed.pop(str(old), None)
            if entry is None:
                entry = {
                    'id': uuid.uuid4().hex,
                    'path': str(new),
                    'title': move['title'],
                    'artist': move['artist'],
                    'format': new.suffix[1:].lower(),
                    'source': 'existing',
                    'source_url': '',
                    'playlist_id': f'library:{root}',
                    'downloaded_at': '',
                    'download_confirmed': False,
                    'released_at': '',
                    'available': True,
                }
                current.append(entry)
            else:
                entry['path'] = str(new)
                entry['format'] = new.suffix[1:].lower()
                entry['available'] = True
            cache_tags(entry, tags)
            entry['path'] = str(new)
            indexed[str(new)] = entry
        history._write_unlocked(current)

    return result, moved_pairs


def organize_inbox_by_year(
    history,
    library_root,
    inbox_folder,
    *,
    playlist_store=None,
    playlist_id='',
    playlist_name='',
    dry_run=False,
    now=None,
):
    """Move one playlist inbox into <library>/<YYYY>/ and update its manifest."""
    from music_downloader_core import (
        AUDIO_EXTENSIONS,
        InputError,
        Track,
        validate_inbox_folder,
        watchlist_track_key,
    )

    root = Path(str(library_root or '')).expanduser().resolve()
    if not root.is_dir():
        raise InputError('Choose an existing library folder first.')
    folder = validate_inbox_folder(inbox_folder)
    source = (root / folder).resolve()
    if source == root or not source.is_relative_to(root):
        raise InputError('The inbox folder must stay inside your music library.')
    if not source.is_dir():
        raise InputError('The inbox folder does not exist yet.')
    files = sorted(
        (
            path for path in source.rglob('*')
            if path.is_file()
            and path.suffix.casefold() in AUDIO_EXTENSIONS
            and not path.is_symlink()
            and not any(
                part.casefold().endswith('.stems')
                for part in path.relative_to(source).parent.parts
            )
        ),
        key=str,
    )
    result, moved_pairs = _organize_files_by_year(
        history, root, files, source=source, dry_run=dry_run, now=now
    )
    if dry_run or not moved_pairs or playlist_store is None:
        return result
    mapping = {str(old): str(new) for old, new, _move, _tags in moved_pairs}
    playlist_store.update_paths(mapping)
    if playlist_id:
        rows = []
        for old, new, move, tags in moved_pairs:
            title = move['title']
            artist = move['artist']
            key = (
                watchlist_track_key(Track(title=title, artist=artist))
                if title and artist
                else f'path:{new}'
            )
            rows.append({
                'key': key,
                'title': title,
                'artist': artist,
                'path': str(new),
                'year': f"{move['year']:04d}",
            })
        if rows:
            playlist_store.record(playlist_id, playlist_name, root, rows, run_id='organized')
    return result


def organize_library_by_year(
    history,
    library_root,
    *,
    playlist_store=None,
    dry_run=False,
    now=None,
):
    """Move every audio file not already directly in <library>/<YYYY>/ there.

    Existing YYYY/MM folders are consolidated into their parent year folder.
    Manifest paths for every watched playlist are updated, but no track is
    added to or removed from a playlist.
    """
    from music_downloader_core import AUDIO_EXTENSIONS, InputError

    root = Path(str(library_root or '')).expanduser().resolve()
    if not root.is_dir():
        raise InputError('Choose an existing library folder first.')
    files = sorted(
        (
            path for path in root.rglob('*')
            if path.is_file()
            and path.suffix.casefold() in AUDIO_EXTENSIONS
            and not path.is_symlink()
            and not any(part.casefold().endswith('.stems') for part in path.relative_to(root).parent.parts)
            and not (
                path.parent.parent == root
                and re.fullmatch(r'\d{4}', path.parent.name)
            )
        ),
        key=str,
    )
    result, moved_pairs = _organize_files_by_year(
        history, root, files, source=root, dry_run=dry_run, now=now
    )
    if not dry_run and moved_pairs and playlist_store is not None:
        mapping = {str(old): str(new) for old, new, _move, _tags in moved_pairs}
        playlist_store.update_paths(mapping)
    return result
