"""Cleanup step B4: the word lists of the modules live in data/words_<module>.toml. Every file must load, belong to a module that reads it, and hold only what
the modules expect (lists of words, or tables of words / word lists)."""

from __future__ import annotations

import importlib
import re

import pytest

from wrf import words

FILES = sorted(p.stem[len("words_"):] for p in words.DATA.glob("words_*.toml"))


def test_there_are_word_files():
    assert "spam" in FILES and "name_gate" in FILES


@pytest.mark.parametrize("module", FILES)
def test_a_word_file_loads_and_its_module_reads_it(module):
    data = words.load(module)
    assert data, "an empty word file"
    assert importlib.import_module(f"wrf.{module}")._WORDS == data


@pytest.mark.parametrize("module", FILES)
def test_a_word_file_holds_only_words(module):
    def ok(value, depth=0):
        if isinstance(value, dict):  # a table of words, of word lists, or (one level more) of such tables: rivals.TYPES
            return bool(value) and depth < 3 and all(ok(v, depth + 1) for v in value.values())
        if isinstance(value, list):
            return bool(value) and all(isinstance(w, str) and w and w == w.strip() for w in value)
        return isinstance(value, str) and bool(value) and depth > 0

    for key, value in words.load(module).items():
        assert ok(value), f"{module}: {key}"


@pytest.mark.parametrize("module", FILES)
def test_every_list_of_a_word_file_is_used_by_its_module(module):
    source = (words.DATA.parent / f"{module}.py").read_text(encoding="utf-8")
    used = set(re.findall(r'_WORDS\["(\w+)"\]', source))
    assert used == set(words.load(module)), f"{module}: lists nobody reads, or a list that is missing"


def test_words_keep_their_script_and_their_pattern_marks():
    """The files are read as UTF-8 and backslashes stay as they are (a wrong encoding or an escaped backslash would break these)."""
    from wrf import name_gate, spam

    assert name_gate.GUN_WORDS.search("Пистолет Макарова") and name_gate.GUN_WORDS.search("トカレフ 拳銃") and name_gate.GUN_WORDS.search("two machine guns")
    assert not name_gate.GUN_WORDS.search("a begun task")
    assert "казино" in spam.STRONG and "casa d'aste" in spam.ON_TOPIC and spam.FAMILY["cs"] == {"sk"}


def test_a_missing_word_file_is_an_error():
    with pytest.raises(OSError):
        words.load("no_such_module")
