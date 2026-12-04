from wsparcie_rozmowa.transcript.model import Gap, Utterance
from wsparcie_rozmowa.ui.render import MAX_ENTRIES, render_html, speaker_color


def utt(text, t, channel="loopback", speaker="Rozmówca 1", partial="", final=True):
    return Utterance(channel, speaker, text, partial, t, t + 1, final)


def test_escapes_html():
    assert "&lt;script&gt;" in render_html([utt("<script>", 0)], [])


def test_partial_text_is_grey_italic():
    out = render_html([], [utt("Dzień", 0, partial=" dobry", final=False)])
    assert "Dzień" in out
    assert "<i> dobry</i>" in out


def test_gap_is_rendered():
    out = render_html([Gap("loopback", 65, 70)], [])
    assert "przerwa w transkrypcji (Rozmówcy) 01:05–01:10" in out


def test_mic_utterances_have_background():
    assert 'bgcolor="#F1EFE8"' in render_html([utt("x", 0, channel="mic", speaker="Ja")], [])


def test_entries_sorted_by_time():
    out = render_html([utt("drugie", 5)], [utt("pierwsze", 1, final=False)])
    assert out.index("pierwsze") < out.index("drugie")


def test_old_entries_truncated_with_note():
    entries = [utt(f"w{i}", i) for i in range(MAX_ENTRIES + 5)]
    out = render_html(entries, [])
    assert "Starsze wypowiedzi" in out
    assert "w0<" not in out
    assert f"w{MAX_ENTRIES + 4}<" in out


def test_speaker_colors_differ():
    assert speaker_color("Rozmówca 1") != speaker_color("Rozmówca 2")
    assert speaker_color("Ja") != speaker_color("Rozmówca 1")
