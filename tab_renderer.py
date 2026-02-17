import io
import tempfile
from PIL import Image, ImageDraw, ImageFont


# Colors
BG_COLOR = (30, 30, 35)
TITLE_COLOR = (80, 220, 120)
ARTIST_COLOR = (200, 200, 210)
LABEL_COLOR = (130, 130, 145)
TEXT_COLOR = (240, 240, 245)
LINK_COLOR = (100, 180, 255)
ACCENT_COLOR = (80, 220, 120)
BORDER_COLOR = (60, 60, 70)
TAB_COLOR = (180, 180, 190)
FRET_COLOR = (255, 220, 100)

WIDTH = 900
PADDING = 30

# Standard tuning labels
GUITAR_STRINGS = ["e", "B", "G", "D", "A", "E"]
BASS_STRINGS = ["G", "D", "A", "E"]
DRUM_LINES = ["HH", "SD", "BD"]


def _get_font(size):
    for name in ["consola.ttf", "cour.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"]:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _get_string_labels(tuning, num_strings, is_drums=False):
    """Get string labels from tuning or defaults."""
    if is_drums:
        return DRUM_LINES[:num_strings] if num_strings <= len(DRUM_LINES) else [str(i) for i in range(num_strings)]

    # MIDI note to name mapping
    note_names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    if tuning and len(tuning) == num_strings:
        return [note_names[t % 12] for t in tuning]

    if num_strings == 6:
        return GUITAR_STRINGS
    if num_strings == 4:
        return BASS_STRINGS
    return [str(i) for i in range(num_strings)]


def _render_tab_measures(tab_data, max_measures=8):
    """Convert tab JSON measures into string-based tab lines."""
    num_strings = tab_data.get("strings", 6)
    tuning = tab_data.get("tuning")
    is_drums = tab_data.get("instrument", "").lower() == "drums" or tab_data.get("instrumentId") == 1024

    string_labels = _get_string_labels(tuning, num_strings, is_drums)
    # Pad labels to same width
    max_label = max(len(s) for s in string_labels)
    padded_labels = [s.rjust(max_label) for s in string_labels]

    all_measures = tab_data.get("measures", [])

    # Skip leading rest/empty measures to show actual notes
    start = 0
    for i, m in enumerate(all_measures):
        has_notes = False
        for voice in m.get("voices", []):
            for beat in voice.get("beats", []):
                if not beat.get("rest"):
                    for note in beat.get("notes", []):
                        if not note.get("rest") and "fret" in note:
                            has_notes = True
                            break
                if has_notes:
                    break
            if has_notes:
                break
        if has_notes:
            start = i
            break

    measures = all_measures[start:start + max_measures]
    lines = [[] for _ in range(num_strings)]

    for measure in measures:
        voices = measure.get("voices", [])
        if not voices:
            # Empty measure
            for i in range(num_strings):
                lines[i].append("----")
            continue

        beats = voices[0].get("beats", [])
        for beat in beats:
            notes = beat.get("notes", [])
            # Build a column for this beat
            col = ["-"] * num_strings

            if beat.get("rest"):
                pass  # Leave as dashes
            else:
                for note in notes:
                    string_idx = note.get("string", 0)
                    fret = note.get("fret", 0)
                    if 0 <= string_idx < num_strings:
                        fret_str = str(fret)
                        col[string_idx] = fret_str

            # Normalize column width (frets can be 2 digits)
            max_w = max(len(c) for c in col)
            for i in range(num_strings):
                if len(col[i]) < max_w:
                    col[i] = col[i] + "-" * (max_w - len(col[i]))
                lines[i].append(col[i])

        # Measure separator
        for i in range(num_strings):
            lines[i].append("|")

    # Build final strings
    tab_strings = []
    for i in range(num_strings):
        tab_strings.append(f"{padded_labels[i]}|{'--'.join(lines[i])}".rstrip("|") + "|")

    return tab_strings


