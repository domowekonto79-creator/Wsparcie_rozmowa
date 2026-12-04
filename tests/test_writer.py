import json
from datetime import datetime

from wsparcie_rozmowa.storage import writer as writer_module

from wsparcie_rozmowa.storage.writer import SessionWriter, create_session_dir, fmt_time, free_space_mb
from wsparcie_rozmowa.transcript.model import Gap, Utterance

START = datetime(2026, 12, 3, 14, 30, 5)


def test_fmt_time():
    assert fmt_time(0) == "00:00"
    assert fmt_time(65.9) == "01:05"
    assert fmt_time(3725) == "1:02:05"


def test_session_dir_is_unique(tmp_path):
    a = create_session_dir(tmp_path, START)
    b = create_session_dir(tmp_path, START)
    assert a.name == "2026-12-03_1430"
    assert b.name == "2026-12-03_1430_2"
    assert a.is_dir() and b.is_dir()


def test_add_writes_markdown_and_jsonl_immediately(tmp_path):
    w = SessionWriter(tmp_path, START, "pl", "soniox-eu", "0.1.0")
    w.add(Utterance("loopback", "Rozmówca 1", "Dzień dobry", "", 61.0, 62.5, True))
    md = (tmp_path / "transkrypt.md").read_text(encoding="utf-8")
    assert "**[01:01] Rozmówca 1:** Dzień dobry" in md
    rec = json.loads((tmp_path / "transkrypt.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert rec == {
        "type": "utterance", "t_start": 61.0, "t_end": 62.5,
        "channel": "loopback", "speaker": "Rozmówca 1", "text": "Dzień dobry",
    }
    meta = json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))
    assert meta["language"] == "pl"
    assert meta["duration_s"] is None
    assert meta["started"] == "2026-12-03T14:30:05"
    w.close(70.0)


def test_close_rewrites_markdown_in_time_order_with_duration(tmp_path):
    w = SessionWriter(tmp_path, START, "en", "soniox-eu", "0.1.0")
    w.add(Utterance("loopback", "Rozmówca 1", "Druga", "", 5.0, 6.0, True))
    w.add(Utterance("mic", "Ja", "Pierwsza", "", 1.0, 2.0, True))
    w.add(Gap("loopback", 10.0, 40.0))
    w.close(125.0)
    md = (tmp_path / "transkrypt.md").read_text(encoding="utf-8")
    assert md.index("Pierwsza") < md.index("Druga")
    assert "- Czas trwania: 02:05" in md
    assert "- Język: EN" in md
    assert "*[przerwa w transkrypcji (Rozmówcy) 00:10–00:40]*" in md
    assert json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))["duration_s"] == 125.0
    assert not (tmp_path / "transkrypt.md.tmp").exists()


def test_close_keeps_incremental_markdown_when_file_is_locked(tmp_path, monkeypatch):
    monkeypatch.setattr(writer_module, "REPLACE_DELAY", 0.0)
    w = SessionWriter(tmp_path, START, "pl", "soniox-eu", "0.1.0")
    w.add(Utterance("mic", "Ja", "Zażółć gęślą jaźń", "", 1.0, 2.0, True))
    holder = open(tmp_path / "transkrypt.md", encoding="utf-8")  # antywirus / OneDrive / edytor
    try:
        w.close(10.0)
    finally:
        holder.close()
    assert "Zażółć gęślą jaźń" in (tmp_path / "transkrypt.md").read_text(encoding="utf-8")
    assert json.loads((tmp_path / "meta.json").read_text(encoding="utf-8"))["duration_s"] == 10.0
    assert not (tmp_path / "transkrypt.md.tmp").exists()


def test_free_space_for_nonexistent_folder_uses_existing_parent(tmp_path):
    assert free_space_mb(tmp_path / "nie" / "ma") > 0
