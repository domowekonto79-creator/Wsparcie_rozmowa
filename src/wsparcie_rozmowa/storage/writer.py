import json
from datetime import datetime
from pathlib import Path

from ..transcript.model import Entry, Gap

CHANNEL_NAMES = {"mic": "Ja", "loopback": "Rozmówcy"}


def fmt_time(seconds: float) -> str:
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def create_session_dir(root: Path, started: datetime) -> Path:
    base = started.strftime("%Y-%m-%d_%H%M")
    path = root / base
    n = 2
    while path.exists():
        path = root / f"{base}_{n}"
        n += 1
    path.mkdir(parents=True)
    return path


def md_line(entry: Entry) -> str:
    if isinstance(entry, Gap):
        return (f"*[przerwa w transkrypcji ({CHANNEL_NAMES[entry.channel]}) "
                f"{fmt_time(entry.t_start)}–{fmt_time(entry.t_end)}]*")
    return f"**[{fmt_time(entry.t_start)}] {entry.speaker}:** {entry.text}"


def json_record(entry: Entry) -> dict:
    record = {
        "type": "gap" if isinstance(entry, Gap) else "utterance",
        "t_start": round(entry.t_start, 3),
        "t_end": round(entry.t_end, 3),
        "channel": entry.channel,
    }
    if not isinstance(entry, Gap):
        record["speaker"] = entry.speaker
        record["text"] = entry.text
    return record


class SessionWriter:
    """Zapisuje transkrypt przyrostowo: każdy wpis od razu trafia na dysk."""

    def __init__(self, folder: Path, started: datetime, language: str, provider: str, app_version: str) -> None:
        self.folder = folder
        self._started = started
        self._language = language
        self._entries: list[Entry] = []
        self._meta = {
            "started": started.isoformat(timespec="seconds"),
            "language": language,
            "stt_provider": provider,
            "app_version": app_version,
            "duration_s": None,
        }
        self._write_meta()
        self._md = open(folder / "transkrypt.md", "a", encoding="utf-8")
        self._jsonl = open(folder / "transkrypt.jsonl", "a", encoding="utf-8")
        self._md.write(self._header(None))
        self._md.flush()

    def add(self, entry: Entry) -> None:
        self._entries.append(entry)
        self._md.write(md_line(entry) + "\n\n")
        self._md.flush()
        self._jsonl.write(json.dumps(json_record(entry), ensure_ascii=False) + "\n")
        self._jsonl.flush()

    def close(self, duration: float) -> None:
        self._md.close()
        self._jsonl.close()
        ordered = sorted(self._entries, key=lambda e: e.t_start)
        body = "".join(md_line(e) + "\n\n" for e in ordered)
        tmp = self.folder / "transkrypt.md.tmp"
        tmp.write_text(self._header(duration) + body, encoding="utf-8")
        tmp.replace(self.folder / "transkrypt.md")
        self._meta["duration_s"] = round(duration, 1)
        self._write_meta()

    def _header(self, duration: float | None) -> str:
        lines = [f"# Transkrypt rozmowy {self._started:%Y-%m-%d %H:%M}", "", f"- Język: {self._language.upper()}"]
        if duration is not None:
            lines.append(f"- Czas trwania: {fmt_time(duration)}")
        return "\n".join(lines) + "\n\n"

    def _write_meta(self) -> None:
        (self.folder / "meta.json").write_text(json.dumps(self._meta, ensure_ascii=False, indent=2), encoding="utf-8")
