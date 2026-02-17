import zlib
import logging
from urllib.parse import quote_plus

import requests

import database

logger = logging.getLogger(__name__)

SONGSTERR_BASE = "https://www.songsterr.com"
TAB_CDN_DOMAINS = ["d3rrfvx08uyjp1", "dodkcbujl0ebx", "dj1usja78sinh"]
CHORDPRO_CDN = "chordpro1.songsterr.com"

REQUEST_TIMEOUT = 10


def _classify_instrument(instrument_id, instrument_name=""):
    """Classify an instrumentId into guitar/bass/drums/other."""
    # Check by name first as a reliable fallback
    name_lower = instrument_name.lower()
    if "drum" in name_lower or "percussion" in name_lower:
        return "drums"
    if "bass" in name_lower:
        return "bass"
    if "guitar" in name_lower:
        return "guitar"

    # Known instrument IDs
    if instrument_id in range(25, 31) or instrument_id in range(0, 8):
        return "guitar"
    if instrument_id in (33, 34):
        return "bass"
    if instrument_id in (1024, 10) or instrument_id in range(112, 120):
        return "drums"
    if instrument_id == 71:
        return "vocals"
    return "other"


def _parse_tracks(tracks):
    """Parse track list, classifying each by instrument type."""
    parsed = []
    for i, track in enumerate(tracks):
        inst_id = track.get("instrumentId", -1)
        category = _classify_instrument(inst_id, track.get("instrument", ""))
        parsed.append({
            "partId": track.get("partId", i),
            "name": track.get("name", ""),
            "instrument": track.get("instrument", ""),
            "instrument_category": category,
            "views": track.get("views", 0),
            "difficulty": track.get("difficulty"),
            "tuning": track.get("tuning"),
            "hash": track.get("hash", ""),
        })
    return parsed


def search_songs(pattern, limit=5):
    """Search Songsterr for songs matching a pattern."""
    try:
        resp = requests.get(
            f"{SONGSTERR_BASE}/api/search",
            params={"pattern": pattern},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as e:
        logger.error(f"Search failed: {e}")
        return []

    records = data.get("records", []) if isinstance(data, dict) else data
    results = []
    for song in records[:limit]:
        song_id = song.get("songId")
        title = song.get("title", "Unknown")
        artist = song.get("artist", "Unknown")
        tracks = _parse_tracks(song.get("tracks", []))

        # Determine available instrument categories
        categories = set()
        for t in tracks:
            if t["instrument_category"] in ("guitar", "bass", "drums"):
                categories.add(t["instrument_category"])

        result = {
            "song_id": song_id,
            "title": title,
            "artist": artist,
            "artist_id": song.get("artistId"),
            "instruments": sorted(categories) if categories else ["guitar"],
            "tracks": tracks,
        }
        results.append(result)

        # Cache the result
        database.cache_song(song_id, title, artist, result["instruments"], tracks)

    return results


def get_song_meta(song_id):
    """Get song metadata including revisionId."""
    # Check cache first
    cached = database.get_cached_song(song_id)
    if cached and cached.get("revision_id"):
        return cached

    try:
        resp = requests.get(
            f"{SONGSTERR_BASE}/api/meta/{song_id}",
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as e:
        logger.error(f"Meta fetch failed for {song_id}: {e}")
        return cached  # Return cache even without revision

    revision_id = data.get("revisionId")
    title = data.get("title", "Unknown")
    artist = data.get("artist", "Unknown")
    tracks = _parse_tracks(data.get("tracks", []))
    chordpro_hash = None

    # Get chords info for chordpro hash
    try:
        chords_resp = requests.get(
            f"{SONGSTERR_BASE}/api/chords/{song_id}",
            timeout=REQUEST_TIMEOUT,
        )
        if chords_resp.status_code == 200:
            chords_data = chords_resp.json()
            chordpro_hash = chords_data.get("chordpro")
    except (requests.RequestException, ValueError):
        pass

    categories = set()
    for t in tracks:
        if t["instrument_category"] in ("guitar", "bass", "drums"):
            categories.add(t["instrument_category"])

    result = {
        "song_id": song_id,
        "title": title,
        "artist": artist,
        "artist_id": data.get("artistId"),
        "revision_id": revision_id,
        "instruments": sorted(categories) if categories else ["guitar"],
        "tracks": tracks,
        "chordpro_hash": chordpro_hash,
        "chords_revision_id": song_id,  # Usually same as songId
    }

    database.cache_song(
        song_id, title, artist, result["instruments"], tracks,
        revision_id=revision_id, chordpro_hash=chordpro_hash,
    )

    return result


def get_tab_data(revision_id, part_id, attempt=0):
    """Fetch full tab JSON from CloudFront CDN."""
    domain = TAB_CDN_DOMAINS[attempt % len(TAB_CDN_DOMAINS)]
    url = f"https://{domain}.cloudfront.net/part/{revision_id}/{part_id}"

    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        return resp.json()
    except (requests.RequestException, ValueError) as e:
        logger.error(f"Tab data fetch failed: {e}")
        # Try next CDN domain
        if attempt < len(TAB_CDN_DOMAINS) - 1:
            return get_tab_data(revision_id, part_id, attempt + 1)
        return None


def get_chordpro(song_id, chords_revision_id, chordpro_hash):
    """Fetch ChordPro chord chart content."""
    url = f"https://{CHORDPRO_CDN}/{song_id}/{chords_revision_id}/{chordpro_hash}.chordpro"

    try:
        resp = requests.get(url, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        # Content is gzip compressed
        return zlib.decompress(resp.content, 16 + zlib.MAX_WBITS).decode("utf-8")
    except (requests.RequestException, zlib.error, UnicodeDecodeError) as e:
        logger.error(f"ChordPro fetch failed: {e}")
        return None


def find_best_track(tracks, instrument_category):
    """Find the best track for a given instrument category (most views)."""
    matching = [t for t in tracks if t["instrument_category"] == instrument_category]
    if not matching:
        return None
    return max(matching, key=lambda t: t.get("views", 0))


def build_songsterr_url(song_id, title="", artist=""):
    """Build a Songsterr web URL for a song."""
    slug = f"{artist}-{title}".lower().strip()
    slug = slug.replace(" ", "-").replace("'", "")
    return f"{SONGSTERR_BASE}/a/wsa/{quote_plus(slug)}-tab-s{song_id}"
