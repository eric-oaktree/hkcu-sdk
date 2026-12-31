"""The effect vocabulary: every rule hook the engine offers to a game pack.

A pack never contains code. It attaches *effects* (name → number) to tech
levels, buildings, officer titles and seasons, and the engine asks for the total
of an effect wherever the rule applies. An effect a pack never uses is a rule
that does not exist in that game.

Adding a hook: add it here, read it in the engine with ``game().tech(...)``,
``.building(...)``, ``.officer(...)`` or ``.season_effect(...)``, and run
``python -m bot.game docs`` to refresh docs/effects.md. Effects several of them offer
are read with ``game().bonus(...)``, which adds them up.
"""

from __future__ import annotations

# name → description. "flag" effects are on when the total is above zero.
TECH_EFFECTS: dict[str, str] = {
    "building_discount": "Money off every building the faction constructs.",
    "character_slots": "Extra characters the faction may have.",
    "friendly_move_range": "Extra provinces per move order, through friendly territory only.",
    "stockpile_cap": "Tax and manpower stockpile cap, every province.",
    "urban_regen": "Tax and manpower regeneration in urban provinces.",
    "capital_regen": "Tax and manpower regeneration in the capital.",
    "capital_stockpile_cap": "Tax and manpower stockpile cap in the capital.",
    "capital_free_levies": "Free levies raised in the capital each turn.",
    "urban_building_slots": "Extra building slots in urban provinces (5 slots at most).",
    "administrate_province": "Flag. Unlocks collecting tax and levies in one order.",
    "recruit_character": "Flag. Unlocks recruiting new characters.",
    "unlimited_letters": "Flag. Every letter is delivered, not one per turn.",
    "bribe_army": "Flag. Unlocks bribing hostile armies.",
    "bribe_immunity": "Flag. The faction's led armies can't be bribed.",
    "buy_guns": "Flag. Guns may be bought on gun-selling trade routes.",
    "cross_mountains": "Flag. Armies may cross mountain borders.",
    "winter_loss_reduction": "Fraction taken off the winter loss rate (0.15 = 15 points).",
    "leader_strength": "Extra combat strength from a battle leader.",
    "elite_support_rate": "Extra strength per 3 basic units supporting elites.",
    "elite_support_cap": "Extra cap on that bonus, per elite unit.",
    "free_elite_on_recruit": "Flag. A large enough levy also yields one elite.",
    "unlimited_garrison": "Flag. Fortresses have no garrison limit.",
    "siege_turns": "Extra turns a fortress holds out.",
    "no_pillage": "Flag. The faction's provinces can't be pillaged.",
    "fortress_points": "Fortress Points gained each turn.",
    "gun_recovery": "Average fraction of guns recovered from battle spoils.",
    "construction_knowledge": "Knowledge gained per building constructed.",
    "tax_yield": "Extra money each time one of the faction's provinces is taxed.",
    "levy_bonus": "Extra units each time the faction raises levies.",
    "trade_income": "Extra money from every trade mission.",
    "trade_knowledge": "Extra knowledge from every trade mission.",
    "research_knowledge": "Extra knowledge from every research order.",
    "research_income": "Money from every research order.",
    "elite_discount": "Money off each elite unit hired.",
    "income": "Money each turn.",
    "knowledge_per_turn": "Knowledge each turn.",
    "reputation_per_turn": "Reputation each turn.",
    "vision_range": "Extra provinces from its own land at which the faction sees armies.",
    "spy_defense": "Added to the chance in 100 of catching, and of killing, spies who "
    "infiltrate the faction's provinces.",
}

BUILDING_EFFECTS: dict[str, str] = {
    "tax_yield": "Extra money each time the province is taxed.",
    "regen": "Tax and manpower regeneration per turn.",
    "tax_cap": "Tax stockpile cap.",
    "manpower_cap": "Manpower stockpile cap.",
    "levy_bonus": "Extra units each time levies are raised.",
    "building_discount": "Money off other buildings in the province.",
    "trade_income": "Extra money from a trade mission run here.",
    "trade_knowledge": "Extra knowledge from a trade mission run here.",
    "trade_levies": "Flag. A trade mission here also raises one levy.",
    "research_knowledge": "Extra knowledge from researching here.",
    "research_income": "Money from researching here.",
    "elite_discount": "Money off each elite unit hired here.",
    "guns_per_turn": "Guns made each turn.",
    "construction_reputation": "Reputation gained when it is built.",
    "siege_works": "Flag. Allows producing siege weapons here.",
    "laboratory": "Flag. Allows converting money into knowledge here.",
    "seat": "Flag. Moves the capital here, one per faction, pays passive income, "
    "and blocks bribery and rebellion in the province.",
    "fortress": "Flag. This is the fortress: own slot, levels, garrison and sieges.",
    "income": "Money each turn.",
    "knowledge_per_turn": "Knowledge each turn.",
    "reputation_per_turn": "Reputation each turn.",
    "fortress_points": "Fortress Points each turn.",
    "defense": "Added to the terrain modifier of the province's controller when "
    "defending it in a field battle. Assaults on a fortress don't count.",
    "siege_turns": "Extra turns a fortress here holds out.",
    "no_pillage": "Flag. The province can't be pillaged.",
    "winter_loss_reduction": "Fraction taken off the winter loss rate of the "
    "controller's armies and garrison here (0.15 = 15 points).",
    "spy_defense": "Added to the chance in 100 of catching, and of killing, spies who "
    "infiltrate the province.",
}

# Buildings with these pay the owner every turn, while it also controls the province.
PER_TURN = ("income", "knowledge_per_turn", "reputation_per_turn", "fortress_points")

OFFICER_EFFECTS: dict[str, str] = {
    "leader_strength": "Extra combat strength when leading. Preferred as battle leader.",
    "tax_knowledge": "Knowledge gained when taxing or administrating.",
    "research_income": "Money gained when researching.",
    "choose_tech": "Flag. May allocate tech advances, like the faction leader.",
    "tax_yield": "Extra money when taxing or administrating.",
    "levy_bonus": "Extra units when recruiting levies or administrating.",
    "building_discount": "Money off buildings they construct.",
    "trade_income": "Extra money from trade missions they lead.",
    "trade_knowledge": "Extra knowledge from trade missions they lead.",
    "research_knowledge": "Extra knowledge when researching.",
    "elite_discount": "Money off each elite unit they hire.",
    "authority_per_turn": "Authority gained each turn, before `authority.decay`.",
}

SEASON_EFFECTS: dict[str, str] = {
    "tax_yield": "Extra money each time a province is taxed.",
    "levy_bonus": "Extra units each time levies are raised.",
    "building_discount": "Money off every building.",
    "winter": "Flag. Attrition, elite upkeep, no movement, recruiting or retreat.",
    "consolidate": "Flag. At the end of the season, controlled provinces become owned.",
    "trade_income": "Extra money from trade missions.",
    "trade_knowledge": "Extra knowledge from trade missions.",
    "research_knowledge": "Extra knowledge from researching.",
    "research_income": "Money from researching.",
    "elite_discount": "Money off each elite unit hired.",
}
