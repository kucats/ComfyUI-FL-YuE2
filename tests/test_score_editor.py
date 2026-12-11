import asyncio
import json

import pytest

from fl_yue2.yue2.abc_score import AbcError
from fl_yue2.yue2.score_editor import DEFAULT_SCORE, FL_YuE2_ScoreEditor, inspect_score, validate_score, build_score


def test_default_instrumental_and_node_output():
    info = inspect_score(DEFAULT_SCORE)
    assert info["bars"] == 8
    assert info["seconds"] == pytest.approx(32 * 60 / 88)
    assert info["instrumental"] and info["grid_available"]
    assert [s["name"] for s in info["sections"]] == ["verse", "outro"]
    assert FL_YuE2_ScoreEditor().score(DEFAULT_SCORE)["result"] == (DEFAULT_SCORE,)


def test_connected_score_is_authoritative_and_sent_to_editor():
    incoming = DEFAULT_SCORE.replace("=88", "=110")
    output = FL_YuE2_ScoreEditor().score("invalid local draft", incoming)
    assert output["result"] == (incoming,)
    assert output["ui"]["score_abc"] == [incoming]


def test_connected_empty_score_does_not_fall_back_to_local_score():
    with pytest.raises(AbcError):
        FL_YuE2_ScoreEditor().score(DEFAULT_SCORE, "")


def test_connected_edits_persist_until_upstream_score_changes():
    node = FL_YuE2_ScoreEditor()
    loaded = node.score("", DEFAULT_SCORE)
    source_hash = loaded["ui"]["source_score_hash"][0]
    edited = DEFAULT_SCORE.replace("=88", "=95")
    assert node.score(edited, DEFAULT_SCORE, source_hash)["result"] == (edited,)
    changed = DEFAULT_SCORE.replace("=88", "=110")
    refreshed = node.score(edited, changed, source_hash)
    assert refreshed["result"] == (changed,)
    assert refreshed["ui"]["source_score_hash"][0] != source_hash
    assert node.score(edited, None, source_hash)["result"] == (edited,)


def test_invalid_connected_edit_fails_instead_of_discarding_edit():
    node = FL_YuE2_ScoreEditor()
    source_hash = node.score("", DEFAULT_SCORE)["ui"]["source_score_hash"][0]
    with pytest.raises(AbcError):
        node.score("invalid edited score", DEFAULT_SCORE, source_hash)


@pytest.mark.parametrize("before,after,message", [
    ("E2A2c4B2A2G4", "E2A2c4B2A2G2", "duration"),
    ('"Am7"z16', '"Cmaj9"z16', "unsupported chord"),
    ("A8z8", "A8-A8-", "unresolved tie"),
    ("A8z8", "A8-B8", "tie changes pitch"),
    ("A8z8", "[ACE]16", "unsupported token"),
    ("A8z8", '"Am7"A8z8', "Native chord symbols belong in Vocal"),
])
def test_invalid_scores_fail_at_execution(before, after, message):
    with pytest.raises(AbcError, match=message):
        FL_YuE2_ScoreEditor().score(DEFAULT_SCORE.replace(before, after))


def test_raw_key_changes_preserved_without_grid_rewrite():
    score = DEFAULT_SCORE.replace('"Am7"z16', '[K:C]"Am7"z16', 1).replace("E2A2c4B2A2G4", "[K:C]E2A2c4B2A2G4")
    info = inspect_score(score)
    assert not info["grid_available"]
    assert info["abc"] == score


def test_compressed_rests_expand_for_grid():
    score = DEFAULT_SCORE.replace('"Am7"z16|"Dm7"z16|"G7"z16|"Cmaj7"z16|', "Z4|")
    assert inspect_score(score)["sections"][0]["vocal"] == ["Z"] * 4


def test_windows_newlines_and_trailing_space():
    assert inspect_score(DEFAULT_SCORE.replace("\n", "\r\n") + "\r\n")["abc"] == DEFAULT_SCORE


@pytest.mark.parametrize("value", [None, [], "x" * 200001], ids=["null", "list", "oversized"])
def test_input_boundary(value):
    with pytest.raises(AbcError):
        inspect_score(value)


@pytest.mark.parametrize("body", ['{"score_abc":', '[]', json.dumps({"score_abc": DEFAULT_SCORE.replace("Q:1/4=88", "Q:1/4=" + "9" * 5000)})],
                         ids=["malformed-json", "wrong-body-type", "oversized-number"])
def test_validation_route_reports_bad_requests(body):
    class Request:
        async def json(self):
            return json.loads(body)
    response = asyncio.run(validate_score(Request()))
    assert response.status == 400
    assert json.loads(response.body)["error"]


def test_piano_roll_roundtrip_preserves_pitches_timing_and_chords():
    original = inspect_score(DEFAULT_SCORE)
    result = build_score(original)
    assert result["roll"] == original["roll"]
    assert result["instrumental"]


