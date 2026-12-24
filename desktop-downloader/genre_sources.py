"""Genre quality rules and conservative catalog matching for metadata repair."""
import re
import unicodedata


GENERIC_GENRES = {'', 'music', 'audio', 'unknown', 'unknown genre', 'other', 'others', 'misc', 'miscellaneous', 'unclassified', 'unspecified', 'undefined', 'none', 'null', 'n a', 'na', 'genre'}
# Restrict social/filename tags to recognizable genres, rather than arbitrary moods or user labels.
GENRE_TAGS = set('''ambient|chillout|chillout breaks|downtempo|electronica|electronic|dance|house|deep house|progressive house|melodic house|melodic house and techno|tech house|afro house|organic house|acid house|funky house|disco house|electro house|soulful house|future house|bass house|microhouse|minimal house|techno|minimal techno|melodic techno|dub techno|acid techno|detroit techno|hard techno|trance|progressive trance|psytrance|goa trance|breaks|breakbeat|big beat|drum and bass|drum n bass|dnb|jungle|dubstep|garage|uk garage|uk bass|bass|electro|disco|nu disco|indie dance|italo disco|synthpop|synth pop|new wave|pop|indie pop|rock|indie rock|alternative rock|alternative|punk|post punk|metal|heavy metal|hip hop|rap|rnb|r and b|soul|funk|jazz|blues|reggae|dub|reggaeton|latin|afrobeat|afrobeats|classical|folk|country|world|experimental|idm|trip hop|salsa|bossa nova|hardstyle|hardcore|edm|dance pop|electropop|singer songwriter'''.split('|'))


def text_key(value):
    value = unicodedata.normalize('NFKD', str(value or '')).casefold()
    value = ''.join(c for c in value if not unicodedata.combining(c))
    value = value.replace('&', ' and ')
    return re.sub(r'[^\w]+', ' ', value).strip()


def useful_genre(value):
    return text_key(value) not in GENERIC_GENRES


def field_missing(key, value):
    return not useful_genre(value) if key == 'genre' else not str(value or '').strip()


def recognized_genre(value):
    key = text_key(value)
    if key.endswith(' music'):
        key = key[:-6]
    return key if key in GENRE_TAGS else ''


def filename_genre_hint(entry):
    for text in (entry.get('artist',''), entry.get('title','')):
        match = re.match(r'^\s*\[([^\]]+)\]', text)
        if match and recognized_genre(match[1]):
            return match[1].strip()
    return ''


_VERSION = re.compile(r'\b(remix|mix|edit|version|dub|vip|extended|instrumental|acoustic|live|remaster(?:ed)?)\b', re.I)
_PROMO = re.compile(r'\b(official|visuali[sz]er|video|audio|full stream|lyrics?|hd|hq|4k)\b', re.I)


def clean_lookup_name(value):
    """Remove upload decoration only in search names; preserve remix identity."""
    value = str(value or '').strip()
    value = re.sub(r'^\s*\[([^\]]+)\]\s*', lambda m: '' if recognized_genre(m[1]) else m[0], value)
    def bracket(match):
        body = match.group(1)
        if _VERSION.search(body):
            # Strip marketing text attached to a version, retaining the version itself.
            body = re.sub(r'\s*[|·]\s*(?:official\s+)?(?:visuali[sz]er|video|audio).*$', '', body, flags=re.I)
            return '(' + body + ')'
        return '' if _PROMO.search(body) or match.group(0).startswith('[') else match.group(0)
    value = re.sub(r'[\[(]([^\])]+)[\])]', bracket, value)
    return re.sub(r'\s+', ' ', value).strip(' -_')


def lookup_entry(entry):
    return {**entry, 'artist': clean_lookup_name(entry.get('artist','')), 'title': clean_lookup_name(entry.get('title',''))}


def artist_key(value):
    parts = re.split(r'\s*(?:,|&|\band\b|\bfeat\.?|\bfeaturing\b|\bvs\.?\b)\s*', str(value or ''), flags=re.I)
    return sorted(text_key(p) for p in parts if text_key(p))


def same_recording(wanted, title, artist, duration_ms=0):
    wanted_title = clean_lookup_name(wanted.get('title',''))
    found_title = clean_lookup_name(title)
    titles_match = text_key(found_title) == text_key(wanted_title)
    duration_match = bool(wanted.get('duration_ms') and duration_ms
                          and abs(wanted['duration_ms'] - duration_ms) <= 5000)
    if not titles_match and duration_match:
        # Catalogs often append Extended/Original Mix to an otherwise unnamed
        # version. Accept only with corroborating duration; never remove remix names.
        default_mix = r'\s*[([](?:original|extended)(?:\s+(?:mix|version))?[)\]]\s*$'
        titles_match = text_key(re.sub(default_mix, '', found_title, flags=re.I)) == text_key(re.sub(default_mix, '', wanted_title, flags=re.I))
    return (bool(wanted.get('artist')) and bool(wanted_title) and titles_match
            and artist_key(clean_lookup_name(artist)) == artist_key(clean_lookup_name(wanted['artist']))
            and (not wanted.get('duration_ms') or not duration_ms or duration_match))


class GenreSourceUnavailable(Exception):
    pass


def apple_match(entry):
    import requests
    if not entry.get('artist') or not entry.get('title'):
        return {}
    try:
        response = requests.get('https://itunes.apple.com/search',
            params={'term': f"{entry['artist']} {entry['title']}", 'entity':'song', 'media':'music', 'country':'US', 'limit':25}, timeout=12)
        response.raise_for_status()
        rows = response.json().get('results', [])
    except (requests.RequestException, ValueError) as error:
        raise GenreSourceUnavailable('Apple search is unavailable. Skipping its remaining lookups for this task.') from error
    for row in rows:
        genre = row.get('primaryGenreName','')
        if useful_genre(genre) and same_recording(entry, row.get('trackName',''), row.get('artistName',''), row.get('trackTimeMillis',0)):
            return {'genre':genre, '_url':row.get('trackViewUrl','')}
    return {}


def lastfm_match(entry, api_key):
    import requests
    if not api_key or not entry.get('artist') or not entry.get('title'):
        return {}
    try:
        # Keep the key out of request URLs and exception messages.
        response = requests.post('https://ws.audioscrobbler.com/2.0/', data={
            'method':'track.getTopTags', 'artist':entry['artist'], 'track':entry['title'],
            'api_key':api_key, 'format':'json', 'autocorrect':'0'}, timeout=12)
        response.raise_for_status()
        data = response.json()
        if data.get('error'):
            raise GenreSourceUnavailable('Last.fm lookup is unavailable. Check the API key or try again later.')
    except (requests.RequestException, ValueError) as error:
        raise GenreSourceUnavailable('Last.fm lookup is unavailable. Skipping its remaining lookups for this task.') from error
    tags = data.get('toptags',{}).get('tag',[])
    if isinstance(tags,dict):
        tags = [tags]
    for tag in sorted(tags, key=lambda t: float(t.get('count') or 0), reverse=True):
        genre = recognized_genre(tag.get('name',''))
        if genre:
            return {'genre':genre.title(), '_url':tag.get('url','')}
    return {}
