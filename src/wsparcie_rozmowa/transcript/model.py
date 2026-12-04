from bisect import insort
from dataclasses import dataclass, field
from typing import Callable

from ..stt.base import Channel, SttEvent, SttGap, SttUpdate, Token

ME = "Ja"
PAUSE_SPLIT = 1.5  # s - dłuższa przerwa zaczyna nową wypowiedź
STALE_AFTER = 3.0  # s bez nowych tokenów - wypowiedź uznajemy za zakończoną


@dataclass(frozen=True)
class Utterance:
    channel: Channel
    speaker: str
    text: str          # tekst ostateczny
    partial_text: str  # tekst wstępny (tylko wypowiedzi otwarte)
    t_start: float
    t_end: float
    is_final: bool


@dataclass(frozen=True)
class Gap:
    channel: Channel
    t_start: float
    t_end: float


Entry = Utterance | Gap


@dataclass
class _ChannelState:
    current: list[Token] = field(default_factory=list)
    partial: list[Token] = field(default_factory=list)
    speakers: dict[str, str] = field(default_factory=dict)


class Transcript:
    """Łączy zdarzenia transkrypcji obu kanałów w uporządkowaną listę wpisów."""

    def __init__(self) -> None:
        self._entries: list[Entry] = []
        self._channels: dict[Channel, _ChannelState] = {"mic": _ChannelState(), "loopback": _ChannelState()}
        self._finalized_cbs: list[Callable[[Entry], None]] = []
        self._changed_cbs: list[Callable[[], None]] = []

    def subscribe(
        self,
        on_finalized: Callable[[Entry], None] | None = None,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        if on_finalized is not None:
            self._finalized_cbs.append(on_finalized)
        if on_changed is not None:
            self._changed_cbs.append(on_changed)

    def entries(self) -> list[Entry]:
        return list(self._entries)

    def apply(self, channel: Channel, event: SttEvent) -> None:
        if isinstance(event, SttGap):
            self._add(Gap(channel, event.t_start, event.t_end))
        elif isinstance(event, SttUpdate):
            self._apply_update(channel, event)
        else:
            return
        self._notify_changed()

    def finalize_all(self) -> None:
        for channel, state in self._channels.items():
            self._finalize_current(channel)
            state.partial = []
        self._notify_changed()

    def finalize_stale(self, now: float) -> None:
        """Zamyka wypowiedzi, do których od STALE_AFTER s nie przybyły tokeny (np. bez <end>)."""
        changed = False
        for channel, state in self._channels.items():
            if state.current and not state.partial and now - state.current[-1].t_end >= STALE_AFTER:
                self._finalize_current(channel)
                changed = True
        if changed:
            self._notify_changed()

    def label(self, channel: Channel, speaker_id: str | None, speakers: dict[str, str] | None = None) -> str:
        """Etykieta mówcy; numer nadawany przy pierwszym użyciu w `speakers` (domyślnie: stała numeracja kanału)."""
        if channel == "mic":
            return ME
        if speaker_id is None:
            return "Rozmówca"
        if speakers is None:
            speakers = self._channels[channel].speakers
        if speaker_id not in speakers:
            speakers[speaker_id] = f"Rozmówca {len(speakers) + 1}"
        return speakers[speaker_id]

    def open_utterances(self) -> list[Utterance]:
        result: list[Utterance] = []
        for channel, state in self._channels.items():
            groups: list[tuple[str, list[tuple[Token, bool]]]] = []
            names = dict(state.speakers)  # kopia: tekst wstępny nie nadaje numerów na stałe
            tagged = [(t, True) for t in state.current] + [(t, False) for t in state.partial]
            for token, is_final in tagged:
                label = self.label(channel, token.speaker, names)
                if groups and groups[-1][0] == label:
                    groups[-1][1].append((token, is_final))
                else:
                    groups.append((label, [(token, is_final)]))
            for label, items in groups:
                text = "".join(t.text for t, f in items if f)
                partial = "".join(t.text for t, f in items if not f)
                if text:
                    text = text.lstrip()
                else:
                    partial = partial.lstrip()
                result.append(Utterance(channel, label, text, partial, items[0][0].t_start, items[-1][0].t_end, False))
        return sorted(result, key=lambda u: u.t_start)

    def _apply_update(self, channel: Channel, update: SttUpdate) -> None:
        state = self._channels[channel]
        for token in update.final:
            if state.current and self._splits(channel, state.current[-1], token):
                self._finalize_current(channel)
            state.current.append(token)
        if update.endpoint:
            self._finalize_current(channel)
        state.partial = list(update.partial)

    def _splits(self, channel: Channel, prev: Token, token: Token) -> bool:
        return (
            self.label(channel, prev.speaker) != self.label(channel, token.speaker)
            or token.t_start - prev.t_end >= PAUSE_SPLIT
        )

    def _finalize_current(self, channel: Channel) -> None:
        state = self._channels[channel]
        tokens, state.current = state.current, []
        text = "".join(t.text for t in tokens).strip()
        if not text:
            return
        speaker = self.label(channel, tokens[0].speaker)
        self._add(Utterance(channel, speaker, text, "", tokens[0].t_start, tokens[-1].t_end, True))

    def _add(self, entry: Entry) -> None:
        insort(self._entries, entry, key=lambda e: e.t_start)
        for cb in self._finalized_cbs:
            cb(entry)

    def _notify_changed(self) -> None:
        for cb in self._changed_cbs:
            cb()
