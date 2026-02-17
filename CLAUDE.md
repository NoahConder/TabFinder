# Songster SW AI - TabFinder Agent

## Project Overview
A SignalWire AI voice/SMS agent that helps users find guitar, bass, and drum tabs on Songsterr. Users call or text, describe what song they want, and the agent searches Songsterr, fetches real tab data, renders it as an image, and sends the link + image via SMS.

## Tech Stack
- **SignalWire Agents SDK** (`signalwire-agents>=1.0.18`) - AgentBase class, SWAIG tools, state machine
- **Python 3.13** - Windows environment
- **SQLite** (WAL mode) - Search cache, user preferences, request logging
- **Pillow** - Renders actual tab notation (fret/string data) as images
- **Songsterr Internal API** - Search, metadata, full tab JSON from CloudFront CDN

## Project Structure
```
agent.py              # Main agent: TabFinderAgent(AgentBase), 3 SWAIG tools, 5-context state machine
config.py             # Env var loader (.env via python-dotenv)
database.py           # SQLite: search_cache, user_preferences, request_log tables
songsterr_client.py   # Songsterr internal API client (search, meta, tab data, chordpro)
tab_renderer.py       # Pillow renderer - converts tab JSON to actual tablature images
requirements.txt
.env.example
web/index.html        # Simple status dashboard
```

## Songsterr Internal API
Songsterr has no public API, but their frontend uses unauthenticated internal endpoints:
1. `GET /api/search?pattern={query}` - search results with songId, tracks, instruments
2. `GET /api/meta/{songId}` - metadata + revisionId + tracks with partId
3. `GET https://d3rrfvx08uyjp1.cloudfront.net/part/{revisionId}/{partId}` - **full tab JSON** (fret/string/beat/measure)
4. `GET https://chordpro{1,2,3}.songsterr.com/{songId}/{chordsRevisionId}/{hash}.chordpro` - chord charts (gzip)

Flow: search → get songId → get meta for revisionId → fetch tab JSON from CloudFront CDN

See `.claude/projects/.../memory/songsterr-api.md` for full API docs.

## SignalWire Agents SDK Patterns
- **Constructor**: `AgentBase(name, route, host, port, basic_auth=(user, pass))`
- **LLM config**: `set_prompt_llm_params(model=..., temperature=..., top_p=...)`
- **Hints**: `add_hints([...])` - separate from params
- **Prompts**: `prompt_add_section(title, body=...)`
- **State machine**: `define_contexts({...})` - dict of contexts with `instructions`, `steps`, `valid_transitions`
- **Tools**: `@self.tool(name, description, parameters)` decorator, handler receives `(args, raw_data)`
- **Per-call config**: `set_dynamic_config_callback(fn)` - fn is `(query_params, body_params, headers, agent) -> None`
- **Tool results**: `SwaigFunctionResult(message)` with `.send_sms()`, `.update_global_data()`, `.switch_context()`
- **DO NOT** use `set_params()` for model/temperature (use `set_prompt_llm_params`)
- **DO NOT** pass `basic_auth_user`/`basic_auth_password` separately (use `basic_auth` tuple)
- **DO NOT** pass `initial_context` to `define_contexts` (not supported)

See `.claude/projects/.../memory/signalwire-sdk.md` for full SDK docs.

## State Machine
```
greeting → search_song → send_tab → wrap_up
         → discover_music → send_tab → wrap_up
```

## SWAIG Tools
1. `search_tabs(query)` - Searches Songsterr API, returns numbered results, stores in global_data
2. `send_tab(song_index, instrument)` - Fetches tab JSON, renders image, sends SMS with link
3. `save_preferences(preferred_instrument?, genres?, skill_level?)` - Persists to SQLite by phone

## Running
```bash
pip install -r requirements.txt
cp .env.example .env  # Fill in SignalWire creds
python agent.py       # Starts on port 3000, endpoint: /tabfinder
```

## Environment Variables
See `.env.example`. Required: `SIGNALWIRE_PROJECT_ID`, `SIGNALWIRE_TOKEN`, `SIGNALWIRE_SPACE`, `SIGNALWIRE_PHONE_NUMBER`.

## Commands
- **Run server**: `python agent.py`
- **Test imports**: `python -c "import agent"`
- **Test search**: `python -c "import songsterr_client; print(songsterr_client.search_songs('enter sandman', 3))"`
- **Test full pipeline**: `python -c "import songsterr_client as s, tab_renderer as t; m=s.get_song_meta(19); g=s.find_best_track(m['tracks'],'guitar'); d=s.get_tab_data(m['revision_id'],g['partId']); print(t.render_to_file('Enter Sandman','Metallica','guitar','url',d))"`

## Virtual Environment
Located at `.venv/`. Use `.venv/Scripts/python` on Windows.

## Known Limitations
- Songsterr internal API is undocumented and could change
- MMS image sending requires images at public URLs (currently renders locally)
- Drum tab rendering shows fret numbers (Songsterr's drum notation format)
- Tab CDN domains are hardcoded (from JS bundle analysis)
