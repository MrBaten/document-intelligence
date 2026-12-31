import re
from collections.abc import Callable, Sequence
from functools import lru_cache

from fastembed import TextEmbedding

from app.core.config import get_settings

MAX_WORDS = 80
THREADS = 2
_WORD = re.compile(r"[^\W\d_]{2,}(?:['’-][^\W\d_]+)*")


@lru_cache
def _model() -> TextEmbedding:
    # Several worker processes share the machine, so none of them may take every core.
    return TextEmbedding(get_settings().embedding_model, threads=THREADS)


def meaningful_words(text: str) -> str:
    """The first distinct words of a text. Numbers cost most of the time and carry no
    meaning here; keyword search finds them instead."""
    words: dict[str, str] = {}
    for match in _WORD.finditer(text):
        words.setdefault(match[0].casefold(), match[0])
        if len(words) == MAX_WORDS:
            break
    return " ".join(words.values())


def embed_passages(
    texts: Sequence[str], on_progress: Callable[[], None] | None = None
) -> list[list[float] | None]:
    """One vector for each text, or None where it has no words. A large document takes long, so
    `on_progress` is called for every vector while they are made."""
    reduced = [meaningful_words(text) for text in texts]
    # Similar lengths together, because a batch is padded to its longest text.
    distinct = sorted({text for text in reduced if text}, key=len)
    vectors = []
    for vector in _model().passage_embed(distinct, batch_size=32):
        vectors.append(vector.tolist())
        if on_progress:
            on_progress()
    by_text = dict(zip(distinct, vectors, strict=True))
    return [by_text.get(text) for text in reduced]


def embed_query(text: str) -> list[float]:
    return next(iter(_model().query_embed(text))).tolist()
