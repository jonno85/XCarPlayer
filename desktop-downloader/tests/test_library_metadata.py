"""Scanning, review-only repair and safe nested downloads."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from mutagen.id3 import ID3, TIT2, TPE1, TCON, TBPM, TKEY
from music_downloader_core import LibraryHistory, Track, ConfigStore, inbox_directory, InputError
from library_metadata import MetadataTasks, read_tags, write_tags, scan_library


class LibraryMetadataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.history = LibraryHistory(self.root / 'history.json')
        apple = patch('genre_sources.apple_match', return_value={})
        apple.start()
        self.addCleanup(apple.stop)

    def audio(self, name='unhelpful-filename.mp3', **values):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        tags = ID3()
        for key, frame in [('title',TIT2),('artist',TPE1),('genre',TCON),('bpm',TBPM),('key',TKEY)]:
            if values.get(key):
                tags.add(frame(encoding=3, text=[values[key]]))
        tags.save(path)
        return path

    def wait_task(self, manager):
        for _ in range(200):
            task = manager.snapshot()
            if task['state'] != 'running':
                return task
            time.sleep(.01)
        self.fail('Background task did not finish')

    def test_scan_imports_tags_and_keeps_archive_and_manual_provenance(self):
        audio = self.audio(title='Song', artist='Artist', genre='House', bpm='126', key='Am')
        before = audio.read_bytes()
        result = scan_library(self.history, self.root)
        self.assertEqual((result['total'], result['untracked'], result['needs_review']), (1,1,0))
        entry = self.history.entries()[0]
        self.assertEqual((entry['title'], entry['camelot'], entry['needs_review']), ('Song','8A',False))
        self.assertEqual(audio.read_bytes(), before)
        self.history.set_archived([entry['id']], True)
        write_tags(self.history, entry['id'], {'genre':'Techno'})
        scan_library(self.history, self.root)
        updated = self.history.entries()[0]
        self.assertEqual(updated['id'], entry['id'])
        self.assertTrue(updated['archived'])
        self.assertEqual(updated['tag_sources']['genre'], 'manual')
        self.assertEqual(self.history.find_existing(self.root, Track(title='Song', artist='Artist')), audio)

    def test_catalog_and_audio_results_are_proposals_until_selected(self):
        audio = self.audio(title='Song', artist='Artist', genre='Manual genre')
        scan_library(self.history, self.root)
        entry = self.history.entries()[0]
        manager = MetadataTasks(self.history)
        match = Track(title='Song', artist='Artist', bpm=126)
        with patch('music_downloader_core.beatport_catalog_match', return_value=match), patch('library_metadata.analyze_audio', return_value={'bpm':'128','key':'Am'}):
            manager.start(str(self.root), repair=True)
            task = self.wait_task(manager)
        self.assertEqual(task['state'], 'ready')
        fields = task['proposals'][0]['fields']
        self.assertEqual(fields['bpm']['source'], 'catalog:beatport')
        self.assertEqual(fields['key']['source'], 'audio-analysis')
        self.assertNotIn('genre', fields)
        self.assertEqual(read_tags(audio)['bpm'], '')
        # An edit made after the lookup takes precedence over the proposal.
        write_tags(self.history, entry['id'], {'bpm':'130'})
        saved = manager.apply(task['id'], [{'id':entry['id'], 'fields':['bpm','key']}])
        self.assertEqual(saved,1)
        self.assertEqual((read_tags(audio)['bpm'],read_tags(audio)['key']), ('130','Am'))
        self.assertEqual(self.history.entries()[0]['tag_sources']['key'], 'audio-analysis')
        self.assertFalse(self.history.entries()[0]['needs_review'])

    def test_musicbrainz_fallback_and_cancellation(self):
        self.audio(title='Song',artist='Artist')
        manager=MetadataTasks(self.history)
        with patch('music_downloader_core.beatport_catalog_match', return_value=None), patch('library_metadata.musicbrainz_match', return_value={'genre':'House','album':'Album','_url':'https://musicbrainz.org/recording/test'}), patch('library_metadata.analyze_audio', return_value={'bpm':'126','key':'Am'}):
            manager.start(str(self.root),repair=True)
            task=self.wait_task(manager)
        self.assertEqual(task['proposals'][0]['fields']['genre']['source'], 'catalog:musicbrainz')
        self.assertEqual(task['proposals'][0]['fields']['album']['value'], 'Album')
        manager.cancel.set()
        result=scan_library(self.history,self.root,manager.cancel)
        self.assertEqual(result['files'],[])

    def test_inbox_must_stay_inside_root_and_settings_persist(self):
        self.assertEqual(inbox_directory(self.root,{}), self.root/'_inbox')
        self.assertEqual(inbox_directory(self.root,{'inbox_folder':'New/Review'}), self.root/'New'/'Review')
        for value in ('..','../outside','/tmp/outside','.'):
            with self.assertRaises(InputError):
                inbox_directory(self.root,{'inbox_folder':value})
        (self.root/'escape').symlink_to(self.root.parent, target_is_directory=True)
        with self.assertRaises(InputError):
            inbox_directory(self.root,{'inbox_folder':'escape'})
        store=ConfigStore(self.root/'settings.json')
        store.save({'download_dir':str(self.root),'github_repository':'example/repo','inbox_folder':'New/Review'})
        self.assertEqual(store.load()['inbox_folder'],'New/Review')

    def test_supported_containers_roundtrip_key_bpm_and_genre(self):
        import subprocess
        from music_downloader_core import ffmpeg_path
        for suffix in ('mp3','wav','flac','m4a','opus'):
            with self.subTest(format=suffix):
                path=self.root/f'test.{suffix}'
                subprocess.run([ffmpeg_path(),'-v','error','-f','lavfi','-i','sine=frequency=440:duration=1','-y',str(path)],check=True,capture_output=True)
                entry=self.history.record(path,Track(title='Song',artist='Artist'),'existing',suffix,'batch')
                result=write_tags(self.history,entry['id'],{'genre':'House','bpm':'126','key':'8A'})
                self.assertEqual((result['genre'],result['bpm'],result['key'],result['camelot']),('House','126','Am','8A'))
                self.assertEqual(write_tags(self.history,entry['id'],{'genre':''})['genre'],'')

    def test_local_estimate_finds_synthetic_beat_and_minor_key(self):
        import wave
        import numpy as np
        from library_metadata import analyze_audio
        sr=11025
        t=np.arange(sr*20)/sr
        y=sum(np.sin(2*np.pi*f*t) for f in (220,261.6256,329.6276))*.1
        for start in range(0,len(t),sr//2):
            n=min(1000,len(t)-start)
            y[start:start+n]+=.5*np.sin(2*np.pi*100*np.arange(n)/sr)*np.exp(-np.arange(n)/100)
        path=self.root/'pulse.wav'
        with wave.open(str(path),'wb') as out:
            out.setnchannels(1);out.setsampwidth(2);out.setframerate(sr)
            out.writeframes((y*20000).astype('<i2').tobytes())
        result=analyze_audio(path)
        self.assertTrue(115 <= int(result['bpm']) <= 125, result)
        self.assertEqual(result['key'],'Am')

    def test_musicbrainz_retries_transient_failure_before_success(self):
        from unittest.mock import Mock
        from library_metadata import musicbrainz_match
        import requests
        failed = Mock(status_code=503, headers={})
        failed.raise_for_status.side_effect = requests.HTTPError(response=failed)
        success = Mock(status_code=200, headers={})
        success.json.return_value = {'recordings':[]}
        cancel = Mock()
        cancel.is_set.return_value = False
        cancel.wait.return_value = False
        with patch('requests.get', side_effect=[failed, success]) as get:
            self.assertEqual(musicbrainz_match({'title':'Song','artist':'Artist'},cancel), {})
            self.assertEqual(get.call_count, 2)
            cancel.wait.assert_called_once_with(2)

    def test_musicbrainz_outage_warns_once_and_keeps_local_analysis_running(self):
        from unittest.mock import Mock
        import requests
        for i in range(4):
            self.audio(f'song-{i}.mp3',title=f'Song {i}',artist='Artist')
        manager = MetadataTasks(self.history)
        failed = Mock(status_code=503, headers={})
        failed.raise_for_status.side_effect = requests.HTTPError(response=failed)
        with patch('requests.get', return_value=failed) as get, patch.object(manager.cancel,'wait',return_value=False), patch('music_downloader_core.beatport_catalog_match',return_value=None), patch('library_metadata.analyze_audio',return_value={'bpm':'126','key':'Am'}) as analyze:
            manager.start(str(self.root),repair=True)
            task=self.wait_task(manager)
        self.assertEqual(task['state'],'ready')
        self.assertEqual(get.call_count,3)
        self.assertEqual(analyze.call_count,4)
        self.assertEqual(len(task['warnings']),1)
        self.assertEqual(task['errors'],[])
        self.assertEqual(len(task['proposals']),4)

    def test_musicbrainz_retry_after_and_cancellation(self):
        from unittest.mock import Mock
        from library_metadata import musicbrainz_match, MusicBrainzUnavailable
        import requests
        failed=Mock(status_code=429,headers={'Retry-After':'10'})
        failed.raise_for_status.side_effect=requests.HTTPError(response=failed)
        cancel=Mock()
        cancel.is_set.return_value=False
        cancel.wait.return_value=True
        with patch('requests.get',return_value=failed) as get:
            self.assertEqual(musicbrainz_match({'title':'Song','artist':'Artist'},cancel),{})
            get.assert_called_once()
            cancel.wait.assert_called_once_with(10)
        failed.headers={'Retry-After':'120'}
        with patch('requests.get',return_value=failed) as get:
            with self.assertRaises(MusicBrainzUnavailable):
                musicbrainz_match({'title':'Song','artist':'Artist'},cancel)
            get.assert_called_once()

    def test_missing_embedded_names_are_proposed_from_library_index(self):
        path=self.audio(genre='House',bpm='126',key='Am')
        entry=self.history.record(path,Track(title='Known song',artist='Known artist'),'text','mp3','batch')
        manager=MetadataTasks(self.history)
        with patch('music_downloader_core.beatport_catalog_match',return_value=None), patch('library_metadata.analyze_audio') as analyze:
            manager.start(str(self.root),repair=True)
            task=self.wait_task(manager)
        fields=task['proposals'][0]['fields']
        self.assertEqual(fields['title']['value'],'Known song')
        self.assertEqual(fields['artist']['source'],'library-index')
        self.assertEqual(read_tags(path)['title'],'')
        analyze.assert_not_called()
        manager.apply(task['id'],[{'id':entry['id'],'fields':['title','artist']}])
        self.assertEqual(read_tags(path)['title'],'Known song')
        self.assertFalse(self.history.entries()[0]['needs_review'])

    def test_genre_only_gap_reports_no_catalog_suggestion_without_analyzing_audio(self):
        self.audio(title='Song',artist='Artist',bpm='126',key='Am')
        manager=MetadataTasks(self.history)
        with patch('music_downloader_core.beatport_catalog_match',return_value=None), patch('library_metadata.musicbrainz_match',return_value={}), patch('library_metadata.analyze_audio') as analyze:
            manager.start(str(self.root),repair=True)
            task=self.wait_task(manager)
        self.assertEqual(task['proposals'],[])
        self.assertEqual(task['unresolved'][0]['fields'],['genre'])
        analyze.assert_not_called()

    def test_generic_music_can_be_replaced_but_new_useful_edit_is_protected(self):
        path=self.audio(title='Song',artist='Artist',genre='-Music-',bpm='126',key='Am')
        scan_library(self.history,self.root)
        entry=self.history.entries()[0]
        self.assertIn('genre',entry['missing_fields'])
        manager=MetadataTasks(self.history)
        with patch('music_downloader_core.beatport_catalog_match',return_value=None), patch('genre_sources.apple_match',return_value={'genre':'House','_url':'https://music.apple.com/test'}):
            manager.start(str(self.root),repair=True)
            task=self.wait_task(manager)
        suggestion=task['proposals'][0]['fields']['genre']
        self.assertEqual((suggestion['source'],suggestion['previous']),('catalog:apple','-Music-'))
        self.assertEqual(read_tags(path)['genre'],'-Music-')
        manager.apply(task['id'],[{'id':entry['id'],'fields':['genre']}])
        self.assertEqual(read_tags(path)['genre'],'House')
        self.assertFalse(self.history.entries()[0]['needs_review'])
        write_tags(self.history,entry['id'],{'genre':'Techno'})
        # Reusing an older proposal must never overwrite a meaningful manual genre.
        manager.task['proposals']=[{'id':entry['id'],'fields':{'genre':suggestion}}]
        self.assertEqual(manager.apply(task['id'],[{'id':entry['id'],'fields':['genre']}]),0)
        self.assertEqual(read_tags(path)['genre'],'Techno')

    def test_filename_genre_hint_is_reviewable_when_catalogs_have_no_match(self):
        path=self.audio(title='Song [Visualizer]',artist='[Chillout Breaks] Cass (UK)',genre='Music',bpm='126',key='Am')
        manager=MetadataTasks(self.history)
        with patch('music_downloader_core.beatport_catalog_match',return_value=None) as beatport, patch('library_metadata.musicbrainz_match',return_value={}):
            manager.start(str(self.root),repair=True)
            task=self.wait_task(manager)
        self.assertEqual(beatport.call_args.args[0].artist,'Cass (UK)')
        self.assertEqual(beatport.call_args.args[0].title,'Song')
        self.assertEqual(task['proposals'][0]['fields']['genre']['source'],'filename-hint')
        self.assertEqual(read_tags(path)['artist'],'[Chillout Breaks] Cass (UK)')

    def test_rescan_relinks_moved_file_and_merges_duplicate_index_entry(self):
        original=self.audio('old/Artist - Song.mp3',title='Song',artist='Artist',genre='House',bpm='126',key='Am')
        entry=self.history.record(original,Track(title='Song',artist='Artist'),'text','mp3','batch')
        scan_library(self.history,self.root)
        self.history.set_archived([entry['id']],True)
        moved=self.root/'new'/'Artist - Song.mp3'
        moved.parent.mkdir()
        original.rename(moved)
        self.history.record(moved,Track(title='Song',artist='Artist'),'existing','mp3','scan')
        result=scan_library(self.history,self.root)
        self.assertEqual(result['relinked'],1)
        entries=self.history.entries()
        self.assertEqual(len(entries),1)
        self.assertEqual(entries[0]['id'],entry['id'])
        self.assertTrue(entries[0]['archived'])
        self.assertEqual(self.history.resolve_media(entry['id']),moved)

    def test_ambiguous_moves_require_explicit_relink(self):
        from library_metadata import relink_entry
        old=self.audio('old/song.mp3',title='Song',artist='Artist')
        entry=self.history.record(old,Track(title='Song',artist='Artist'),'text','mp3','batch')
        old.unlink()
        first=self.audio('first/song.mp3',title='Song',artist='Artist')
        self.audio('second/song.mp3',title='Song',artist='Artist')
        self.assertEqual(scan_library(self.history,self.root)['relinked'],0)
        self.assertFalse(next(e for e in self.history.entries() if e['id']==entry['id'])['available'])
        relink_entry(self.history,entry['id'],str(first))
        self.assertEqual(self.history.resolve_media(entry['id']),first)
        with self.assertRaises(InputError):
            relink_entry(self.history,entry['id'],str(self.root/'not-present.mp3'))
