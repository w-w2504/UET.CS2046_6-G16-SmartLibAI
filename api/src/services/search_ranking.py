"""Lexical ranking and rank fusion for eligible book editions."""

from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from fractions import Fraction
from math import log1p
import re
from unicodedata import normalize


BM25_K1 = 1.5
BM25_B = 0.75
HYBRID_DEPTH = 20
RRF_CONSTANT = 60
_TOKEN = re.compile(r"[^\W_]+")


def _terms(text: str) -> Counter[str]:
    return Counter(_TOKEN.findall(normalize("NFC", text).casefold()))


class BM25Index:
    """Keep corpus statistics for the lifetime of the validated snapshot."""

    def __init__(self, texts: Mapping[str, str]):
        self._frequencies = {book_id: _terms(text) for book_id, text in texts.items()}
        lengths = {book_id: sum(terms.values()) for book_id, terms in self._frequencies.items()}
        count = len(lengths)
        average = sum(lengths.values()) / count if count else 0
        self._length_norms = {
            book_id: BM25_K1 * (1 - BM25_B + BM25_B * length / (average or 1))
            for book_id, length in lengths.items()
        }
        document_frequencies: Counter[str] = Counter()
        for terms in self._frequencies.values():
            document_frequencies.update(terms.keys())
        self._idf = {
            term: log1p((count - df + 0.5) / (df + 0.5))
            for term, df in document_frequencies.items()
        }

    def rank(self, query: str, candidate_ids: set[str], k: int) -> list[tuple[str, float]]:
        query_terms = _terms(query)
        scores = []
        for book_id in candidate_ids:
            frequencies = self._frequencies[book_id]
            length_norm = self._length_norms[book_id]
            score = sum(
                query_frequency * self._idf[term] * (
                    frequency * (BM25_K1 + 1) / (frequency + length_norm)
                )
                for term, query_frequency in query_terms.items()
                if (frequency := frequencies[term])
            )
            scores.append((book_id, score))
        return sorted(scores, key=lambda hit: (-hit[1], hit[0]))[:k]


def rrf_order(e5: Sequence[str], bm25: Sequence[str]) -> list[str]:
    scores: dict[str, Fraction] = defaultdict(Fraction)
    for order in (e5, bm25):
        for rank, book_id in enumerate(order, 1):
            scores[book_id] += Fraction(1, 2 * (RRF_CONSTANT + rank))
    return sorted(scores, key=lambda book_id: (-scores[book_id], book_id))
