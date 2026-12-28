# Music Library Downloader

A simple local browser UI for collecting permitted music into a consistent audio library.

It accepts:

- a YouTube song or playlist link;
- a public Spotify track or playlist link;
- a public Beatport track or playlist link;
- a public Bandcamp album or track link;
- a public Shazam song link; or
- a `.txt` file (or pasted list), with one song per line.

Spotify, Beatport, Bandcamp, and Shazam links are used to read public track metadata only. Each listed track is then matched against YouTube and saved in the selected format with embedded title and artist metadata. This creates a consistent local library without attempting to access streaming-service audio. An album link is the Bandcamp playlist: every track on that album is listed.

For direct-link playlist downloads (a YouTube playlist, Spotify playlist, Beatport playlist, or Bandcamp album), the download form shows **Save playlist in a single folder**, checked by default, so every track and the playlist file stay together. Optionally enter a folder inside the music library, or leave it blank to use the download inbox. Uncheck the option on the fly to follow the global year folder settings instead.

The interface is available in English and Italian. It also includes a native destination-folder picker, download history, pause and stop for in-progress jobs, an in-app player with a downloaded-song selector and play/stop controls, duplicate highlighting, and selectable MP3, M4A, FLAC, WAV, or Opus output.

## Start it

### No-install release

GitHub Releases can contain self-contained Windows, macOS, and Linux bundles built by the included workflow. Download the bundle for the operating system, unpack it, and run `MusicLibraryDownloader` (or `MusicLibraryDownloader.exe` on Windows). Python and app libraries are bundled.

On macOS, Gatekeeper often shows **“MusicLibraryDownloader” is damaged and can’t be opened** for this zip. The app is not actually corrupt: it is an unsigned PyInstaller bundle, and macOS treats a quarantined ad-hoc signature as damaged. After unzipping, run this once in Terminal on the extracted app, then open it again:

```sh
xattr -cr /path/to/MusicLibraryDownloader.app
open /path/to/MusicLibraryDownloader.app
```

Replace the path with the real location (Downloads, Desktop, or Applications). Newer macOS zips also include `Open If Blocked.command`; double-click that after you allow it in System Settings if Finder still blocks the `.app`. A Developer ID signature and Apple notarization would avoid this prompt; the current workflow does not sign or notarize.

### Run from the repository

This path needs Python 3.9+ installed once. The launcher automatically creates a private `.music-library-venv` and installs or updates all app libraries; nothing is installed into the system Python.

From the repository root, first enter this project:

```sh
cd desktop-downloader
```

| Operating system | Start command |
| --- | --- |
| Windows | Double-click `launch.bat` |
| macOS / Linux | `./launch.sh` |
| Any | `python3 launch.py` |

On macOS/Linux, make the launcher executable once if needed:

```sh
chmod +x launch.sh
./launch.sh
```

The app opens at a random `127.0.0.1` address in the default browser. It only listens on the local computer. Keep the launcher terminal open while a download is running.

## First use

1. Pick YouTube, Spotify, Beatport, Bandcamp, Shazam, or **Song list**.
2. Paste the URL, choose a `.txt` file, or paste one song per line.
3. Choose a music folder and optionally save it as the default.
4. Confirm you have the right or permission to download the tracks, then start. Pause or stop from the download status panel if you need to wait or cancel remaining tracks.

Spotify public tracks and playlists are read from their public embed pages. No Spotify login, Premium subscription, Client ID, or Client Secret is required. Preview the extracted tracks before downloading so titles can be corrected or excluded. Private playlists are not available through this method.

If Spotify changes or blocks its public page, export the playlist as TXT or CSV and choose **Or import exporter TXT/CSV**. Artist/title columns are detected automatically; plain text should contain one `Artist - Title` entry per line.

Shazam song links are read from the public page metadata, including artist, title, duration, genre, and release date. Paste the song link and optionally use **Preview tracks** to edit the title or artist before downloading.

