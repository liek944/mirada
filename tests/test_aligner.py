from __future__ import annotations

import pytest

from mirada.aligner import (
    ScriptAligner,
    ScriptWord,
    normalize_word,
    tokenize_script,
    word_index_for_block,
    word_similarity,
)


def test_normalize_word_folds_accents_punctuation_and_apostrophes():
    assert normalize_word("¿Están?") == "estan"
    assert normalize_word("niño,") == "nino"
    assert normalize_word("I'm") == "im"
    assert normalize_word("don’t") == "dont"
    assert normalize_word("...") == ""
    assert normalize_word("¡Pingüino!") == "pinguino"
    assert normalize_word("2025.") == "2025"


def test_tokenize_matches_stripped_block_offsets_and_skips_headings():
    script = (
        "# Opening\n"
        "   Hello, well-known world! \n"
        "\n"
        "alpha–beta—gamma ...\n"
        "# Closing\n"
        "¡Gracias!"
    )
    lines = script.splitlines()
    words = tokenize_script(script)

    assert [w.raw for w in words] == [
        "Hello,",
        "well",
        "known",
        "world!",
        "alpha",
        "beta",
        "gamma",
        "¡Gracias!",
    ]
    assert [w.norm for w in words] == [
        "hello",
        "well",
        "known",
        "world",
        "alpha",
        "beta",
        "gamma",
        "gracias",
    ]
    assert [w.index for w in words] == list(range(len(words)))
    assert [w.block_index for w in words] == [1, 1, 1, 1, 3, 3, 3, 5]

    for w in words:
        stripped = lines[w.block_index].strip()
        assert stripped[w.char_start:w.char_end] == w.raw

    assert tokenize_script("") == []
    assert tokenize_script("   \n\n  ") == []
    assert tokenize_script("# Solo titulo\n## Otro") == []

    crlf_words = tokenize_script("# Intro\r\n\t  Hola mundo  \r\n")
    assert [(w.raw, w.block_index, w.char_start, w.char_end) for w in crlf_words] == [
        ("Hola", 1, 0, 4),
        ("mundo", 1, 5, 10),
    ]


def test_word_similarity_rules():
    assert word_similarity("hello", "hello") == 1.0
    assert word_similarity("the", "the") == 1.0
    assert word_similarity("", "") == 0.0
    assert word_similarity("", "hello") == 0.0
    assert word_similarity("the", "tho") == 0.0
    assert word_similarity("cat", "cats") == 0.0
    assert word_similarity("hablas", "habla") == pytest.approx(5 / 6)
    assert word_similarity("hablas", "habla") >= 0.75
    assert word_similarity("camera", "potato") < 0.5


def test_aligner_advances_monotonically_on_partials_and_endpoints():
    script = "Hello everyone thanks\nToday I'm going to show you"
    words = tokenize_script(script)
    aligner = ScriptAligner(words)
    assert aligner.cursor == -1

    assert aligner.feed_partial("hello") == 0
    # Partial word "every" is too short/far from "everyone" -> cursor stays 0
    assert aligner.feed_partial("hello every") is None
    assert aligner.cursor == 0

    assert aligner.feed_partial("hello everyone thanks") == 2
    assert aligner.commit_endpoint("hello everyone thanks") is None
    assert aligner.cursor == 2

    assert aligner.feed_partial("today") == 3
    assert aligner.feed_partial("today im") == 4
    assert aligner.commit_endpoint("today im going to show you") == len(words) - 1
    # Extra words past end of script stay clamped at last word without error
    assert aligner.feed_partial("extra trailing chatter") is None
    assert aligner.cursor == len(words) - 1


