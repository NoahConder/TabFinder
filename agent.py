import json
import logging
import os
import uuid
from pathlib import Path

from signalwire_agents import AgentBase, AgentServer
from signalwire_agents.core.function_result import SwaigFunctionResult

import config
import database
import songsterr_client
import tab_renderer

TAB_IMAGES_DIR = os.path.join(os.path.dirname(__file__), "tab_images")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _change_step(result, step):
    """Helper: log and apply step transition."""
    logger.info(f"step_change: -> {step}")
    result.swml_change_step(step)


class TabFinderAgent(AgentBase):
    def __init__(self):
        super().__init__(
            name="TabFinder",
            route="/tabfinder",
            record_call=True,
            record_format="wav",
            record_stereo=True,
        )

        # AI model config
        self.set_param("ai_model", config.AI_MODEL)
        self.set_prompt_llm_params(
            temperature=config.AI_TEMPERATURE,
            top_p=config.AI_TOP_P,
        )

        # Voice
        self.add_language(
            name="English",
            code="en-US",
            voice="elevenlabs.Brian",
        )

        # Speech hints for music terms
        self.add_hints([
            "Songsterr", "guitar tab", "bass tab", "drum tab",
            "tablature", "chord", "riff", "solo",
            "rock", "metal", "blues", "jazz", "punk", "pop",
            "beginner", "intermediate", "advanced",
        ])

        # Personality — agent-level, visible in ALL steps (Layer 1 only)
        self.prompt_add_section(
            "Personality",
            body=(
                "You are TabFinder, a friendly and enthusiastic music assistant. "
                "You love music and are encouraging to players of all levels."
            ),
        )

        # Rules — ONLY semantic constraints (Layer 1)
        self.prompt_add_section("Rules", body="", bullets=[
            "This is a PHONE CALL. Keep every response to 1-2 short sentences.",
            "Ask ONE question at a time.",
            "Only say words the caller should hear.",
            "Supported instruments: guitar, bass, drums.",
        ])

        # Post-prompt for call summaries
        self.set_post_prompt(
            "Summarize the conversation including songs searched, "
            "tabs sent, and user preferences."
        )

        # State machine
        self._setup_state_machine()

        # Register tools
        self._register_tools()

        # Dynamic per-call configuration
        self.set_dynamic_config_callback(self._per_call_config)

    def _setup_state_machine(self):
        contexts = self.define_contexts()
        ctx = contexts.add_context("default")

        # --- greeting: bare shell, populated by _per_call_config ---
        greeting = ctx.add_step("greeting")
        greeting.add_section("Task", "Welcome the caller to TabFinder.")
        greeting.set_functions("none")
        greeting.set_valid_steps(["search_song", "discover_music"])

        # --- search_song: find a specific song ---
        search_song = ctx.add_step("search_song")
        search_song.add_section("Task",
            "The caller wants a specific song. Search for it and confirm the result.")
        search_song.add_bullets("Process", [
            "Ask what song they're looking for if not already stated",
            "If the caller names a specific song, search with limit=1",
            "If the caller only names a band/artist (no specific song), search with limit=3 to offer options",
            "If multiple results come back, briefly list them and ask which one",
            "If one result, confirm it naturally (e.g. 'I found Enter Sandman by Metallica')",
            "If the caller already mentioned an instrument (e.g. 'guitar tab for ...'), use that — do NOT ask again",
            "Only ask about instrument if the caller hasn't mentioned one yet",
            "If their preferred instrument is known from global_data, default to that without asking",
        ])
        search_song.set_step_criteria(
            "Song confirmed and instrument known (either stated by caller, from preferences, or explicitly asked)")
        search_song.set_functions(["search_tabs"])
        search_song.set_valid_steps(["send_tab", "search_song"])

        # --- discover_music: help find new music ---
        discover = ctx.add_step("discover_music")
        discover.add_section("Task",
            "Help the caller discover new music to learn.")
        discover.add_bullets("Process", [
            "Ask about genre preferences, skill level, and favorite bands",
            "When the caller mentions a band or artist, search with limit=3 to offer options",
            "Present the results and let the caller pick one",
            "Call save_preferences to remember their taste",
        ])
        discover.set_step_criteria("Caller has picked a song to get the tab for")
        discover.set_functions(["search_tabs", "save_preferences"])
        discover.set_valid_steps(["send_tab", "search_song", "discover_music"])

        # --- send_tab: deliver the tab via SMS ---
        send_tab_step = ctx.add_step("send_tab")
        send_tab_step.add_section("Task",
            "Send the selected tab to the caller via SMS.")
        send_tab_step.add_bullets("Process", [
            "Do NOT re-confirm — the caller already chose the song and instrument",
            "Immediately call send_tab with the chosen instrument",
            "Tell the caller the tab is on its way",
        ])
        send_tab_step.set_step_criteria("Tab has been sent via SMS")
        send_tab_step.set_functions(["send_tab"])
        send_tab_step.set_valid_steps(["wrap_up"])

        # --- wrap_up: end or restart ---
        wrap_up = ctx.add_step("wrap_up")
        wrap_up.add_section("Task", "The tab has been sent. Wrap up the call.")
        wrap_up.add_bullets("Process", [
            "Ask if they need anything else",
            "If yes, move to the appropriate step",
            "If no, thank them and say goodbye",
        ])
        wrap_up.set_functions("none")
        wrap_up.set_valid_steps(["search_song", "discover_music", "greeting"])

    def _register_tools(self):

        # --- search_tabs ---
        @self.tool(
            name="search_tabs",
            description=(
                "Search Songsterr for a song by title, artist, or keywords. "
                "Returns the best match with available instruments."
            ),
            fillers={"en-US": ["Let me search for that.", "One moment."]},
            parameters={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Song title, artist name, or keywords to search for",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Number of results to return. Use 1 for specific song searches, 3 when searching by artist/band name to offer options.",
                        "default": 1,
                    },
                },
                "required": ["query"],
            },
        )
        def search_tabs(args, raw_data):
            query = args.get("query", "")
            if not query:
                return SwaigFunctionResult(
                    "I didn't catch the song name. Could you say it again?")

            limit = int(args.get("limit", 1))
            results = songsterr_client.search_songs(query, limit=limit)

            if not results:
                return SwaigFunctionResult(
                    "No tabs found for that search. Try a different song name or artist."
                )

            stored = [
                {"song_id": s["song_id"], "title": s["title"],
                 "artist": s["artist"], "instruments": s["instruments"]}
                for s in results
            ]

            if len(results) == 1:
                song = results[0]
                instruments = ", ".join(song["instruments"])
                msg = (
                    f"Found \"{song['title']}\" by {song['artist']}. "
                    f"Available instruments: {instruments}."
                )
            else:
                lines = []
                for i, s in enumerate(results, 1):
                    lines.append(f"{i}. \"{s['title']}\" by {s['artist']}")
                msg = (
                    f"Found {len(results)} results:\n"
                    + "\n".join(lines)
                    + "\nAsk the caller which one they want."
                )

            result = SwaigFunctionResult(msg)
            result.update_global_data({
                "search_results": stored,
                "last_search_query": query,
            })
            return result

        # --- send_tab ---
        @self.tool(
            name="send_tab",
            description=(
                "Send the selected tab to the caller via SMS. "
                "Fetches the tab data, renders it as an image, and sends the link."
            ),
            fillers={"en-US": [
                "Pulling up that tab now.",
                "Give me just a sec to render that.",
            ]},
            parameters={
                "type": "object",
                "properties": {
                    "instrument": {
                        "type": "string",
                        "description": "The instrument for the tab",
                        "enum": ["guitar", "bass", "drums"],
                    },
                    "song_index": {
                        "type": "integer",
                        "description": "Index of the song in search_results (1-based). Defaults to 1.",
                        "default": 1,
                    },
                },
                "required": ["instrument"],
            },
        )
        def send_tab(args, raw_data):
            instrument = args.get("instrument", "guitar")
            global_data = raw_data.get("global_data", {})
            search_results = global_data.get("search_results", [])
            caller_phone = global_data.get("caller_phone", "")

            if not search_results:
                return SwaigFunctionResult(
                    "No song found yet. Search for a song first.")

            song_index = int(args.get("song_index", 1)) - 1
            if song_index < 0 or song_index >= len(search_results):
                song_index = 0
            song = search_results[song_index]
            song_id = song["song_id"]
            title = song["title"]
            artist = song["artist"]

            # Get metadata with revisionId
            meta = songsterr_client.get_song_meta(song_id)
            if not meta or not meta.get("revision_id"):
                tab_url = songsterr_client.build_songsterr_url(
                    song_id, title, artist)
                result = SwaigFunctionResult(
                    f"Couldn't fetch tab details, but here's the Songsterr link: {tab_url}"
                )
                if caller_phone and config.SIGNALWIRE_PHONE_NUMBER:
                    result.send_sms(
                        to_number=caller_phone,
                        from_number=config.SIGNALWIRE_PHONE_NUMBER,
                        body=f"TabFinder: {title} by {artist}\n{tab_url}",
                    )
                _change_step(result, "wrap_up")
                return result

            # Find the best track for this instrument
            track = songsterr_client.find_best_track(
                meta["tracks"], instrument)
            if not track:
                available = ", ".join(meta.get("instruments", []))
                return SwaigFunctionResult(
                    f"No {instrument} tab available for this song. "
                    f"Available instruments: {available}")

            # Fetch the actual tab data
            tab_data = songsterr_client.get_tab_data(
                meta["revision_id"], track["partId"])

            tab_url = songsterr_client.build_songsterr_url(
                song_id, title, artist)

            # Render the tab image
            image_filename = None
            if tab_data:
                try:
                    img = tab_renderer.render_tab_image(
                        title, artist, instrument, tab_url, tab_data)
                    image_filename = f"{uuid.uuid4().hex}.png"
                    img.save(os.path.join(TAB_IMAGES_DIR, image_filename),
                             format="PNG")
                except Exception as e:
                    logger.error(f"Tab render failed: {e}")

            # Log the request
            if caller_phone:
                database.log_request(caller_phone, song_id, title, instrument)

            # Build SMS body
            track_name = track.get("name", "")
            sms_body = (
                f"TabFinder - Here's your tab!\n\n"
                f"{title} by {artist}\n"
                f"Instrument: {instrument.capitalize()}"
            )
            if track_name:
                sms_body += f"\nTrack: {track_name}"
            sms_body += f"\n\n{tab_url}\n\nHappy playing!"

            result = SwaigFunctionResult(
                f"Tab sent! {instrument.capitalize()} tab for "
                f"\"{title}\" by {artist} is on its way via SMS."
            )

            if caller_phone and config.SIGNALWIRE_PHONE_NUMBER:
                media_urls = []
                if image_filename and config.SWML_PROXY_URL_BASE:
                    media_urls.append(
                        f"{config.SWML_PROXY_URL_BASE.rstrip('/')}"
                        f"/tab_images/{image_filename}"
                    )
                result.send_sms(
                    to_number=caller_phone,
                    from_number=config.SIGNALWIRE_PHONE_NUMBER,
                    body=sms_body,
                    media=media_urls if media_urls else None,
                )

            _change_step(result, "wrap_up")
            return result

        # --- save_preferences ---
        @self.tool(
            name="save_preferences",
            description=(
                "Save the caller's instrument and genre preferences "
                "for future calls."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "preferred_instrument": {
                        "type": "string",
                        "description": "Caller's preferred instrument",
                        "enum": ["guitar", "bass", "drums"],
                    },
                    "genres": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Preferred genres (e.g. rock, metal, blues)",
                    },
                    "skill_level": {
                        "type": "string",
                        "description": "Caller's skill level",
                        "enum": ["beginner", "intermediate", "advanced"],
                    },
                },
            },
        )
        def save_preferences(args, raw_data):
            global_data = raw_data.get("global_data", {})
            caller_phone = global_data.get("caller_phone", "")

            if not caller_phone:
                return SwaigFunctionResult("Preferences saved for this session.")

            database.save_user_preferences(
                phone=caller_phone,
                preferred_instrument=args.get("preferred_instrument"),
                genres=args.get("genres"),
                skill_level=args.get("skill_level"),
            )

            result = SwaigFunctionResult(
                "Preferences saved! I'll remember these for next time."
            )
            result.update_global_data({
                "user_preferences": {
                    "preferred_instrument": args.get("preferred_instrument"),
                    "genres": args.get("genres"),
                    "skill_level": args.get("skill_level"),
                }
            })
            return result

        # --- summarize_conversation (special SDK tool, called at call end) ---
        @self.tool(
            name="summarize_conversation",
            description=(
                "Generate a structured call summary. "
                "Called automatically when the conversation ends."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "summary": {
                        "type": "string",
                        "description": "Brief description of what happened on the call",
                    },
                },
                "required": ["summary"],
            },
        )
        def summarize_conversation(args, raw_data):
            global_data = raw_data.get("global_data", {})
            caller_phone = global_data.get("caller_phone", "")
            summary_text = args.get("summary", "")
            songs_found = [
                s.get("title") for s in global_data.get("search_results", [])
            ]
            last_search = global_data.get("last_search_query", "")
            preferences = global_data.get("user_preferences")

            database.save_call_summary(
                phone=caller_phone,
                summary=summary_text,
                songs_found=songs_found,
                last_search=last_search,
                preferences=preferences,
            )
            logger.info(f"call_summary saved for {caller_phone}")
            return SwaigFunctionResult("Summary saved.")

    @staticmethod
    def _per_call_config(query_params, body_params, headers, agent):
        """Personalize each call based on caller info."""
        call_data = (body_params or {}).get("call", {})
        caller_phone = call_data.get("from", "")
        if not caller_phone:
            caller_phone = (body_params or {}).get("from", "")

        # Initialize global data (merge, never replace)
        agent.update_global_data({
            "caller_phone": caller_phone,
            "search_results": [],
            "selected_song": None,
        })

        # Configure greeting step dynamically
        ctx = agent._contexts_builder._contexts["default"]
        greeting = ctx._steps["greeting"]

        if caller_phone:
            prefs = database.get_user_preferences(caller_phone)
            if prefs:
                # RETURNING CALLER
                agent.update_global_data({
                    "user_preferences": {
                        "preferred_instrument": prefs.get("preferred_instrument"),
                        "genres": prefs.get("genres"),
                        "skill_level": prefs.get("skill_level"),
                    },
                    "is_returning": True,
                })

                pref_instrument = prefs.get("preferred_instrument", "not set")
                pref_genres = (
                    ", ".join(prefs["genres"]) if prefs.get("genres") else "not set"
                )

                greeting.add_bullets("Process", [
                    "Welcome them back warmly",
                    f"Their preferred instrument is {pref_instrument}",
                    f"Their favorite genres are {pref_genres}",
                    "Ask what song they're looking for today",
                ])
                greeting.set_step_criteria("Caller's intent determined")

                # Agent-level section visible in all steps
                agent.prompt_add_section(
                    "Returning Caller",
                    body="${global_data.user_preferences}",
                )

                logger.info(
                    f"Returning caller: {caller_phone}, prefs: {prefs}")
            else:
                # NEW CALLER
                agent.update_global_data({"is_returning": False})
                greeting.add_bullets("Process", [
                    "Welcome them to TabFinder",
                    "Ask if they're looking for a specific song "
                    "or want help discovering new music",
                ])
                greeting.set_step_criteria("Caller's intent determined")
                logger.info(f"New caller: {caller_phone}")
        else:
            greeting.add_bullets("Process", [
                "Welcome them to TabFinder",
                "Ask what they're looking for",
            ])
            greeting.set_step_criteria("Caller's intent determined")


    def _render_swml(self, call_id=None, modifications=None):
        """Debug override: log the rendered SWML document."""
        swml = super()._render_swml(call_id, modifications)
        logger.debug(f"rendered_swml: {swml[:500]}...")
        return swml

    def on_summary(self, summary, raw_data=None):
        """Called when a post-prompt summary is received."""
        raw_data = raw_data or {}
        global_data = raw_data.get("global_data", {})
        caller_phone = global_data.get("caller_phone", "")
        summary_text = summary if isinstance(summary, str) else json.dumps(summary)
        songs_found = [
            s.get("title") for s in global_data.get("search_results", [])
        ]

        database.save_call_summary(
            phone=caller_phone,
            summary=f"[post-prompt] {summary_text}",
            songs_found=songs_found,
            last_search=global_data.get("last_search_query", ""),
            preferences=global_data.get("user_preferences"),
        )
        logger.info(f"call_ended: summary saved for {caller_phone}")


def create_server():
    config.validate()
    server = AgentServer(host=config.HOST, port=config.PORT)
    agent = TabFinderAgent()
    server.register(agent)

    # Serve tab images as static files
    tab_dir = Path(__file__).parent / "tab_images"
    tab_dir.mkdir(exist_ok=True)
    server.serve_static_files(str(tab_dir), route="/tab_images")

    # Serve web dashboard
    web_dir = Path(__file__).parent / "web"
    if web_dir.exists():
        server.serve_static_files(str(web_dir))

    return server


server = create_server()
app = server.app

if __name__ == "__main__":
    logger.info("Starting TabFinder agent...")
    server.run()