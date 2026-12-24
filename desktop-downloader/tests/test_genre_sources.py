"""Useful genres and version-safe catalog matching."""
import unittest
from unittest.mock import Mock, patch
from genre_sources import useful_genre, clean_lookup_name, same_recording, apple_match, lastfm_match, filename_genre_hint


class GenreSourceTests(unittest.TestCase):
    def test_generic_labels_are_not_genres(self):
        for value in ('Music', ' music ', '-MUSIC-', '(Music)', 'Unknown', 'N/A', '', None):
            self.assertFalse(useful_genre(value), value)
        for value in ('House', 'Electronic', 'Dance', 'World Music', 'Techno'):
            self.assertTrue(useful_genre(value), value)

    def test_clean_search_names_keep_remixes(self):
        self.assertEqual(clean_lookup_name('[Chillout Breaks] Cass (UK)'), 'Cass (UK)')
        self.assertEqual(clean_lookup_name('Spring Girl (Vintage Culture Remix) [Visualizer]'), 'Spring Girl (Vintage Culture Remix)')
        self.assertEqual(clean_lookup_name('Spring Girl (Official Full Stream)'), 'Spring Girl')
        wanted={'title':'Spring Girl (Vintage Culture Remix) [Visualizer]', 'artist':'Adam Ten & Maori', 'duration_ms':200000}
        self.assertTrue(same_recording(wanted,'Spring Girl (Vintage Culture Remix)','Adam Ten, Maori',202000))
        self.assertFalse(same_recording(wanted,'Spring Girl','Adam Ten & Maori',200000))
        self.assertFalse(same_recording(wanted,'Spring Girl (Vintage Culture Remix)','Other artist',200000))
        self.assertFalse(same_recording(wanted,'Spring Girl (Vintage Culture Remix)','Adam Ten & Maori',260000))
        self.assertEqual(filename_genre_hint({'artist':'[Chillout Breaks] Cass (UK)'}),'Chillout Breaks')
        self.assertEqual(filename_genre_hint({'artist':'[Official] Artist'}),'')

    def test_apple_ignores_music_and_wrong_versions(self):
        row={'trackName':'Song (Remix)', 'artistName':'Artist', 'primaryGenreName':'House', 'trackTimeMillis':200000}
        response=Mock()
        response.json.return_value={'results':[{**row,'primaryGenreName':'Music'},{**row,'trackName':'Song'},row]}
        with patch('requests.get',return_value=response) as get:
            self.assertEqual(apple_match({'title':'Song (Remix)','artist':'Artist','duration_ms':200000})['genre'],'House')
            self.assertEqual(get.call_args.kwargs['params']['entity'],'song')

    def test_lastfm_filters_non_genre_tags_and_keeps_key_out_of_url(self):
        response=Mock()
        response.json.return_value={'toptags':{'tag':[{'name':'music','count':100},{'name':'favorites','count':99},{'name':'seen live','count':98},{'name':'deep house','count':90}]}}
        with patch('requests.post',return_value=response) as post:
            result=lastfm_match({'title':'Song','artist':'Artist'},'test-key')
            self.assertEqual(result['genre'],'Deep House')
            self.assertNotIn('test-key',post.call_args.args[0])
            self.assertEqual(post.call_args.kwargs['data']['api_key'],'test-key')

    def test_default_mix_suffix_needs_matching_duration(self):
        wanted={'title':'Got Me Crazy','artist':'Adam Ten, Volkoder','duration_ms':303384}
        self.assertTrue(same_recording(wanted,'Got Me Crazy (Extended Mix)','Adam Ten & Volkoder',303347))
        self.assertFalse(same_recording({**wanted,'duration_ms':0},'Got Me Crazy (Extended Mix)','Adam Ten & Volkoder',303347))
        self.assertFalse(same_recording(wanted,'Got Me Crazy (Different Artist Remix)','Adam Ten & Volkoder',303347))
