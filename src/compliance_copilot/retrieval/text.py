"""Tokenisation for keyword search (BM25): lowercase, stopwords, Snowball stemming."""

import re
from functools import cache

import snowballstemmer

_WORD = re.compile(r"\w+", re.UNICODE)

STOPWORDS = {
    "en": set(
        "a an and are as at be by for from has have in is it its of on or shall that the "
        "their this to under was what when where which who will with must may any such "
        "these those than other does do how".split()
    ),
    "de": set(
        "der die das den dem des ein eine einer eines einem einen und oder ist sind im in "
        "zu zur zum von vom mit für auf an als bei nach aus wie was welche welcher welches "
        "wer wenn dass sich nicht auch durch über unter so es sie er diese dieser dieses "
        "muss müssen kann können gilt gelten werden wird".split()
    ),
}
_STEMMER_LANG = {"en": "english", "de": "german"}


@cache
def _stemmer(lang: str) -> snowballstemmer.stemmer:
    return snowballstemmer.stemmer(_STEMMER_LANG[lang])


def tokenize(text: str, lang: str) -> list[str]:
    """Split text into stemmed lowercase tokens without stopwords or single characters."""
    words = [w for w in _WORD.findall(text.lower()) if len(w) > 1 and w not in STOPWORDS[lang]]
    return list(_stemmer(lang).stemWords(words))
