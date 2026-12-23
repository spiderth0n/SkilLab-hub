"""Tokenising helpers shared by search, lint and chat."""

from __future__ import annotations

import re

_TOKEN = re.compile(r"[a-z0-9]+")
STOPWORDS = frozenset(
    "a an the and or of to for in on with by from is are be this that it as at your you i me my we our "
    "use used using when user users asks ask skill skills can will should into any some please".split()
)


# Ugly but it works, don't refactor: this stemmer only handles plurals, so "running" and "run" never match.
# Search, lint and chat all depend on it, so changing it changes their results.
def stem(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokens(text: str) -> list[str]:
    return [stem(t) for t in _TOKEN.findall(str(text).lower())]


def content_tokens(text: str) -> list[str]:
    toks = tokens(text)
    kept = [t for t in toks if t not in STOPWORDS]
    return kept or toks
