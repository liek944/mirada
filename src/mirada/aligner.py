"""Tokenización del guion y alineación deslizante de palabras, sin dependencias de Qt."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_TOKEN_RE = re.compile(r"[^\s\-–—]+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_SIM_THRESHOLD = 0.75


@dataclass(frozen=True)
class ScriptWord:
    index: int
    raw: str
    norm: str
    block_index: int
    char_start: int
    char_end: int


def normalize_word(word: str) -> str:
    """Normaliza una palabra quitando tildes, apóstrofos y puntuación."""
    decomposed = unicodedata.normalize("NFKD", word)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    lowered = stripped.lower().replace("'", "").replace("’", "")
    return _NON_ALNUM_RE.sub("", lowered)


def tokenize_script(text: str) -> list[ScriptWord]:
    """Convierte el guion en palabras indexadas por bloque y posición de carácter."""
    words: list[ScriptWord] = []
    for block_index, line in enumerate(text.splitlines()):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for match in _TOKEN_RE.finditer(stripped):
            raw = match.group(0)
            norm = normalize_word(raw)
            if not norm:
                continue
            words.append(
                ScriptWord(
                    index=len(words),
                    raw=raw,
                    norm=norm,
                    block_index=block_index,
                    char_start=match.start(),
                    char_end=match.end(),
                )
            )
    return words


def word_index_for_block(words: list[ScriptWord], block_index: int) -> int:
    """Devuelve el índice anterior a la primera palabra desde `block_index` (o el último si no hay)."""
    for i, word in enumerate(words):
        if word.block_index >= block_index:
            return i - 1
    return len(words) - 1


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i]
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _is_refinement(old: str, new: str) -> bool:
    return old == new or word_similarity(old, new) >= _SIM_THRESHOLD


def _prefix_within_one_edit(a: list[str], b: list[str]) -> bool:
    if abs(len(a) - len(b)) > 1:
        return False
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    if len(a) == len(b):
        return a[i + 1:] == b[i + 1:]
    if len(a) < len(b):
        return a[i:] == b[i + 1:]
    return a[i + 1:] == b[i:]


def word_similarity(a: str, b: str) -> float:
    """Similitud normalizada 0..1; palabras de <=3 letras exigen coincidencia exacta."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if min(len(a), len(b)) <= 3:
        return 0.0
    return 1.0 - _levenshtein(a, b) / max(len(a), len(b))


class ScriptAligner:
    """Alineador monótono de voz a palabras del guion con ventana deslizante."""

    def __init__(self, words: list[ScriptWord], lookahead: int = 20) -> None:
        self.words = words
        self.lookahead = max(1, int(lookahead))
        self.cursor = -1
        self._utt_tokens: list[str] = []
        self._utt_consumed = 0

    def _match_near(self, idx: int, tokens: list[str], end: int) -> bool:
        target = self.words[idx].norm
        if word_similarity(tokens[end - 1], target) < _SIM_THRESHOLD:
            return False
        if len(target) >= 4:
            return True
        if end < 2:
            return False
        t0 = tokens[end - 2]
        return any(
            word_similarity(t0, self.words[p0].norm) >= _SIM_THRESHOLD
            for p0 in range(max(0, idx - 2), idx)
        )

    def _match_skip(self, idx: int, tail: list[str]) -> bool:
        if len(tail) < 2 or word_similarity(tail[-1], self.words[idx].norm) < _SIM_THRESHOLD:
            return False
        target_long = len(self.words[idx].norm) >= 4
        lo2 = max(self.cursor + 1, idx - 3)
        for p0 in range(lo2, idx):
            p0_norm = self.words[p0].norm
            if (target_long or len(p0_norm) >= 4) and any(
                word_similarity(tok, p0_norm) >= _SIM_THRESHOLD for tok in tail[:-1]
            ):
                return True
        if len(tail) < 3:
            return False
        lo3 = max(self.cursor + 1, idx - 4)
        for j0 in range(len(tail) - 2):
            for p0 in range(lo3, idx - 1):
                if word_similarity(tail[j0], self.words[p0].norm) < _SIM_THRESHOLD:
                    continue
                for j1 in range(j0 + 1, len(tail) - 1):
                    for p1 in range(p0 + 1, idx):
                        if word_similarity(tail[j1], self.words[p1].norm) >= _SIM_THRESHOLD:
                            return True
        return False

    def _step_match(self, tokens: list[str], end: int) -> int | None:
        upper = min(len(self.words) - 1, self.cursor + self.lookahead)
        near_end = min(upper, self.cursor + 3)
        for idx in range(self.cursor + 1, near_end + 1):
            if self._match_near(idx, tokens, end):
                return idx
        tail = tokens[max(self._utt_consumed, end - 4):end]
        for idx in range(self.cursor + 4, upper + 1):
            if self._match_skip(idx, tail):
                return idx
        return None

    def _consumed_prefix(self, tokens: list[str]) -> int:
        if self._utt_consumed == 0:
            return 0
        limit = min(self._utt_consumed, len(tokens))
        common = 0
        while common < limit and self._utt_tokens[common] == tokens[common]:
            common += 1
        if common == self._utt_consumed:
            return common
        last_idx = self._utt_consumed - 1
        last_tok = self._utt_tokens[last_idx]
        if common == last_idx and common < len(tokens) and _is_refinement(last_tok, tokens[common]):
            return self._utt_consumed
        for j in (last_idx, last_idx + 1, last_idx - 1):
            if (
                0 <= j < len(tokens)
                and _is_refinement(last_tok, tokens[j])
                and _prefix_within_one_edit(self._utt_tokens[:last_idx], tokens[:j])
            ):
                return j + 1
        return common

    def feed_partial(self, text: str) -> int | None:
        """Procesa texto parcial acumulado del ASR y devuelve el nuevo cursor si avanzó."""
        tokens = [norm for m in _TOKEN_RE.finditer(text) if (norm := normalize_word(m.group(0)))]
        prev_tokens = self._utt_tokens
        prev_consumed = self._utt_consumed
        full_common = 0
        limit = min(len(prev_tokens), len(tokens))
        while full_common < limit and prev_tokens[full_common] == tokens[full_common]:
            full_common += 1

        self._utt_consumed = self._consumed_prefix(tokens)
        self._utt_tokens = tokens

        start = max(self._utt_consumed, full_common) if self._utt_consumed >= prev_consumed else self._utt_consumed
        start_cursor = self.cursor
        for end in range(start + 1, len(tokens) + 1):
            matched = self._step_match(tokens, end)
            if matched is not None:
                self.cursor = matched
                self._utt_consumed = end
        return self.cursor if self.cursor != start_cursor else None

    def reset_utterance(self) -> None:
        """Reinicia el estado acumulado de la frase actual sin mover el cursor."""
        self._utt_tokens = []
        self._utt_consumed = 0

    def commit_endpoint(self, text: str) -> int | None:
        """Alinea el texto final de una locución y reinicia el estado de frase."""
        result = self.feed_partial(text)
        self.reset_utterance()
        return result

    def seek(self, word_index: int) -> None:
        """Mueve el cursor manualmente (acotado a [-1, len(words)-1]) y limpia la frase actual."""
        self.cursor = max(-1, min(len(self.words) - 1, int(word_index)))
        self.reset_utterance()

    def word_index_for_block(self, block_index: int) -> int:
        """Devuelve el índice anterior a la primera palabra desde `block_index` (o el último si no hay)."""
        return word_index_for_block(self.words, block_index)
