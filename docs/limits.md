# What a pack can't change yet

These still need code. Roughly in order of how much they hold back a new game:

1. **How orders work.** Taxing, trading, spying, slander, capture and the rest are Python
   resolvers. A pack sets [what each gains and costs](orders.md), can remove any of them, and can
   [add its own](orders.md#your-own-orders), made of a fixed list of requirements, costs and
   effects. A new kind of effect, or an order that takes several turns, needs code. The bots in
   `simulate` don't use a pack's own orders.
2. **The set of systems.** A pack can [switch some off](settings.md) and set their numbers, but
   their steps are fixed: a leadership contest is always one d20 roll, and there are always five
   reputation tiers.
3. **Point-to-point maps only.** No hexes or drawn borders, and every faction sees the same
   province list.
4. **24 units per pack**, Discord's limit on command options.
5. **Names in code and database.** `clan`, `province`, `samurai` and `treasury_mon` stay as
   identifiers. Players never see them.
6. **One pack per bot, one bot per Discord server.**

## Adding a setting

1. Add it to `bot/game/settings.py` with a default, and read it in the rule with
   `game().captivity["my_setting"]` (or its own section).
2. List it with a comment in `games/norse/rules.yaml`, which new games are copied from.
3. If players should know it, use it in `bot/game/guides/`.
4. Run `python -m bot.game docs` and `python -m bot.game guides`.

A setting outside those sections, such as one for units or provinces, goes in
`bot/game/schema.py` instead. `validate` rejects anything that isn't listed there.

## Adding an effect

1. Add its name and description to `bot/game/effects.py`.
2. Add what players read to `bot/game/guide.py`.
3. Read it where the rule applies: `game().tech(knowledge_row, "my_effect")`, or `.building(...)`,
   `.officer(...)`, `.season_effect(...)`. `game().bonus("my_effect", knowledge=..., buildings=...,
   title=..., turn=...)` adds up all four, for an effect that several of them offer.
4. Use it in a pack, and run `python -m bot.game docs` to update `effects.md`.

To let packs use something new in [their own orders](orders.md#your-own-orders), add it to
`bot/game/custom.py` and apply it in `bot/cogs/_resolvers_custom.py`.

Never compare a tech level, title, season or building name directly in a rule. That works for one
game only.
