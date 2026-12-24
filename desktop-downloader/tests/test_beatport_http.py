"""Public shared playlists use the browser-compatible transport."""
import json
import unittest
from unittest.mock import Mock, patch
import requests

from music_downloader_core import beatport_tracks, beatport_catalog_match, InputError, Track


class BeatportHttpTests(unittest.TestCase):
    def setUp(self):
        self.url='https://www.beatport.com/playlists/share/11843098'
        node={'id':31133399,'name':'Rinse & Repeat','mix_name':'Again','artists':[{'name':'Riton'},{'name':'Kolter'}], 'genre':{'name':'Deep House'},'bpm':132,'key':{'name':'Db Minor'}}
        self.page='<script id="__NEXT_DATA__" type="application/json">'+json.dumps({'props':{'pageProps':{'tracks':[node]}}})+'</script>'

    def response(self,status=200,text=None):
        return Mock(status_code=status,text=self.page if text is None else text,headers={})

    def test_shared_playlist_succeeds_when_plain_http_is_blocked(self):
        blocked=self.response(403,'<title>Just a moment...</title>')
        blocked.raise_for_status.side_effect=requests.HTTPError(response=blocked)
        with patch('requests.get',return_value=blocked),patch('curl_cffi.requests.get',return_value=self.response()) as get:
            tracks=beatport_tracks(self.url)
        self.assertEqual(len(tracks),1)
        self.assertEqual((tracks[0].title,tracks[0].genre,tracks[0].bpm),('Rinse & Repeat (Again)','Deep House',132))
        self.assertEqual(get.call_args.kwargs['impersonate'],'chrome')
        self.assertNotIn('cookies',get.call_args.kwargs)

    def test_remaining_challenge_has_an_actionable_error(self):
        for status in (200,403):
            with self.subTest(status=status),patch('curl_cffi.requests.get',return_value=self.response(status,'<title>Just a moment...</title>')):
                with self.assertRaisesRegex(InputError,'browser check'):
                    beatport_tracks(self.url)

    def test_status_errors_are_distinct(self):
        for status, message in ((404,'not found'),(429,'Too many'),(503,'unavailable')):
            with self.subTest(status=status),patch('curl_cffi.requests.get',return_value=self.response(status,'')):
                with self.assertRaisesRegex(InputError,message):
                    beatport_tracks(self.url)

    def test_catalog_search_uses_same_transport(self):
        with patch('curl_cffi.requests.get',return_value=self.response()) as get:
            match=beatport_catalog_match(Track(title='Rinse & Repeat (Again)',artist='Riton, Kolter'))
        self.assertIsNotNone(match)
        self.assertEqual(match.genre,'Deep House')
        self.assertEqual(get.call_args.kwargs['impersonate'],'chrome')
