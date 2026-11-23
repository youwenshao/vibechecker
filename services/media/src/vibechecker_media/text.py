from __future__ import annotations

import re
import unicodedata

_WORDS = re.compile(r"[^\W_]+(?:'[^\W_]+)*", re.UNICODE)
_LEXICAL = re.compile(r"[^\W_]+(?:[.’'/_-][^\W_]+)*|[+−=<>*/^%±×÷√≤≥\-]")
_FILLERS = frozenset({"um", "uh", "er", "erm", "ah"})


def normalized_words(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold().replace("’", "'")
    return _WORDS.findall(normalized)


def guarded_cleanup(raw: str, proposed: str) -> str:
    """Allow punctuation edits and deletion of known filler tokens in order."""
    if not proposed.strip():
        return raw
    candidate = iter(_LEXICAL.findall(proposed.replace("’", "'")))
    next_token = next(candidate, None)
    for token in _LEXICAL.findall(raw.replace("’", "'")):
        if token == next_token:
            next_token = next(candidate, None)
        elif token not in _FILLERS:
            return raw
    return proposed.strip() if next_token is None else raw