def test_aligner_ignores_noise_and_does_not_leap_to_duplicate_words():
    script = (
        "Welcome to the show.\n"
        "Today we check the mic and go to the studio.\n"
        "Welcome to the show again."
    )
    words = tokenize_script(script)
    aligner = ScriptAligner(words)

    for noise in (
        "oh",
        "a",
        "the",
        "cock a doodle doo",
        "clack clack",
        "some random off script chatter",
    ):
        assert aligner.commit_endpoint(noise) is None
        assert aligner.cursor == -1

    # Also test cumulative partial noise followed by the opening phrase
    assert aligner.feed_partial("oh a the cock a doodle doo clack clack") is None
    assert aligner.cursor == -1

    assert aligner.feed_partial("oh a the cock a doodle doo clack clack welcome to the show") == 3
    assert words[aligner.cursor].norm == "show"


def test_aligner_ignores_noise_even_when_short_words_match_near_start():
    script = "the to end of the line\nthe to end of the story"
    words = tokenize_script(script)
    aligner = ScriptAligner(words)

    assert aligner.commit_endpoint("oh") is None
    assert aligner.commit_endpoint("a") is None
    assert aligner.commit_endpoint("the") is None
    assert aligner.commit_endpoint("cock a doodle doo") is None
    assert aligner.commit_endpoint("clack clack") is None
    assert aligner.cursor == -1

    # Once the full opening phrase is spoken, it hits the earliest occurrence (index 2), not index 7
    assert aligner.feed_partial("the to end") == 2


def test_aligner_bridges_skipped_words_and_numerals():
    script = "First intro sentence here. Now calibrate with 3 seconds of silence please."
    words = tokenize_script(script)
    aligner = ScriptAligner(words)

    # Advance to "first" (0), then skip "intro sentence here. Now" (4 words -> skip-ahead window)
    assert aligner.feed_partial("first") == 0
    assert aligner.feed_partial("first calibrate") is None  # single word doesn't skip-jump yet
    assert aligner.feed_partial("first calibrate with") == 6
    assert words[aligner.cursor].norm == "with"

    # Numeral "3" spoken as "three" is bridged once "seconds" arrives
    assert aligner.feed_partial("first calibrate with three") is None
    assert aligner.feed_partial("first calibrate with three seconds") == 8
    assert words[aligner.cursor].norm == "seconds"
    assert aligner.feed_partial("first calibrate with three seconds of silence") == 10
    assert words[aligner.cursor].norm == "silence"

    # Skip-ahead with 3 short words (<=3 chars) requires all 3 ordered matches
    short_words = tokenize_script("Inicio uno dos tres cuatro we can go now")
    short_aligner = ScriptAligner(short_words)
    assert short_aligner.feed_partial("inicio") == 0
    assert short_aligner.feed_partial("inicio we can") is None
    assert short_aligner.feed_partial("inicio we can go") == 7

    # Spanish accents & single-edit fuzzy match ("habla" -> "hablas", "listo" -> "listos")
    es_words = tokenize_script("¿Están listos? Hoy hablas de música.")
    es_aligner = ScriptAligner(es_words)
    assert es_aligner.feed_partial("estan listo hoy habla") == 3
    assert es_aligner.commit_endpoint("estan listo hoy habla de musica") == len(es_words) - 1


def test_aligner_seek_and_word_index_for_block():
    script = (
        "# Opening\n"
        "Hello world\n"
        "\n"
        "# Second\n"
        "Next line here\n"
        "# Trailing Empty Section"
    )
    words = tokenize_script(script)
    aligner = ScriptAligner(words)

    assert aligner.word_index_for_block(0) == -1
    assert aligner.word_index_for_block(1) == -1
    assert aligner.word_index_for_block(2) == 1
    assert aligner.word_index_for_block(3) == 1
    assert aligner.word_index_for_block(4) == 1
    # Block past all spoken words returns last word index so seek doesn't reset to -1
    assert aligner.word_index_for_block(5) == len(words) - 1
    assert word_index_for_block(words, 3) == 1
    assert word_index_for_block([], 0) == -1

    # Seek clamps bounds and clears buffered utterance state
    aligner.feed_partial("hello")
    assert aligner.cursor == 0
    aligner.seek(999)
    assert aligner.cursor == len(words) - 1
    aligner.seek(-50)
    assert aligner.cursor == -1
    # Cleared utterance state allows re-matching from the new cursor
    assert aligner.feed_partial("hello world") == 1

    # Empty script handling
    empty_aligner = ScriptAligner([])
    assert empty_aligner.word_index_for_block(0) == -1
    assert empty_aligner.word_index_for_block(5) == -1
    empty_aligner.seek(3)
    assert empty_aligner.cursor == -1
    assert empty_aligner.feed_partial("anything") is None
    assert isinstance(words[0], ScriptWord)


