import random

from bot.game import game


def generate_name(parts: int = 3, separator: str = "-") -> str:
    """Return a random name such as "kage-yama-hiku" from the pack's names.txt."""
    words = sorted(set(game().name_words))
    if parts > len(words):
        raise ValueError(
            f"Cannot generate {parts}-part name from {len(words)} unique words"
        )
    return separator.join(random.sample(words, parts))
