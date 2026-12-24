"""Embedded ID3 editing and portable playlist regression checks."""
import tempfile
import unittest
from pathlib import Path

from mutagen.id3 import ID3, APIC, TIT2
from music_downloader_core import LibraryHistory, Track, InputError


class LibraryTagTests(unittest.TestCase):
    def test_edit_clear_and_preserve_artwork(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audio = root / 'song.mp3'
            tags = ID3()
            tags.add(TIT2(encoding=3, text=['Original']))
            tags.add(APIC(encoding=3, mime='image/png', type=3, desc='Cover', data=b'cover'))
            tags.save(audio)
            history = LibraryHistory(root / 'history.json')
            entry = history.record(audio, Track(artist='Artist', title='Original'), 'text', 'mp3', 'batch')
            self.assertEqual(history.mp3_tags(entry['id'])['title'], 'Original')
            result = history.mp3_tags(entry['id'], {'title': 'Edited', 'key': '8A', 'bpm': '126', 'genre': 'House'})
            self.assertEqual((result['key'], result['camelot']), ('Am', '8A'))
            self.assertEqual(ID3(audio).getall('APIC')[0].data, b'cover')
            self.assertEqual(history.entries()[0]['title'], 'Edited')
            self.assertEqual(history.mp3_tags(entry['id'], {'genre': ''})['genre'], '')
            with self.assertRaises(InputError):
                history.mp3_tags(entry['id'], {'bpm': 'invalid'})
            self.assertEqual(history.mp3_tags(entry['id'])['bpm'], '126')
            exports = history.export_playlist(entry['id'], 'DJ Set')
            for path in exports.values():
                content = Path(path).read_text(encoding='utf-8-sig')
                self.assertEqual(content.splitlines(), ['#EXTM3U', 'song.mp3'])

    def test_archive_restore_persists_without_changing_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audio = root / 'song.mp3'
            audio.write_bytes(b'unchanged audio')
            history = LibraryHistory(root / 'history.json')
            entry = history.record(audio, Track(artist='Artist', title='Song'), 'text', 'mp3', 'batch')
            history.set_archived([entry['id']], True)
            reopened = LibraryHistory(history.path)
            self.assertTrue(reopened.entries()[0]['archived'])
            self.assertEqual(reopened.resolve_media(entry['id']), audio.resolve())
            self.assertEqual(audio.read_bytes(), b'unchanged audio')
            reopened.set_archived([entry['id']], False)
            self.assertFalse(history.entries()[0]['archived'])
            with self.assertRaises(InputError):
                history.set_archived([entry['id'], 'unknown'], True)
            self.assertFalse(history.entries()[0]['archived'])
            with self.assertRaises(InputError):
                history.set_archived([entry['id']], 'false')

    def test_new_download_does_not_evict_old_archived_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history = LibraryHistory(root / 'history.json')
            history._write_unlocked([{'id': str(i), 'path': str(root / f'{i}.mp3'), 'archived': True} for i in range(2000)])
            history.record(root / 'new.mp3', Track(title='New'), 'text', 'mp3', 'batch')
            self.assertEqual(len(history.entries()), 2001)
            self.assertTrue(any(item['id'] == '1999' for item in history.entries()))

    def test_existing_file_reuse_keeps_original_download_date_and_release_date(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            audio=root/'song.mp3'
            audio.write_bytes(b'audio')
            history=LibraryHistory(root/'history.json')
            original=history.record(audio,Track(title='Song',released_at='2025-03-14'),'beatport','mp3','first')
            reused=history.record(audio,Track(title='Song'),'existing','mp3','second')
            self.assertEqual(reused['downloaded_at'],original['downloaded_at'])
            self.assertEqual(reused['released_at'],'2025-03-14')
            self.assertTrue(reused['download_confirmed'])
            other=root/'existing.mp3'
            other.write_bytes(b'audio')
            imported=history.record(other,Track(title='Existing'),'existing','mp3','scan')
            self.assertEqual(imported['downloaded_at'],'')
            self.assertFalse(imported['download_confirmed'])
