# What a pack can't change yet

These still need code. Roughly in order of how much they hold back a new game:

1. **The orders themselves.** Taxing, trading, spying, slander, capture and the rest are Python
   resolvers. An order can't be switched off, though it can be put out of reach: with no
   gun-selling partner and no gun building, nobody gets guns.
2. **The admin site.** Its map and units follow the pack. Its page titles, and the support and
   leader figures in `admin/lib/army-cs.ts`, are still the original game's.
3. **Point-to-point maps only.** No hexes or drawn borders, and every faction sees the same
   province list.
4. **Numbers still in code:** score and reputation changes for each action, escape and capture
   odds (`bot/cogs/_jail.py`), rebellion (`_resolvers_social.py`), authority gains, elite upkeep,
   elites per hire order (3, or 5 for the supreme faction), knowledge conversion (3 to 1), and
   the supreme faction's 10% trade tribute.
   One pack has at most 24 units (Discord's limit on command options).
5. **Names in code and database.** `clan`, `province`, `samurai` and `treasury_mon` stay as
   identifiers. Players never see them.
6. **One pack per bot, one bot per Discord server.**

## Adding an effect

1. Add its name and description to `bot/game/effects.py`.
2. Add what players read to `bot/game/guide.py`.
3. Read it where the rule applies: `game().tech(knowledge_row, "my_effect")`, or `.building(...)`,
   `.officer(...)`, `.season_effect(...)`.
4. Use it in a pack, and run `python -m bot.game docs` to update `effects.md`.

Never compare a tech level, title, season or building name directly in a rule. That works for one
game only.