def test_aligner_partial_refinement_does_not_double_advance():
    words = tokenize_script("Welcome everyone, welcome back")
    aligner = ScriptAligner(words)

    assert aligner.feed_partial("welcom") == 0
    assert aligner.feed_partial("welcome") is None
    assert aligner.cursor == 0
    assert aligner.feed_partial("welcome everyone") == 1
    assert aligner.feed_partial("welcome everyone welcom") == 2
    assert aligner.feed_partial("welcome everyone welcome") is None
    assert aligner.cursor == 2
    assert aligner.feed_partial("welcome everyone welcome back") == 3

    es_words = tokenize_script("Hoy hablas mucho, hablas bien")
    es_aligner = ScriptAligner(es_words)
    assert es_aligner.feed_partial("hoy habla") == 1
    assert es_aligner.feed_partial("hoy hablas") is None
    assert es_aligner.cursor == 1
    assert es_aligner.feed_partial("hoy hablas mucho") == 2

    noise_aligner = ScriptAligner(tokenize_script("Welcome everyone, welcome back"))
    assert noise_aligner.feed_partial("um welcome") == 0
    assert noise_aligner.feed_partial("umm welcome") is None
    assert noise_aligner.cursor == 0
    assert noise_aligner.feed_partial("welcome") is None
    assert noise_aligner.cursor == 0
    assert noise_aligner.feed_partial("um welcome") is None
    assert noise_aligner.cursor == 0
    assert noise_aligner.feed_partial("uh welcome") is None
    assert noise_aligner.cursor == 0
    assert noise_aligner.feed_partial("uh welcome everyone") == 1

    # Divergent earlier tokens must not be skipped when only a trailing token matches
    div_aligner = ScriptAligner(tokenize_script("Welcome here. Now please welcome everyone."))
    assert div_aligner.feed_partial("we will welcome") == 0
    assert div_aligner.feed_partial("now please welcome") == 4

    # Distinct new words sharing a short-word prefix (e.g. "to" vs "today") must not be swallowed
    prefix_aligner = ScriptAligner(tokenize_script("Go to today's event"))
    assert prefix_aligner.feed_partial("go to") == 1
    assert prefix_aligner.feed_partial("go today") == 2
    assert prefix_aligner.feed_partial("go today event") == 3


def test_aligner_skips_checked_prefix_on_off_script_partials(monkeypatch):
    script = "Welcome everyone thanks today we demonstrate offline speech tracking without stalling"
    words = tokenize_script(script)
    aligner = ScriptAligner(words)

    step_calls = 0
    orig_step = aligner._step_match

    def spy_step(tokens, end):
        nonlocal step_calls
        step_calls += 1
        return orig_step(tokens, end)

    monkeypatch.setattr(aligner, "_step_match", spy_step)

    off_script = [f"chatter{i}" for i in range(60)]
    for i in range(1, len(off_script) + 1):
        assert aligner.feed_partial(" ".join(off_script[:i])) is None
    assert step_calls == len(off_script)

    # Repeating the identical 60-word off-script partial must perform zero _step_match calls
    unchanged = " ".join(off_script)
    for _ in range(10):
        assert aligner.feed_partial(unchanged) is None
    assert step_calls == len(off_script)

    # Returning to script (including refining a partial final token) still matches with minimal work
    assert aligner.feed_partial(unchanged + " welco") is None
    assert step_calls == len(off_script) + 1
    assert aligner.feed_partial(unchanged + " welcome") == 0
    assert step_calls == len(off_script) + 2
    assert aligner.feed_partial(unchanged + " welcome everyone thanks") == 2
    assert step_calls == len(off_script) + 4