def test_piano_roll_ties_across_bars_and_chord_changes():
    data = inspect_score(DEFAULT_SCORE)
    data["roll"]["tracks"]["Vocal"] = [{"start": 64, "duration": 2304, "pitch": 66}]
    data["roll"]["chords"].append({"start": 320, "symbol": "D7"})
    result = build_score(data)
    assert result["roll"]["tracks"] == data["roll"]["tracks"]
    assert sorted(result["roll"]["chords"], key=lambda c: c["start"]) == sorted(data["roll"]["chords"], key=lambda c: c["start"])


def test_piano_roll_preserves_short_notes_and_adjacent_attacks():
    data = inspect_score(DEFAULT_SCORE)
    data["roll"]["tracks"]["Ins"] = [{"start": 1, "duration": 1, "pitch": 0}, {"start": 2, "duration": 2, "pitch": 127}]
    result = build_score(data)
    assert result["roll"]["tracks"] == data["roll"]["tracks"]


@pytest.mark.parametrize("note,message", [
    ({"start": 1, "duration": 256, "pitch": 60}, "overlap"),
    ({"start": 8190, "duration": 256, "pitch": 60}, "past the end"),
    ({"start": 8000, "duration": 64, "pitch": 128}, "MIDI pitch"),
])
def test_piano_roll_rejects_invalid_notes(note, message):
    data = inspect_score(DEFAULT_SCORE)
    data["roll"]["tracks"]["Ins"].append(note)
    with pytest.raises(AbcError, match=message):
        build_score(data)


def test_piano_roll_key_change_does_not_transpose_notes():
    data = inspect_score(DEFAULT_SCORE)
    data["key"] = "F#"
    assert build_score(data)["roll"]["tracks"] == data["roll"]["tracks"]


# All attacks fit a coarser grid, but the source uses compact native spelling.
NATIVE = """X:1
T:
M:4/4
L:1/32
Q:1/4=100
V: Vocal clef=treble name="Vocal Melody" snm="Vocal"
V: Ins clef=treble name="Ins Melody" snm="Inst."
K:D
% verse
V: Vocal
"D"d16-d16|Z2|
V: Ins
Z2|A8F8E8D8|
V: Vocal
"A"z32|
V: Ins
Z|
"""


def test_noop_and_tempo_edits_preserve_native_abc():
    data = inspect_score(NATIVE)
    assert build_score(data)["abc"] == NATIVE
    data["bpm"] = 95
    assert build_score(data)["abc"] == NATIVE.replace("Q:1/4=100", "Q:1/4=95")


def test_pitch_edit_preserves_unrelated_lines_and_unit():
    data = inspect_score(NATIVE)
    data["roll"]["tracks"]["Ins"][0]["pitch"] += 1
    result = build_score(data)
    assert result["roll"] == data["roll"]
    assert result["unit"] == "1/32"
    assert [i for i, (a, b) in enumerate(zip(NATIVE.splitlines(), result["abc"].splitlines())) if a != b] == [12]
    assert len(result["abc"].splitlines()) == len(NATIVE.splitlines())


def test_chord_edit_preserves_instrumental_line():
    data = inspect_score(NATIVE)
    data["roll"]["chords"][0]["symbol"] = "Bm"
    result = build_score(data)
    assert result["roll"] == data["roll"]
    assert "Z2|A8F8E8D8|" in result["abc"]


def test_finer_edit_can_still_change_unit():
    data = inspect_score(NATIVE)
    data["roll"]["tracks"]["Ins"][0]["start"] += 16
    data["roll"]["tracks"]["Ins"][0]["duration"] -= 16
    result = build_score(data)
    assert result["unit"] == "1/64"
    assert result["roll"] == data["roll"]


def test_edit_across_a_line_boundary_rebuilds_both_halves_of_tie():
    data = inspect_score(NATIVE)
    data["roll"]["tracks"]["Vocal"][0]["duration"] = 3328
    tied = build_score(data)
    assert tied["roll"] == data["roll"]
    tied["roll"]["tracks"]["Vocal"][0]["duration"] = 1024
    assert build_score(tied)["roll"] == tied["roll"]


def test_changed_structure_and_missing_source_use_normal_builder():
    data = inspect_score(NATIVE)
    data["roll"]["sections"][0]["name"] = "bridge"
    assert build_score(data)["roll"]["sections"][0]["name"] == "bridge"
    del data["abc"]
    assert build_score(data)["roll"] == data["roll"]


def test_mixed_meter_preserves_raw_abc_and_rejects_grid_changes():
    text = NATIVE.replace('"A"z32|', 'M:3/4\n"A"z24|').replace('V: Ins\nZ|', 'V: Ins\nM:3/4\nZ|')
    data = inspect_score(text)
    assert not data["grid_available"]
    assert build_score(data)["abc"] == text
    data["bpm"] += 1
    assert build_score(data)["abc"] == text.replace("Q:1/4=100", "Q:1/4=101")
    data["roll"]["tracks"]["Ins"][0]["pitch"] += 1
    with pytest.raises(AbcError, match="ABC tab"):
        build_score(data)
