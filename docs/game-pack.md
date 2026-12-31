# Game packs

New to this? Start with the [tutorial](tutorial.md).

A pack is a folder in `games/`. `GAME_PACK` picks one by name, or by path if it contains
a `/`. The default is `norse`.

```
games/mygame/
  game.yaml          name, calendar, titles, regions, wording
  rules.yaml         combat, prices, terrain, province types, trade partners
  units.yaml         levies, elites and siege units
  techs.yaml         any number of tech trees
  buildings.yaml
  factions.yaml
  names.txt          words for army names, one per line, at least 20
  rules.md           house rules for Umpire Assist
  map/provinces.csv, map/connections.csv      see map-format.md
```

## Commands

All start with `uv run python -m bot.game`. `--help` after any of them lists its options.

| Command | What it does |
|---|---|
| `new mygame` | Copies a template. Asks for the name, factions and systems, or takes `--name`, `--factions`, `--without` and `--minimal`. With factions, it draws an even map for them |
| `validate mygame` | Lists every mistake, with its file and line, and suggests the word you meant. Run it after every edit |
| `preview mygame` | Writes `previews/mygame.html`: the map, the factions at the start and the player guides. `--open` shows it in your browser |
| `battle mygame "Raiders 10, Huscarls 2" "Bondi 12"` | The odds of a battle, over every roll of the dice. Takes `--terrain`, `--river`, `--sea` and techs |
| `simulate mygame` | Bots play 40 games and the report shows whether the start is fair. Takes `--games`, `--years` and `--players` |
| `info mygame` | Who starts where |
| `guides mygame` | Writes the admin site's player guides |

`simulate` resolves turns with the bot's own code, on a throwaway Postgres that it starts in
Docker and removes. `--database URL` uses a server of yours instead: it only gets new
databases, which are dropped again. The bots attack, build, trade and research, but don't
make alliances, spy, assault fortresses or bluff. Trust them on starting positions, not on
strategy.

`battle` leaves out sieges and allied armies.

## Help from your editor

The first line of each YAML file names a schema in `schemas/`. Editors that support it complete
settings, explain them and mark mistakes as you type. In VS Code, install the *YAML* extension
by Red Hat; JetBrains editors understand it as they are.

## Player guides

`python -m bot.game guides mygame` writes the rules and bot guides that the admin site
shows at `/` and `/bot`. Run it whenever the pack changes, then rebuild the site.

The guides take their tables, prices, names and commands from the pack, and leave out
rules it doesn't use. To change the wording, edit the templates in `bot/game/guides/`,
not the files in `admin/content/`. Write them in the engine's words, as in bot messages.

Umpire Assist reads the same rules guide, generated from the running pack, plus your
`rules.md`. Put only house rules there: rulings, conduct, anything run by hand. They win
where the two differ. Players don't see `rules.md`, so publish house rules yourself.

## Effects

Packs contain no code. Techs, buildings, titles and seasons carry **effects**: named
rules with a number.

```yaml
3: {winter_loss_reduction: 0.15, cross_mountains: 1}
```

The engine adds up an effect from all its sources and applies it. If nothing in your
pack grants an effect, that rule doesn't exist in your game. This is how you move a perk
to another tree, split it over levels, or drop it. [effects.md](effects.md) lists them all.

A second copy of a building in one province adds nothing, except for `guns_per_turn`.

## game.yaml

| Setting | Meaning |
|---|---|
| `name`, `setting` | Shown in the CLI and given to Umpire Assist |
| `rules_guide` | Optional path from the repo root to the house rules. Default: `rules.md` in the pack |
| `calendar.start_year` | First year |
| `calendar.timezone` | Time zone of deadlines, such as `Europe/Oslo`. Default: `America/New_York` |
| `calendar.seasons` | In order: `name`, `turns`, `effects`. Their turns add up to a year |
| `titles.leader`, `titles.supreme` | Faction leader, and the single ruler of the realm (not needed with `systems.supreme` off) |
| `titles.officers` | `name`, `requires` (one tech level), `effects` |
| `regions` | Region name → the `config.yaml` channel key of its Discord category |
| `npc_factions` | Factions hidden from player lists |
| `terms` | Wording, below |

