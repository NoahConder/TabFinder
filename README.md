# TabFinder - AI-Powered Tab Assistant

A voice and SMS-powered AI agent built with the [SignalWire Agents SDK](https://github.com/signalwire/signalwire-agents) that helps musicians find guitar, bass, and drum tabs. Call or text a phone number, ask for any song, and TabFinder searches [Songsterr](https://www.songsterr.com), fetches the actual tablature data, renders it as an image, and delivers it via SMS.

## Features

- **Voice + SMS** - Works via phone calls (conversational AI) and text messages
- **Real Tab Data** - Fetches actual note-by-note tablature from Songsterr (frets, strings, beats, measures)
- **Three Instruments** - Guitar, bass, and drums tabs
- **Tab Image Rendering** - Renders tablature notation as clean images using Pillow
- **Smart Search** - Searches Songsterr's catalog and presents multiple results
- **Music Discovery** - Helps users find new songs based on genre, skill level, and favorite artists
- **Returning User Memory** - Remembers preferred instrument, genres, and skill level across calls
- **Conversational State Machine** - Guided conversation flow from greeting through delivery

## How It Works

```
User calls/texts ──> SignalWire ──> TabFinder Agent
                                        │
                                        ├── Search Songsterr API
                                        ├── Fetch tab data from CDN
                                        ├── Render tab image (Pillow)
                                        └── Send SMS with link + image
```

### Conversation Flow

```
greeting ──> search_song ──> send_tab ──> wrap_up
         └── discover_music ──────────┘
```

1. **Greeting** - Welcome the user, ask what they're looking for
2. **Search Song** - User names a song/artist, agent searches Songsterr and presents results
3. **Discover Music** - Or the user asks for recommendations by genre/skill/taste
4. **Send Tab** - User picks a song and instrument, agent fetches tab data, renders it, and sends via SMS
5. **Wrap Up** - Ask if they need anything else

### Example Interaction (Voice)

> **Agent:** Hey! Welcome to TabFinder. Are you looking for a specific song tab, or want help discovering something new to learn?
>
> **User:** I want to learn Enter Sandman by Metallica
>
> **Agent:** Great choice! I found a few versions. The main one is "Enter Sandman" by Metallica with guitar, bass, and drums tabs available. Which instrument do you play?
>
> **User:** Guitar
>
> **Agent:** Sending you the guitar tab for Enter Sandman now - check your texts! It's 174 measures of Kirk Hammett's lead guitar part. Want to look up anything else?

The user receives an SMS with the Songsterr link and tab details.

## Architecture

### Project Structure

```
songster-sw-ai/
  agent.py              # Main agent class, SWAIG tools, state machine
  config.py             # Environment variable loader
  database.py           # SQLite persistence (WAL mode)
  songsterr_client.py   # Songsterr API client
  tab_renderer.py       # Pillow-based tab image renderer
  requirements.txt      # Python dependencies
  .env.example          # Environment variable template
  web/
    index.html          # Status dashboard
```

### Components

#### `agent.py` - SignalWire AI Agent

The core of the application. Subclasses `AgentBase` from the SignalWire Agents SDK to create a conversational AI agent with:

- **5-context state machine** controlling conversation flow
- **3 SWAIG tools** the AI can invoke during conversation
- **Dynamic per-call configuration** that personalizes the experience for returning users
- **Speech hints** for music terminology, band names, and instrument names

**SWAIG Tools:**

| Tool | Parameters | Description |
|------|-----------|-------------|
| `search_tabs` | `query`, `limit` | Searches Songsterr for songs. Uses `limit=1` for specific songs, `limit=3` for artist/band searches |
| `send_tab` | `instrument`, `song_index` | Fetches tab data, renders image, sends SMS with link and tab details |
| `save_preferences` | `preferred_instrument`, `genres`, `skill_level` | Persists user preferences to SQLite for future calls |

#### `songsterr_client.py` - Songsterr API Client

Interfaces with Songsterr's internal (undocumented) API endpoints:

| Endpoint | Purpose |
|----------|---------|
| `GET /api/search?pattern={query}` | Search songs by title/artist/keywords |
| `GET /api/meta/{songId}` | Get song metadata including `revisionId` and track list |
| `GET /api/chords/{songId}` | Get ChordPro chord chart reference |
| CloudFront CDN `/part/{revisionId}/{partId}` | Fetch complete tab JSON (note-by-note data) |

The tab JSON contains every note in the song:

```json
{
  "name": "Kirk Hammett | Lead Guitar",
  "strings": 6,
  "tuning": [64, 59, 55, 50, 45, 40],
  "measures": [
    {
      "voices": [{
        "beats": [{
          "notes": [{"fret": 0, "string": 5}],
          "duration": [1, 8],
          "velocity": "f"
        }]
      }]
    }
  ]
}
```

Features:
- Automatic instrument classification (guitar/bass/drums) by instrument ID and name
- Smart track selection (picks highest-view track per instrument)
- SQLite caching of search results and metadata
- CDN failover across 3 CloudFront domains
- ChordPro chord chart fetching with gzip decompression

#### `tab_renderer.py` - Tab Image Renderer

Converts Songsterr's tab JSON into clean tablature images using Pillow:

- Dark background with green/white text for readability
- Actual fret numbers on string lines (not placeholder text)
- Skips leading rest/empty measures to show where the music starts
- Displays song title, artist, track name, measure count
- Includes Songsterr URL for full interactive tab
- Supports guitar (6-string), bass (4-string), and drums

#### `database.py` - SQLite Persistence

Three tables with WAL mode for concurrent access:

| Table | Purpose |
|-------|---------|
| `search_cache` | Caches Songsterr API responses (song metadata, tracks, revision IDs) |
| `user_preferences` | Stores returning user preferences keyed by phone number |
| `request_log` | Logs every tab request for analytics |
| `call_summaries` | Stores AI-generated call summaries (post-prompt and tool-generated) |

#### `config.py` - Configuration

Loads all configuration from environment variables via `python-dotenv`.

## Setup

### Prerequisites

- Python 3.10+
- A [SignalWire](https://signalwire.com) account with:
  - A project ID and API token
  - A phone number capable of voice and SMS
- A publicly accessible URL (use [ngrok](https://ngrok.com) for local development)

### Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/songster-sw-ai.git
cd songster-sw-ai

# Create virtual environment
python -m venv .venv
source .venv/bin/activate        # Linux/Mac
# .venv\Scripts\activate         # Windows

# Install dependencies
pip install -r requirements.txt
```

### Configuration

```bash
# Copy the example env file
cp .env.example .env
```

Edit `.env` with your credentials:

```env
# SignalWire Credentials (required)
SIGNALWIRE_PROJECT_ID=your-project-id
SIGNALWIRE_TOKEN=your-token
SIGNALWIRE_SPACE=your-space.signalwire.com
SIGNALWIRE_PHONE_NUMBER=+1234567890

# SWML Basic Auth (for webhook security)
SWML_BASIC_AUTH_USER=admin
SWML_BASIC_AUTH_PASSWORD=your-secure-password

# AI Model Config (optional)
AI_MODEL=gpt-4o-mini
AI_TEMPERATURE=0.7
AI_TOP_P=0.9

# Server (optional)
HOST=0.0.0.0
PORT=3000
```

### Running

```bash
python agent.py
```

The agent starts on port 3000. You'll see:

```
INFO  TabFinder agent starting...
INFO  service_initializing (service=TabFinder, route=/tabfinder, host=0.0.0.0, port=3000)
```

### Connecting to SignalWire

1. **Expose your local server** (for development):
   ```bash
   ngrok http 3000
   ```

2. **Set up the webhook** in your SignalWire dashboard:
   - Go to your phone number settings
   - Set the webhook URL to: `https://your-ngrok-url.ngrok.io/tabfinder`
   - Set for both voice and messaging

3. **Test it:**
   - **Voice:** Call your SignalWire number and ask for a tab
   - **SMS:** Text a song name to your SignalWire number

## Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `SIGNALWIRE_PROJECT_ID` | Yes | - | SignalWire project ID |
| `SIGNALWIRE_TOKEN` | Yes | - | SignalWire API token |
| `SIGNALWIRE_SPACE` | Yes | - | SignalWire space (e.g. `example.signalwire.com`) |
| `SIGNALWIRE_PHONE_NUMBER` | Yes | - | Your SignalWire phone number for sending SMS |
| `SWML_BASIC_AUTH_USER` | No | `admin` | Basic auth username for webhook security |
| `SWML_BASIC_AUTH_PASSWORD` | No | `password` | Basic auth password for webhook security |
| `SWML_PROXY_URL_BASE` | No | - | Proxy URL base for SWML webhooks |
| `AI_MODEL` | No | `gpt-4o-mini` | AI model for the agent |
| `AI_TEMPERATURE` | No | `0.7` | LLM temperature |
| `AI_TOP_P` | No | `0.9` | LLM top-p sampling |
| `HOST` | No | `0.0.0.0` | Server bind address |
| `PORT` | No | `3000` | Server port |

## Dependencies

| Package | Version | Purpose |
|---------|---------|---------|
| `signalwire-agents` | >= 1.0.18 | SignalWire AI agent framework |
| `requests` | >= 2.31.0 | HTTP client for Songsterr API |
| `python-dotenv` | >= 1.0.0 | Environment variable loading |
| `Pillow` | >= 10.0.0 | Tab image rendering |
| `gunicorn` | >= 21.0.0 | Production WSGI server |
| `uvicorn` | >= 0.34.2 | ASGI server |

## Technical Notes

### Songsterr API

This project uses Songsterr's internal (undocumented) API endpoints. These are not officially supported and could change without notice. The key endpoints discovered through reverse-engineering their frontend JavaScript:

- **Search:** `https://www.songsterr.com/api/search?pattern={query}`
- **Metadata:** `https://www.songsterr.com/api/meta/{songId}`
- **Tab Data:** `https://{cdn}.cloudfront.net/part/{revisionId}/{partId}`
- **Chords:** `https://chordpro{1-3}.songsterr.com/{songId}/{revisionId}/{hash}.chordpro`

Tab data is served as JSON from CloudFront CDN with no authentication required. The data includes fret numbers, string positions, beat durations, velocities, and effects (bends, slides, hammer-ons, etc.) for every note in the song.

### Instrument Classification

Songsterr uses numeric instrument IDs. The client maps these to categories:

| ID Range | Category |
|----------|----------|
| 0-7, 25-30 | Guitar |
| 33-34 | Bass |
| 1024, 10, 112-119 | Drums |
| 71 | Vocals |

The classifier also falls back to instrument name matching (e.g., "Drums" in the name).

### Tab Rendering

The renderer converts Songsterr's JSON beat data into standard tablature notation:

```
E|---------|---------|---------|
B|---------|---------|---------|
G|---------|---------|---------|
D|---2--2--|---2--2--|---2--2--|
A|---2--2--|---2--2--|---2--2--|
E|---0--0--|---0--0--|---0--0--|
```

It automatically skips leading rest measures to show where the music begins, and renders the first 8 measures of actual notation.

## License

MIT
