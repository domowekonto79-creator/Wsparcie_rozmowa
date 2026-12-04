import json
import logging
import shutil
import time
from contextlib import suppress
from datetime import datetime
from pathlib import Path

from ..transcript.model import Entry, Gap

log = logging.getLogger(__name__)

CHANNEL_NAMES = {"mic": "Ja", "loopback": "Rozmówcy"}
REPLACE_ATTEMPTS = 10
REPLACE_DELAY = 0.1  # s
MIN_FREE_MB = 100


def free_space_mb(path: Path) -> float:
    """Wolne miejsce (MB) na dysku folderu lub jego najbliższego istniejącego rodzica."""
    p = path
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(p).free / 1_000_000


def write_atomic(path: Path, text: str) -> None:
    """Zapis przez plik tymczasowy: po awarii zostaje stara albo nowa wersja, nigdy połowa.

    Na Windows os.replace zawodzi (PermissionError), gdy plik docelowy chwilowo trzyma
    inny proces - antywirus, indeksowanie, OneDrive (Dokumenty bywają w OneDrive).
    Ponawiamy przez ~1 s; przy porażce plik tymczasowy jest usuwany, a błąd zgłaszany.
    """
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        for attempt in range(REPLACE_ATTEMPTS):
            try:
                tmp.replace(path)
                return
            except PermissionError:
                if attempt == REPLACE_ATTEMPTS - 1:
                    raise
                time.sleep(REPLACE_DELAY)
    except OSError:
        with suppress(OSError):
            tmp.unlink()
        raise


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
        try:
            self._md.close()
        finally:
            self._jsonl.close()
        ordered = sorted(self._entries, key=lambda e: e.t_start)
        body = "".join(md_line(e) + "\n\n" for e in ordered)
        try:
            write_atomic(self.folder / "transkrypt.md", self._header(duration) + body)
        except OSError:
            # wersja przyrostowa jest kompletna (flush po każdym wpisie) - zostaje, tylko nieposortowana
            log.warning("Nie udało się przepisać transkrypt.md w kolejności czasowej", exc_info=True)
        self._meta["duration_s"] = round(duration, 1)
        self._write_meta()

    def _header(self, duration: float | None) -> str:
        lines = [f"# Transkrypt rozmowy {self._started:%Y-%m-%d %H:%M}", "", f"- Język: {self._language.upper()}"]
        if duration is not None:
            lines.append(f"- Czas trwania: {fmt_time(duration)}")
        return "\n".join(lines) + "\n\n"

    def _write_meta(self) -> None:
        write_atomic(self.folder / "meta.json", json.dumps(self._meta, ensure_ascii=False, indent=2))