If YouTube asks you to sign in or confirms that you are not a bot, expand **Only if YouTube asks you to sign in** and choose the browser where you are already signed in. The downloader reads that browser’s local cookies only for the requested download; it never uploads or saves them.

The default folder and update preference are stored in the operating system’s per-user configuration location, not in this repository.

On Linux the native folder button uses `zenity` (GNOME and related desktops) or `kdialog` (KDE). Install either utility if the desktop image does not already include one. Windows and macOS use their built-in folder dialogs.

## Rekordbox workflow

Use the local music folder as the source of truth and let Rekordbox reference it:

1. Choose a stable folder that will not be renamed or moved.
2. In **Audio format & Rekordbox options**, use MP3 320 kbps for the widest Pioneer/CDJ compatibility. M4A and FLAC are suitable only after checking the target player model.
3. Enable **Create a Rekordbox-compatible .m3u8 playlist** and import that playlist into Rekordbox.
4. Optional: enable **Save in year folders** so each file lands in `<music folder>/YYYY/` (for example `2006/`, `2026/`) using the track’s release or upload date from Spotify, Beatport, Bandcamp, Shazam, or YouTube; playlists are written to `<music folder>/_playlists/`. If the provider does not send a date, the current year is used. Or enable **Save in year/month folders** to save under `<music folder>/<inbox>/YYYY/MM` instead. Duplicate detection looks through the whole music folder, so a track already saved elsewhere is reused rather than downloaded again.
5. Let Rekordbox analyze the waveform, beatgrid, and cues, then use Rekordbox’s own Device Library export for USB media. BPM and key are already written into the file. Rekordbox analysis replaces the BPM column (that is what builds the beatgrid). To keep the catalog key, turn off **Key** under Preferences → Analysis → Track Analysis before import.
6. Each saved track also gets a `.dj.json` sidecar with Camelot numbering, harmonic neighbours, FX do/don’t hints, and which STEM is worth extracting. Import that JSON only as notes; Rekordbox ignores it.
7. File tags Rekordbox reads on MP3 import: **Genre**, **BPM**, **Key**, **Year**, **Grouping**, and **Comments**. Genre, BPM, and key come from Beatport when the link is a Beatport page; Spotify, YouTube, and pasted lists are looked up on Beatport’s public search. If that lookup misses, BPM and key are estimated from the saved audio. The key is stored as classic notation (`Am`, `F#`) so Rekordbox can show it as Camelot. The playlist name is written to Grouping and Comments, together with the year-month crate (`2026-09`), genre, BPM, and Camelot code. Year is the file’s date tag; month stays in the folder and in Comments. Rekordbox **My Tags** and colour labels are stored only in Rekordbox’s database. After import, use **Reload Tags** if you re-export files that are already in the collection.
8. Optional: enable **Extract suggested vocal/drums WAVs for Rekordbox**. That writes `Track Name.stems/vocal.wav` and/or `drums.wav` only when the hint says they are useful. Import those WAVs as normal tracks (third deck, sampler, or USB). Rekordbox native STEMS still run on the mixed file in Performance mode and do **not** ingest these WAVs. Stem export needs [Demucs](https://github.com/adefossez/demucs) installed separately (`pip install demucs` in the app venv, or a `demucs` command on your PATH). Quality follows the YouTube source.
9. Use **Compare folder** to identify files that are in the folder but not in this app’s history. It is deliberately a read-only diff: it never moves or deletes music.

Do not perform an automatic two-way file sync against Rekordbox’s database. Rekordbox owns cue points, beatgrids, analysis, and device-export state; moving or deleting files behind it creates missing-track references. If the library must live on two computers, sync the stable audio folder one way and relocate missing files from inside Rekordbox.

FLAC and WAV output are lossless containers, but transcoding a lossy YouTube source cannot restore information already removed from that source.

## Updates

When run from a clean Git checkout, **Check for updates** compares the current branch with `origin` and can apply a fast-forward update. Restart the app afterward so its isolated environment can install any new libraries.

Packaged or ZIP copies cannot safely rewrite themselves. The same button checks GitHub Releases and links to the latest release when one is available.

## Publish no-install bundles

The repository workflow at `../.github/workflows/build-desktop.yml` creates Windows, macOS, and Linux artifacts with PyInstaller. Every push to `main` builds all three platforms and publishes a new GitHub Release with the next patch version (for example, after `v1.8.0` it publishes `v1.8.1`), injecting that version into `APP_VERSION` in `music_downloader_core.py` for the build. Publishing a GitHub Release manually attaches the matching bundles to that release. A manually dispatched workflow keeps bundles as downloadable workflow artifacts without creating a release.

## Important use note

Only download audio you own, are licensed to download, or otherwise have permission to save. Service availability and matching quality depend on the source pages and YouTube results; review output files before relying on them for a curated library.

## Development checks

```sh
python3 -m unittest discover -s tests -v
python3 -m py_compile launch.py music_downloader_core.py music_downloader_ui.py
```

### Library, inbox, tags, and playback

Choose a **Music folder** as the library root. **Download inbox subfolder** defaults
to `_inbox`; new files are saved there (optionally under `YYYY/MM`). Changing this
setting affects future downloads. Existing songs stay in place. Duplicate checks
search the entire library recursively, comparing embedded artist/title as well as
filenames; a known duration mismatch prevents reuse.

**Rescan library** imports existing files into the searchable library and reads
their embedded tags without changing audio. Choosing a new root starts a scan.
**Needs review** shows songs missing title, artist, genre, BPM or key, plus files
whose tags could not be read. **Ready** means those fields are present; it does
not certify that an estimate is correct. Album, year and comments are optional.
Use **Download inbox**, **Active**, **Archived**, or **All songs** to narrow the list.
Archive/Restore changes visibility only; each page contains up to 25 songs.

Song rows show genre, BPM, key/Camelot and the origin of each value. Open
**Actions → View / edit tags** for the separate editor. MP3, M4A, FLAC, WAV and
Opus tags can be edited in place; artwork and unrelated tags are retained.
Camelot input such as `8A` is saved as a musical key such as `Am`. Reload tags
in your DJ application after editing. The bottom player has previous/next,
play/pause, an audio waveform with seek and elapsed/total time, and volume
controls. Waveforms are generated from the actual audio and cached per track;
browser codec support applies.

**Find missing metadata** scans first, then proposes missing values in a background
task. Use it for the library or for one song from its Actions menu. Sources are:

- Library index: known title/artist values are proposed when embedded names are
  missing. These require review, since indexed names may come from filenames.
- Beatport: exact artist/title catalog matches for genre, BPM, key and release date.
- Apple iTunes Search: a matching song's catalog genre (often broad, such as Dance).
  Calls are spaced at least 3.1 seconds apart and results are cached for the app session.
- Last.fm (optional): recognizable genre tags, filtering out Music, favorites,
  seen-live labels and other non-genre tags. Enter a key under **Genre sources**
  or set `LASTFM_API_KEY` before launch. The entered key is held in memory only,
  excluded from task/history responses, and never saved to preferences.
- MusicBrainz: matching recording/artist and available duration for album, date
  and community genre tags. Requests are spaced at least 1.1 seconds apart.
- Filename hints: a recognized leading genre label such as `[Chillout Breaks]`
  is offered for review only when catalogs cannot supply a genre.
- Local audio analysis: estimated BPM and tonal key from up to 120 seconds of
  audio. Tempo may be half/double time and key is an estimate; no genre is guessed.

Select the proposed fields and click **Save selected missing fields**. Existing
values, including manual edits made since the lookup, are preserved. Source labels
are retained in the local index. Unmatched fields stay missing; lookup errors are
shown in the task. Cancellation stops between files/provider calls. A running
provider call or local decoder may finish first. Scans and lookups do not write
new tags until proposals are selected and saved. MusicBrainz transient failures
are retried up to three attempts with backoff and Retry-After handling. If the
service stays unavailable, the task shows one warning and skips further
MusicBrainz calls while Beatport and local analysis continue. Run a new repair
task later to try the service again. Stopping or seeking playback may close an
audio connection early; these expected disconnects are handled quietly.


Enable **Create Rekordbox (.m3u8) and Serato (.m3u) playlists** when downloading,
or use **Actions → Export DJ playlist** for a previous batch. Both files are
saved alongside the music and reference its actual locations. Keep those paths
valid when moving the library. Cues and beatgrids belong to the DJ application.

Repair results list unresolved fields per song under **No suggestion available**.
A finished task means every candidate was checked, not that every missing field
was recovered. Existing BPM/key values are retained, and local analysis does not
classify genre.

Generic genres such as **Music**, **Unknown**, **Other**, and **N/A** count as
missing for review and repair. They remain in the file until you approve a useful
replacement. Useful genres are protected even if edited after a lookup. Generic
catalog responses are rejected, and a broad result cannot overwrite an existing
specific genre. Search names omit upload decoration such as `[Visualizer]` and
`(Official Full Stream)` while retaining remix names. A missing Original/Extended
Mix suffix is accepted only with a corroborating file duration. Original names
are not rewritten by search cleanup.

### Beatport shared playlists

Public `/playlists/share/...` links use a browser-compatible HTTP connection
(`curl-cffi`) for playlist imports and catalog lookups. This avoids the plain
HTTP client's 403 browser-check response on supported public pages. Restart
through the launcher after updating so the dependency is installed. Browser
cookies, account passwords and audio streams are not read by playlist import.
If Beatport still requires an interactive browser check, sign-in, or temporarily
limits requests, the app now reports that condition instead of calling the link
invalid. TXT/CSV track-list import remains available as a fallback.

### Settings and missing files

The main page has **Download**, **Music library**, and **Playlists** tabs. The
**Playlists** tab holds watched playlists, organize-by-year actions, check
scheduling, and an expandable song inspector for existing, newly added, and
currently downloading tracks. The inspector supports text search, A/Z, Z/A,
first-added and last-added sorting, playback, and the same tag editor as the
music library. Playlist rows show song counts, status, year-folder mode, and
new-track counts even while collapsed; playlists themselves can be searched
and sorted too. Playlist forms, rows, and inspector groups can be collapsed to
keep the view compact. **Expand all** and **Collapse all** control playlist rows
and song groups together; individual open/closed choices are retained during
background refreshes. rbsync integration options live under
**Settings → Connections**. **Settings → Library → Move all songs to year
folders** organizes every audio file not already directly in a `YYYY/` folder,
including files in old `YYYY/MM` folders, updating history and all playlist
manifest paths without overwriting existing files.
The header **Settings** button opens categories for Library, Downloads,
Metadata, Display, Connections, and About & updates. Folder/inbox, format, playlist export,
year/month folders, stems, language, displayed song information, browser choice,
Last.fm session key, and update repository are organized there. Download and
connection preferences are saved between restarts; the Last.fm key stays in
memory only. Playlist name remains on the download form as a per-batch choice.

### Watched playlists and scheduled checks

Open the main-page **Playlists** tab to add public YouTube or Spotify playlists, Beatport
share playlists, or Bandcamp albums to monitor. Paste a link, optionally set a
name and subfolder, and choose **Add playlist**; then confirm you have the rights
or permission to download their tracks and choose **Save playlists**. Entries are
stored in `settings.json` under `watched_playlists` as a JSON list of
`{id, name, url, source, folder, enabled}` objects, alongside
`watchlist_interval_minutes` and `watchlist_rights_confirmed`. Each playlist uses
a unique relative subfolder under the default music folder; leaving the folder
blank names it from the playlist.

Choose **Check now** (or an individual playlist's **Check** button) for an
on-demand check. The first check treats every current track as new and downloads
it into the playlist's subfolder; later checks compare the playlist snapshot and
download only newly added tracks. Existing whole-library duplicate detection
still applies, and failed tracks are retried by the next check. **Stop check**
cancels the active check and its download job. Track progress and per-playlist
results appear in the same section.

Set **Automatic check interval (minutes)** above `0` to let the in-app scheduler
check due enabled playlists while the app is open; use `0` to disable scheduled
checks. Rights confirmation is required for both manual and scheduled checks.
The snapshot of previously seen tracks lives in `watchlist_state.json` beside
`settings.json` in the per-user configuration directory, so removals and later
re-additions are detected across restarts.

Each watched playlist also has a **Year folders** option and a persistent
manifest (`playlists.json` beside `settings.json`, keyed by playlist ID).
After every check the app updates:

- `<music folder>/_playlists/<playlist name>.m3u8` — cumulative playlist with
  every track recorded for that watchlist, using paths relative to the file;
- `<music folder>/_playlists/<playlist name> - new.m3u8` — only the tracks added
  by the latest check. Import this once in Rekordbox to add new files to the
  collection, then sync the playlist.

For a playlist that already downloaded into its old subfolder (for example
`_inbox/ape`), enable **Year folders** and click **Move to year folders** on
its row. The move is collision-safe: it moves audio files into
`<music folder>/YYYY/` (release date, then embedded Year tag, then current
year), moves matching `.dj.json` sidecars and `.stems/` folders, never
overwrites an existing file (adds `(2)` etc. on collision), updates history
paths, and records the moved tracks in the playlist manifest. Run this before
importing those files into Rekordbox when possible; if they are already in
Rekordbox, use its relocation/auto-relocate feature afterward.

### Automatic Rekordbox playlist updates with rbsync

Enable **Update Rekordbox playlists automatically with rbsync** under
**Settings → Connections** to run the optional
[`rbsync`](https://github.com/YasiSaps/rekordbox-playlist-sync) tool after each
check. rbsync updates the existing Rekordbox playlist in place (keeping its ID,
cues, and beatgrids) from the cumulative `.m3u8`. The app runs `rbsync plan`
first and only applies when it is safe: it stops and reports **needs import**
when new files are not yet in the Rekordbox collection, blocks removals of
tracks unrelated to the manifest, and allows removals that only replace old
missing locations with the same filename after a move. Rekordbox must be closed
for rbsync to write; rbsync makes its own database backup automatically. New
files must be imported into Rekordbox once (import the `- new.m3u8` file or drag
the files in), then the next check or **Sync Rekordbox** button adds them to the
existing playlist. Enter a custom `rbsync` path if it is not on `PATH`; enable
**Allow untested Rekordbox versions** only if rbsync asks for
`--allow-untested`.

The local HTTP API exposes the same features for scripts:
`GET /api/watchlists` returns the playlists, state, and active task;
`POST /api/watchlists/save` accepts `playlists`, `interval_minutes`, and
`rights_confirmed`; `POST /api/watchlists/check` accepts an optional `id`;
`POST /api/watchlists/stop` cancels the active check;
`POST /api/watchlists/organize-by-year` accepts `id` and optional `dry_run`;
and `POST /api/watchlists/rekordbox-sync` accepts `id` to run rbsync now.

Missing-file rows have an explicit status and a working Actions menu rather than
fading all controls. **Rescan library** reconnects an old history entry when a
unique matching filename is found under the library root, with cached identity
and duration checks where available. It keeps the history ID and archive state,
and merges a duplicate index entry at the recovered path. Ambiguous matches are
left for **Actions → Locate file**, where you can supply the full audio path.
The **Missing files** filter helps find those entries. Relinking updates only the
index; it does not move or retag audio files.
