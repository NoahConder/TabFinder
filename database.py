import sqlite3
import json
import time


DB_PATH = "songster.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS search_cache (
            song_id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            artist TEXT NOT NULL,
            instruments TEXT,
            tracks TEXT,
            revision_id INTEGER,
            chordpro_hash TEXT,
            cached_at REAL
        );

        CREATE TABLE IF NOT EXISTS user_preferences (
            phone TEXT PRIMARY KEY,
            preferred_instrument TEXT,
            genres TEXT,
            skill_level TEXT,
            updated_at REAL
        );

        CREATE TABLE IF NOT EXISTS request_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            song_id INTEGER,
            query TEXT,
            instrument TEXT,
            timestamp REAL
        );

        CREATE TABLE IF NOT EXISTS call_summaries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            phone TEXT,
            summary TEXT,
            songs_found TEXT,
            last_search TEXT,
            preferences TEXT,
            timestamp REAL
        );
    """)
    conn.commit()
    conn.close()


# --- Search Cache ---

def cache_song(song_id, title, artist, instruments, tracks,
               revision_id=None, chordpro_hash=None):
    conn = get_connection()
    conn.execute(
        """INSERT OR REPLACE INTO search_cache
           (song_id, title, artist, instruments, tracks, revision_id, chordpro_hash, cached_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            song_id, title, artist,
            json.dumps(instruments),
            json.dumps(tracks),
            revision_id,
            chordpro_hash,
            time.time(),
        )
    )
    conn.commit()
    conn.close()


def get_cached_song(song_id):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM search_cache WHERE song_id = ?", (song_id,)
    ).fetchone()
    conn.close()
    if row:
        result = dict(row)
        result["instruments"] = json.loads(result["instruments"]) if result["instruments"] else []
        result["tracks"] = json.loads(result["tracks"]) if result["tracks"] else []
        return result
    return None


# --- User Preferences ---

def get_user_preferences(phone):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM user_preferences WHERE phone = ?", (phone,)
    ).fetchone()
    conn.close()
    if row:
        result = dict(row)
        result["genres"] = json.loads(result["genres"]) if result["genres"] else []
        return result
    return None


def save_user_preferences(phone, preferred_instrument=None, genres=None, skill_level=None):
    conn = get_connection()
    existing = get_user_preferences(phone)
    if existing:
        conn.execute(
            """UPDATE user_preferences
               SET preferred_instrument = COALESCE(?, preferred_instrument),
                   genres = COALESCE(?, genres),
                   skill_level = COALESCE(?, skill_level),
                   updated_at = ?
               WHERE phone = ?""",
            (
                preferred_instrument,
                json.dumps(genres) if genres else None,
                skill_level,
                time.time(),
                phone,
            )
        )
    else:
        conn.execute(
            """INSERT INTO user_preferences
               (phone, preferred_instrument, genres, skill_level, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            (
                phone,
                preferred_instrument,
                json.dumps(genres) if genres else "[]",
                skill_level,
                time.time(),
            )
        )
    conn.commit()
    conn.close()


# --- Request Log ---

def log_request(phone, song_id, query, instrument):
    conn = get_connection()
    conn.execute(
        "INSERT INTO request_log (phone, song_id, query, instrument, timestamp) VALUES (?, ?, ?, ?, ?)",
        (phone, song_id, query, instrument, time.time())
    )
    conn.commit()
    conn.close()


# --- Call Summaries ---

def save_call_summary(phone, summary, songs_found=None, last_search=None, preferences=None):
    conn = get_connection()
    conn.execute(
        """INSERT INTO call_summaries
           (phone, summary, songs_found, last_search, preferences, timestamp)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            phone,
            summary,
            json.dumps(songs_found) if songs_found else None,
            last_search,
            json.dumps(preferences) if preferences else None,
            time.time(),
        )
    )
    conn.commit()
    conn.close()


# Initialize on import
init_db()
