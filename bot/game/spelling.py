"""Suggest the word an author probably meant."""

from __future__ import annotations

from difflib import get_close_matches


def did_you_mean(word, known) -> str:
    """The end of an error message: ``; did you mean 'treasury'?``, or nothing."""
    by_case = {str(k).lower(): str(k) for k in known}
    close = get_close_matches(str(word).lower(), by_case, n=1, cutoff=0.6)
    return f"; did you mean {by_case[close[0]]!r}?" if close else ""
