import html
from collections.abc import Iterable

from ..storage.writer import CHANNEL_NAMES, fmt_time
from ..transcript.model import ME, Entry, Gap, Utterance

MAX_ENTRIES = 300
SPEAKER_COLORS = ("#534AB7", "#0F6E56", "#993C1D", "#993556", "#185FA5")
ME_COLOR = "#5F5E5A"
ME_BG = "#F1EFE8"
MUTED = "#888780"


def speaker_color(label: str) -> str:
    if label == ME:
        return ME_COLOR
    digits = "".join(c for c in label if c.isdigit())
    index = int(digits) - 1 if digits else 0
    return SPEAKER_COLORS[index % len(SPEAKER_COLORS)]


def render_entry(entry: Entry) -> str:
    if isinstance(entry, Gap):
        return (f'<p style="color:{MUTED}"><i>[przerwa w transkrypcji ({CHANNEL_NAMES[entry.channel]}) '
                f"{fmt_time(entry.t_start)}–{fmt_time(entry.t_end)}]</i></p>")
    head = (f'<span style="color:{speaker_color(entry.speaker)}; font-weight:600">'
            f"{html.escape(entry.speaker)} · {fmt_time(entry.t_start)}</span>")
    body = html.escape(entry.text)
    if entry.partial_text:
        body += f'<span style="color:{MUTED}"><i>{html.escape(entry.partial_text)}</i></span>'
    bg = f' bgcolor="{ME_BG}"' if entry.channel == "mic" else ""
    return f'<table width="100%" cellpadding="4" cellspacing="0"{bg}><tr><td>{head}<br>{body}</td></tr></table>'


def render_html(final_entries: Iterable[Entry], open_utterances: Iterable[Utterance]) -> str:
    entries = list(final_entries)
    note = ""
    if len(entries) > MAX_ENTRIES:
        entries = entries[-MAX_ENTRIES:]
        note = f'<p style="color:{MUTED}"><i>Starsze wypowiedzi są w pliku transkrypt.md</i></p>'
    combined = sorted(entries + list(open_utterances), key=lambda e: e.t_start)
    return note + "".join(render_entry(e) for e in combined)