A year's length also sets when an alliance counts as long-standing and how often peace
streaks pay out. Give one season `consolidate`, or conquered provinces never become owned.

### Wording

The engine's messages use its own words (clan, Mon, Daimyo, Samurai and so on). The bot
swaps in yours in messages, buttons,
and command names and descriptions, so `/army hire-samurai` becomes `/army hire-huscarls`.
What players write in letters is left alone.

Titles, units, techs, the winter season and special buildings (fortress, seat, wharf,
siege works, laboratory) are swapped automatically. List the rest under `terms`:

```yaml
terms:
  Mon: Silver
  clan: hold
  Shogunate: High Seat
```

Case and a plural *-s* are handled for you. A replacement can't contain a word that is
itself replaced. Matching is by whole word, so a character called "Clan Mac" would be
changed too.

## rules.yaml

Everything you can set is in this file, and the example lists all of it. You never have to
edit code to change a number.

In `combat`, `economy` and `characters`, the settings without a comment in the example are
required. All others have a default, so you can leave them out. [settings.md](settings.md)
lists them with their defaults:

| Section | What it decides |
|---|---|
| `systems` | Which whole systems the game has: guns, the supreme title, prisoners, reputation and rebellion |
| `authority`, `reputation`, `diplomacy` | What war, peace, battles, alliances and executions change |
| `captivity` | Odds of capture, execution and escape, and the price of guards |
| `contest`, `rebellion` | Claiming the leadership, and founding a faction |

Switching a system off removes its commands and its rules in the player guides. Decide before
the game starts: turning `captivity` off while someone is a prisoner leaves them stuck.

The less obvious required settings:

| Setting | Meaning |
|---|---|
| `combat.die` | Both sides roll 1 to this |
| `combat.retreat_recovery` | Share of its size a routed army needs in reinforcements |
| `combat.elite_support_rate`, `_cap` | Strength per `levies_per_support` basic units, up to the cap for each elite |
| `combat.winter_loss_rate` | Share of units lost each winter turn |
| `combat.move_range` | Provinces per move order through any territory |
| `economy.building_slots` | Per province, before tech. The most is 5 |

Battle damage is `round((terrain modifier + river modifier + roll) / 100 × strength)`, so
a bigger die makes battles bloodier as well as more random.

`orders` is optional. It sets what each order gains and costs, along with its odds and limits:

```yaml
orders:
  require_presence: true
  travel: {authority: 0, mon: -1, range: 3}
  tax_province: {reputation: -1}
  infiltrate_province: {capture_chance: 10}
```

Set an order to `false` to remove it from the game: `slander_opponent: false`.

Any order can change `authority`, `reputation`, `knowledge` and `mon`. Anything you leave out
keeps its default. [orders.md](orders.md) lists every order, setting and default. Restart the bot
after a change: some command options are fixed at startup.

To add an order of your own, describe it under `custom_orders`. It takes requirements, a price,
a chance of success and what it changes:

```yaml
custom_orders:
  hold_a_blot:
    name: Hold a Blót
    description: Feast and sacrifice for the favour of the gods.
    requires: {building: Grove}
    cost: {mon: 3}
    gains: {authority: 2}
```

