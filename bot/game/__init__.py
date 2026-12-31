"""Game packs: everything that makes one game different from another."""

from bot.game.pack import (  # noqa: F401
    ELITE_SLOT,
    LEVY_SLOTS,
    SIEGE_SLOT,
    TECH_SLOTS,
    UNIT_SLOTS,
    GamePack,
    PackError,
    game,
    load_pack,
    pack_path,
    use_pack,
)
