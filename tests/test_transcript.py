from wsparcie_rozmowa.stt.base import SttGap, SttUpdate, Token
from wsparcie_rozmowa.transcript.model import Gap, Transcript, Utterance


def tok(text, t, speaker=None, dur=0.3):
    return Token(text, t, t + dur, speaker)


def test_endpoint_finalizes_mic_utterance():
    tr = Transcript()
    done = []
    tr.subscribe(on_finalized=done.append)
    tr.apply("mic", SttUpdate(final=(tok("Dzień", 0.0), tok(" dobry", 0.3))))
    assert done == []
    tr.apply("mic", SttUpdate(endpoint=True))
    assert done == [Utterance("mic", "Ja", "Dzień dobry", "", 0.0, 0.6, True)]
    assert tr.entries() == done


def test_speaker_change_splits_loopback_utterances():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(
        final=(tok("Tak", 0.0, "1"), tok(" jasne", 0.3, "1"), tok("A", 0.7, "2")), endpoint=True))
    assert [(u.speaker, u.text) for u in tr.entries()] == [("Rozmówca 1", "Tak jasne"), ("Rozmówca 2", "A")]


def test_pause_splits_utterance():
    tr = Transcript()
    tr.apply("mic", SttUpdate(final=(tok("Raz", 0.0), tok(" dwa", 2.0)), endpoint=True))
    assert [u.text for u in tr.entries()] == ["Raz", "dwa"]


def test_partial_is_replaced_not_appended():
    tr = Transcript()
    tr.apply("mic", SttUpdate(partial=(tok("Dzi", 0.0),)))
    tr.apply("mic", SttUpdate(partial=(tok("Dzień", 0.0), tok(" do", 0.3))))
    [u] = tr.open_utterances()
    assert (u.text, u.partial_text, u.is_final) == ("", "Dzień do", False)


def test_open_utterance_combines_final_and_partial():
    tr = Transcript()
    tr.apply("mic", SttUpdate(final=(tok("Dzień", 0.0),), partial=(tok(" dobry", 0.3),)))
    [u] = tr.open_utterances()
    assert (u.text, u.partial_text) == ("Dzień", " dobry")


def test_entries_are_ordered_by_start_time_across_channels():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(final=(tok("Później", 1.0, "1"),), endpoint=True))
    tr.apply("mic", SttUpdate(final=(tok("Wcześniej", 0.0),), endpoint=True))
    assert [u.text for u in tr.entries()] == ["Wcześniej", "Później"]


def test_gap_is_added_and_announced():
    tr = Transcript()
    done = []
    tr.subscribe(on_finalized=done.append)
    tr.apply("loopback", SttGap(10.0, 42.0))
    assert done == [Gap("loopback", 10.0, 42.0)]
    assert tr.entries() == done


def test_finalize_all_flushes_current_and_drops_partial():
    tr = Transcript()
    tr.apply("mic", SttUpdate(final=(tok("Koniec", 0.0),), partial=(tok(" rozm", 0.3),)))
    tr.finalize_all()
    assert [u.text for u in tr.entries()] == ["Koniec"]
    assert tr.open_utterances() == []


def test_speakers_numbered_by_first_appearance():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(
        final=(tok("A", 0.0, "7"), tok("B", 1.0, "3"), tok("C", 2.0, "7")), endpoint=True))
    assert [u.speaker for u in tr.entries()] == ["Rozmówca 1", "Rozmówca 2", "Rozmówca 1"]


def test_changed_callback_fires_on_every_update():
    tr = Transcript()
    calls = []
    tr.subscribe(on_changed=lambda: calls.append(1))
    tr.apply("mic", SttUpdate(partial=(tok("x", 0.0),)))
    tr.apply("mic", SttGap(1.0, 2.0))
    assert len(calls) == 2


def test_finalize_stale_closes_quiet_utterance():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(final=(tok("Tak", 0.0, "1"),)))
    tr.finalize_stale(2.0)
    assert tr.entries() == []
    tr.finalize_stale(3.5)
    assert [u.text for u in tr.entries()] == ["Tak"]


def test_finalize_stale_waits_while_partial_pending():
    tr = Transcript()
    tr.apply("loopback", SttUpdate(final=(tok("Tak", 0.0, "1"),), partial=(tok(" i", 0.4, "1"),)))
    tr.finalize_stale(10.0)
    assert tr.entries() == []


def test_partial_speaker_does_not_consume_number():
    def run(with_ui):
        tr = Transcript()
        tr.apply("loopback", SttUpdate(final=(tok("Tak", 0.0, "1"),), partial=(tok(" no", 0.4, "2"),)))
        if with_ui:
            assert [u.speaker for u in tr.open_utterances()] == ["Rozmówca 1", "Rozmówca 2"]
        tr.apply("loopback", SttUpdate(final=(tok(" no", 0.4, "1"),)))
        tr.apply("loopback", SttUpdate(final=(tok("Dobrze", 3.0, "3"),), endpoint=True))
        return [u.speaker for u in tr.entries()]
    assert run(True) == run(False) == ["Rozmówca 1", "Rozmówca 2"]