def render_tab_image(title, artist, instrument, songsterr_url, tab_data=None):
    """Render a tab image. If tab_data is provided, renders actual notation."""
    font_title = _get_font(28)
    font_artist = _get_font(20)
    font_label = _get_font(14)
    font_tab = _get_font(13)
    font_url = _get_font(12)
    font_info = _get_font(15)

    # Pre-calculate height
    tab_lines = []
    if tab_data:
        tab_lines = _render_tab_measures(tab_data, max_measures=8)

    num_tab_lines = len(tab_lines) if tab_lines else 6
    height = 280 + (num_tab_lines * 18) + (40 if tab_data else 0)
    img = Image.new("RGB", (WIDTH, height), BG_COLOR)
    draw = ImageDraw.Draw(img)

    # Top accent bar
    draw.rectangle([(0, 0), (WIDTH, 4)], fill=ACCENT_COLOR)

    y = PADDING

    # Title
    draw.text((PADDING, y), title, font=font_title, fill=TITLE_COLOR)
    y += 38

    # Artist
    draw.text((PADDING, y), f"by {artist}", font=font_artist, fill=ARTIST_COLOR)
    y += 32

    # Instrument + track info
    instrument_display = instrument.capitalize() if instrument else "Guitar"
    track_name = tab_data.get("name", "") if tab_data else ""
    info_text = f"{instrument_display}"
    if track_name:
        info_text += f"  |  {track_name}"
    draw.text((PADDING, y), info_text, font=font_info, fill=TEXT_COLOR)
    y += 26

    if tab_data:
        measures = tab_data.get("measures", [])
        num_strings = tab_data.get("strings", 6)
        draw.text(
            (PADDING, y),
            f"{len(measures)} measures  |  {num_strings} strings",
            font=font_label, fill=LABEL_COLOR,
        )
        y += 22

    # Divider
    draw.line([(PADDING, y), (WIDTH - PADDING, y)], fill=BORDER_COLOR, width=1)
    y += 15

    # Tab notation
    if tab_lines:
        for line in tab_lines:
            # Highlight fret numbers
            draw.text((PADDING, y), line, font=font_tab, fill=TAB_COLOR)
            y += 18
    else:
        # Fallback: decorative placeholder
        placeholder = {
            "guitar": ["e|---0---0---0---|", "B|---1---1---1---|", "G|---0---0---0---|",
                        "D|---2---2---2---|", "A|---3---3---3---|", "E|---------------|"],
            "bass": ["G|---0---0---0---|", "D|---2---2---2---|",
                      "A|---3---3---3---|", "E|---------------|"],
            "drums": ["HH|x-x-x-x-x-x-x-|", "SD|----o-------o---|",
                       "BD|o-------o-------|"],
        }
        for line in placeholder.get(instrument.lower() if instrument else "guitar", placeholder["guitar"]):
            draw.text((PADDING, y), line, font=font_tab, fill=LABEL_COLOR)
            y += 18

    y += 10

    # Divider
    draw.line([(PADDING, y), (WIDTH - PADDING, y)], fill=BORDER_COLOR, width=1)
    y += 12

    # Link
    draw.text((PADDING, y), "VIEW FULL TAB ON SONGSTERR", font=font_label, fill=LABEL_COLOR)
    y += 18
    draw.text((PADDING, y), songsterr_url, font=font_url, fill=LINK_COLOR)
    y += 25

    # Branding
    draw.text((PADDING, y), "TabFinder powered by SignalWire and Songster", font=font_label, fill=LABEL_COLOR)
    y += 25

    # Crop to actual content
    final_height = min(y + 10, height)
    img = img.crop((0, 0, WIDTH, final_height))
    return img


def render_to_bytes(title, artist, instrument, songsterr_url, tab_data=None):
    img = render_tab_image(title, artist, instrument, songsterr_url, tab_data)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


def render_to_file(title, artist, instrument, songsterr_url, tab_data=None):
    img = render_tab_image(title, artist, instrument, songsterr_url, tab_data)
    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    img.save(tmp, format="PNG")
    tmp.close()
    return tmp.name