Players give it with `/special hold-a-blot`, and it appears in the player guides. The full list of
what you can combine is in [orders.md](orders.md#your-own-orders). If you remove one during a
game, characters who had it planned lose the order.

| Setting | Meaning |
|---|---|
| `orders.travel.range` | Most provinces a character can travel in a turn, or `unlimited` (default). Every border counts as one step, mountains included. It limits only the Travel order, so use it with `require_presence`: otherwise other orders still move characters any distance |
| `orders.require_presence` | `false` (default): an order moves the character to where it takes place. `true`: the character must already be there, by a Travel order on an earlier turn, or the order is refused. `letter`: the character stays put, and can act where they are or send the order by letter to a province within `letter_range` |
| `orders.letter_range` | With `require_presence: letter`, how many provinces away an order by letter can reach, or `unlimited` (default). Every border counts as one step, mountains included |

With `require_presence`, orders run from the capital need the character at the capital, and
leading an army needs them where the army is. New players start in their capital. Turning it
on during a game cancels pending orders from characters who are elsewhere.

Some orders are always given in person, even with `letter`: Lead Army, Assault Management,
Sally Out, Firearm Drill, Infiltrate Province, Counterspy, Claim Daimyo and Rally Peasants.
They put the character at the head of an army or in danger where they act.

- `terrain`: `attack`, `defend` and `emoji` for each type.
- `fortress_levels`: numbered from 1. `attack` and `defend` replace the terrain's in an assault.
- `province_types`: `regen`, `cap`, `urban`, and `free_elite_at` (levy size that earns a free
  elite, with the tech). `urban` types get the urban effects. Put the basic type last.
- `start_units`: units per province type at the start. Unowned provinces get them as
  neutral garrisons, hostile to everyone.
- `trade_partners`: powers off the map, with `mon`, `knowledge`, `rep` and `guns_allowed`.
- `reputation_tiers`: the lowest score for each. Keep the five names and relabel them in `terms`.

## units.yaml

Add as many units as you like, up to 24 in all. Each has a key of your choice (lowercase
letters, digits and underscores), a `name` players see, and a `role`:

```yaml
units:
  militia: {name: Militia, role: levy, strength: 1}
  riders: {name: Riders, role: levy, strength: 1, terrain_strength: {Plains: 2}, breaks_ties: true}
  guard: {name: House Guard, role: elite, strength: 2}
  champions: {name: Champions, role: elite, strength: 4, cost: 12, cost_supreme: 9}
  rams: {name: Rams, role: siege}
  towers: {name: Siege Towers, role: siege, cost: 20, siege_power: 2}
casualty_order: [militia, riders, guard, champions]
winter_order: [militia, riders]
```

| Role | What it does |
|---|---|
| `levy` | Raised from provinces: the first one listed where no building says otherwise, the others where a building has that `unit`. At least one |
| `elite` | Bought, and paid 1 money each winter turn or lost. Each fights better with levies around it. The first one listed is hired by default and is the one buildings and techs give for free. At least one |
| `siege` | Lowers fortress levels and is used up. Doesn't fight. Optional |

With several elites, siege units or gun units, the order asks which one.

| Setting | For | Meaning |
|---|---|---|
| `strength` | levy, elite | Strength of each one |
| `terrain_strength` | levy, elite | Replaces `strength` on a terrain |
| `paired_with` | levy, elite | +1 strength for each pair with that unit |
| `breaks_ties` | levy, elite | When equal armies meet on a border, the one with more of these wins |
| `uses_guns` | levy | Made with Firearm Drill from other levies, 1 gun each |
| `cost`, `cost_supreme` | elite, siege | Price, and an elite's price when the supreme faction rallies it. Without them, `economy.elite_cost`, `elite_cost_supreme` and `siege_weapon_cost` in `rules.yaml`. With only `cost`, both prices are that |
| `siege_power` | siege | Fortress levels each one takes off (default 1) |

`casualty_order` must list every levy and elite. Units missing from `winter_order` survive
winter. Messages about elites in general use the unit's name when there is one, and "Elites"
when there are several; change that with `Samurai` under `terms`.

Don't rename or remove a key during a game: armies are stored under it.

## techs.yaml

Add as many trees as you like. Each has a key of your choice (lowercase letters, digits and
underscores), a `name` players see, an `emoji` and `levels`:

```yaml
trees:
  sea_lore:
    name: Sea Lore
    emoji: "🌊"
    levels:
      1: {friendly_move_range: 1}
```

Up to 25 trees show as buttons when a faction picks a tech, and more (125 at most) as menus.
Don't rename or remove a key during a game: levels are stored under it. Number levels from 1, with `{}` for a level that only unlocks something.
Buildings and titles state their own requirement, such as `requires: {learning: 1}`.
`breakpoints` are the knowledge totals for the 1st, 2nd, 3rd... advance in any tree.

## buildings.yaml

| Setting | Meaning |
|---|---|
| `type` | `Universal` (default), a province type, or `RGO`: only where `resource` is found |
| `cost` | Defaults to `default_cost` |
| `requires` | One tech level |
| `unit` | Levy the province raises. One such building fits in a province |
| `effects`, `description` | What it does, and what players are told |

Exactly one building needs the `fortress` effect. Fortresses don't use a building slot.

## factions.yaml

`color` as `#rrggbb`, `capital` (a province it owns) and `treasury`. Starting provinces are
in the map file.
