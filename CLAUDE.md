# CLAUDE.md

**HKCU SDK** — engine for play-by-Discord strategy games (Python 3.13, discord.py 2.4, PostgreSQL/asyncpg), extracted from sengoku-jidae. Single Discord guild, slash commands only.

## Game packs (read this first)

Everything specific to one game lives in `games/<name>/` and is read through `bot.game.game()`. Docs: `docs/game-pack.md`, `docs/map-format.md`, `docs/limits.md`.

- **Never hardcode a tech level, title, building, season, faction, terrain or price in a rule.** Ask for an effect: `game().tech(knowledge_row, "no_pillage")`, `.building(names, "tax_yield")`, `.officer(title, "leader_strength")`, `.season_effect(turn, "winter")`. To add one, see `docs/limits.md`.
- What an order gains and costs is the pack's: defaults are in `bot/game/orders.py`. In a resolver, call `OrderEffects.apply()` where the order succeeds and read odds and limits with `game().order("travel", "range")`; never write the number.
- A pack can add orders of its own (`custom_orders`, `bot/game/custom.py`). Their mission key isn't in `ORDERS` or `MISSION_RESOLVE_ORDER`: use `mission_order()` to go through every mission, and `game().custom_orders.get(mission)` to recognise one. One resolver, `_resolvers_custom.py`, handles them all; `custom_orders.py` makes their `/special` commands.
- An effect that techs, buildings, titles and seasons can all have is read with `game().bonus("trade_income", knowledge=..., buildings=..., title=..., turn=...)`.
- Other numbers (reputation, authority, captivity, contest, rebellion...) have defaults in `bot/game/settings.py` and are read as `game().captivity["escape_max"]`; for reputation use `game().rep("execution")`. List every new one in `games/norse/rules.yaml`, then run `python -m bot.game docs`.
- A pack can remove an order or a whole system. Check `game().has("captivity")` before a rule that needs one, and `game().allows("rally_peasants")` before mentioning an order.
- The admin site reads the pack from the `unit_types` and `pack_rules` tables, which the bot fills on startup (`bot/game/seed.py`).
- Units are the pack's too: use `game().levies`, `.elites`, `.siege_units`, `.fighters`, `.gun_units` and `.unit_name(key)`, never a unit key. Army and garrison rows come from `queries` with one key per unit; the database keeps them in a `units` JSONB column.
- Write messages in the engine's words (clan, Mon, Daimyo, Samurai...). `bot/game/vocab.py` swaps in the pack's words on the way out. Send anything a player wrote inside `with raw():`.
- `games/norse` is the example, the default and the full template for `python -m bot.game new`. `games/mars` is a second example in another style; `bot/game/templates/minimal` holds only required settings.
- `bot/game/schema.py` lists every setting a pack's YAML may have; `validate` rejects the rest. Settings in `settings.py`, `orders.py` and `effects.py` are included automatically; add any other there. `python -m bot.game docs` writes it to `schemas/` for editors.
- `simulate` plays bots (`bot/game/bots.py`) on the real resolvers; `battle` reuses the maths in `_resolvers_battles.py`. Change a battle rule and `tests/integration/test_simulation.py` checks both still agree.
- Tests run on `tests/packs/reference`, which holds the rule numbers they assert; use `use_pack("norse")` to prove a rule follows the pack.
- Sections below that quote numbers or names describe the reference pack.

- Every admin site server action (`admin/lib/actions/`) must start with `await requireRole("protected")` (or `"admin"` for accounts): actions are public endpoints. `admin/tests/actions-guard.test.ts` checks them all.
- The admin site's guides (`admin/content/rules_guide.md`, `user_guide.md`) are generated. Edit the templates in `bot/game/guides/` when a rule or command changes, then run `python -m bot.game guides`.

`python -m bot.game validate|info|preview|battle|simulate|seed|discord|new|guides|admin-invite|docs`

## Git Branching

- **`main`** — stable. Merge at most once per turn cycle.
- **`dev`** — integration branch. All fixes go here. Sync `dev` ← `main` after each main push.
- **Feature branches** — branch from `dev`, merge back to `dev`. Never branch from `main`.

Call out violations — Eric can't use GitHub protected branches on a personal account.

## Tech Stack

Python 3.13 · discord.py 2.4+ · asyncpg · aiohttp 3.9+ · pyyaml · uv · Docker Compose · pytest/pytest-asyncio · Playwright (map rendering)

## Repository Structure

```
main.py                    # entry point
games/                     # game packs (YAML + CSV)
config.yaml                # non-secret config (guild ID, admin IDs, channel IDs)
bot/
  core.py                  # GameBot (commands.Bot subclass)
  game/                    # pack loader, effects, validator, seeder, vocabulary, CLI
  config.py                # Config dataclass + load_config()
  checks.py                # require_admin(), require_unlocked() decorators
  services/
    db.py                  # asyncpg connection pool
    webhooks.py            # async HTTP POST via aiohttp
    namegen.py             # Japanese-style name generation
    queries/               # domain query modules (characters, armies, provinces, clans, etc.)
  cogs/
    resolvers.py           # /resolve — GameState + MISSION_RESOLVE_ORDER engine
    army_orders.py         # /army commands
    social_orders.py       # /social commands
    econ_orders.py         # /econ commands
    _order_base.py         # OrderBase — shared helpers (not auto-loaded)
    _resolvers_army.py     # army mission resolvers (not auto-loaded)
    _resolvers_econ.py     # econ mission resolvers (not auto-loaded)
    _resolvers_social.py   # social mission resolvers (not auto-loaded)
    _resolvers_battles.py  # battle resolution (not auto-loaded)
    _mapping.py            # map rendering: Playwright → PNG (not auto-loaded)
    _jail.py               # #jail threads, capture/execute odds, escape rules (not auto-loaded)
    _captivity_views.py    # capture/execute/prisoners/escape/recruit Discord panels (not auto-loaded)
    _membership.py         # /clan invite, /player clan, /clan titles panels; change_clan (not auto-loaded)
    tech_selection.py      # /tech-check — interactive tech tree via Discord buttons
    nudge.py               # background polling cog (deadline notifications)
    umpire.py              # Umpire Assist: forwards @Umpire pings; ❓ reaction → DeepSeek assessment
    [other cogs...]
tests/
  conftest.py              # make_mock_db() helper
  integration/             # real Postgres, thrown away afterwards (needs Docker)
  test_cog_*.py / test_queries_*.py / test_resolvers_*.py
```

Files prefixed `_` are shared helpers, not auto-loaded as cogs.

## Development

```bash
uv sync                                          # install deps
uv run pre-commit install                        # black check on commit
cp .github/hooks/pre-push .git/hooks/pre-push   # block accidental pushes to main
uv run pytest                                    # all tests (asyncio_mode = "auto")
uv run pytest tests/test_cog_army_orders.py -k "test_lead_army"
uv run pytest tests/integration                 # starts its own throwaway Postgres (Docker)
uv run python main.py                           # run locally
```

## Key Conventions

### Slash Command Pattern

Every command must defer immediately to avoid Discord's 3-second timeout. All responses are ephemeral.

```python
@app_commands.command(name="mycommand", description="...")
async def mycommand(self, interaction: discord.Interaction, ...):
    await interaction.response.defer(ephemeral=True)
    try:
        # do work
        await interaction.followup.send("...", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"Error: {e}", ephemeral=True)
```

### Decorators

```python
from bot.checks import require_admin, require_unlocked
# require_admin()    — checks against config.admin_user_ids
# require_unlocked() — blocks when self.bot.game_locked is True
```

### Bot Services

```python
self.bot.config       # Config dataclass
self.bot.db           # asyncpg pool
self.bot.webhooks     # WebhookService.post(url, dict) — raises RuntimeError on non-2xx
self.bot.github       # GitHubService (bug_report.py)
self.bot.game_locked  # bool from "game_state" table
```

### Query Modules

Prefer `bot/services/queries/` over raw `self.bot.db` in cogs:

```python
from bot.services import queries
char = await queries.characters.get_character(self.bot.db, discord_id)  # → dict | None
await queries.characters.update_character(self.bot.db, discord_id, mission="idle", location="Kyoto")
```

Modules: `characters`, `armies`, `provinces`, `clans`, `logs`, `queues`, `reference`, `knowledge`, `letters`, `game_state`. Pattern: `get_<entity>`, `get_all_<entity>`, `update_<entity>`, `upsert_<entity>`.

### Database Access (raw asyncpg)

```python
row   = await self.bot.db.fetchrow("SELECT ... WHERE x=$1", val)   # Record | None
rows  = await self.bot.db.fetch("SELECT ...", val)                  # list[Record]
val   = await self.bot.db.fetchval("SELECT COUNT(*) ...", val)
await self.bot.db.execute("UPDATE ...", v1, v2)
async with self.bot.db.acquire() as conn:
    async with conn.transaction():
        await conn.execute(...)  # multi-step writes
```

Use `$1, $2, …` placeholders. Records are read-only dicts. Never use string formatting in queries.

### Command Sync

Startup syncs to configured guild only (single-guild bot). Don't add global commands without updating `setup_hook()`.

### Config

Non-secrets in `config.yaml` (guild_id, admin_user_ids, channels per clan). Secrets via env vars.
Channel keys: `{clan}_orders`, `{clan}_team_chat`, `world_decs`, `graveyard`.

## Testing

- `make_mock_db(fetchrow=None, fetch=None, execute=None)` from `conftest.py` → `(mock_db, mock_conn)`. Use instead of hand-rolling AsyncMock pools.
- Mock all external deps in unit tests. Integration tests hit a real DB: each gets its own copy of the small game in `tests/integration/conftest.py`, so they need no cleanup, and a skipped one fails.
- Each `bot/` module should have a `tests/test_<module>.py`.

## Environment Variables

| Variable | Required | Description |
|----------|----------|-------------|
| `GAME_PACK` | No | Pack name under `games/`, or a path (default `norse`) |
| `DISCORD_BOT_TOKEN` | Yes | Discord bot token |
| `DATABASE_URL` | Yes | `postgresql://user:pass@host/db` |
| `GITHUB_TOKEN` | No | For `/bug-report` |
| `GITHUB_REPO` | No | `owner/repo` for issue creation |
| `DEEPSEEK_TOKEN` | No | Umpire Assist assessments (`umpire.py`); unset = ❓ replies "not configured" |

## OrderBase

Order cogs inherit from `bot.cogs._order_base.OrderBase`:

```python
# Core helpers:
await self._get_character(interaction)                        # → dict | None
await self._set_character_mission(discord_id, mission, location, order_meta="")
# ↑ returns a "replaced previous order" warning (or None). Inside an OrderBase app
#   command it is auto-posted after the command's reply (interaction_check ContextVar +
#   on_app_command_completion); View callbacks must send the returned warning themselves.
await self._check_faction_conflict(faction, mission, location, exclude_discord_id)
await self._get_own_capital(faction)                          # → str
await self._canonical_province_name(province)                 # → str | None
await self._resolve_target(interaction, target_name)          # → dict | None

# Autocomplete (use as @app_commands.autocomplete(param=OrderBase._method)):
_owned_provinces_autocomplete
_owned_controlled_provinces_autocomplete   # owned AND controlled
_controlled_provinces_autocomplete         # controlled but not owned
_coastal_owned_provinces_autocomplete
_all_provinces_autocomplete
_clan_armies_autocomplete
_army_connected_provinces_autocomplete
_besieging_armies_autocomplete
_province_armies_autocomplete
_clan_armies_same_province_autocomplete
_other_clans_autocomplete
_characters_autocomplete
_clan_capital_characters_autocomplete
_clan_members_without_mission_autocomplete
_buildings_autocomplete
_siege_works_provinces_autocomplete        # owned provinces with "Siege Works"
_laboratory_provinces_autocomplete         # owned provinces with "Laboratory"
_provinces_with_building_autocomplete
_levy_types_autocomplete
_foreign_visible_armies_autocomplete
```

Province adjacency: `province_connections` table (`province`, `connected_province`).

## Resolver Pattern

Resolution pipeline in `resolvers.py`:
1. `_apply_winter_attrition` — sets `state.winter` (blocks `move_army`)
2. Mission resolution via `MISSION_RESOLVE_ORDER`
3. `resolve_battles(cog, state)` — army-vs-army combat
4. `_check_pillage` — non-allied armies seize tax resources
5. `_post_resolution_checks` — prisoner channel sync, hostile presence, colocation

Resolver functions in `_resolvers_*.py` take `(cog, characters, state)` and return `(db_updates, log_lines)`. Add new missions there, register in `MISSION_RESOLVE_ORDER`, import in `resolvers.py`.

`GameState.winter` (bool) blocks `move_army`; river penalties come from `state.province_connections`.

### Transfer Command Pattern (`/econ transfer`)

Canonical cross-clan Mon command:
- Character `Location` = target clan capital at order time.
- `order_meta` = `"{target_clan};{amount}"` (split with `meta.split(";", 1)`).
- Resolver tracks `clan_mon_delta` for running balance across multiple same-turn transfers.
- On failure: posts to sender orders channel, character reset to `current_location`.
- If target clan missing from `state.clans` at resolve time: Mon is silently lost — validate target clan existence at order time (already done in the command).

### Capture, Execution & Prisoners (panels)

`/clan capture`, `/clan execute`, `/clan prisoners`, `/player escape` take no params — they open panels from `_captivity_views.py`. Panel buttons call `StatusCog` helpers (`_attempt_capture`, `_queue_execution`, `_cancel_execution`, `_release`, `_transfer_prisoner`, `_attempt_escape`) that re-validate and **return the message string**; test rules against those helpers.

- Target Authority is secret: panels show `_jail.min_chance_pct` (worst-case authority). Real rolls use `_jail.roll_threshold` (also used by `_process_execute_queue`). Only the umpire channel sees thresholds.
- Capture resolves instantly and writes a `capture_done` tombstone to `murder_queue`, enforcing one capture/execute attempt per target per turn. Cleared each resolution pass.
- Capture no longer zeroes Authority. Escape: `captured_resolves` (incremented each resolve in `_post_resolution_checks`) × `_jail.escape_rate(authority)` (5% + 1% per 10 Authority), max 80%; once per `game_state.current_year` via `last_escape_year`. Assists are a betrayal by non-Daimyo members of the **captor** clan (`escape_assists` table, `queries.captivity`; free, persistent, hidden from their Daimyo) and add `_jail.assist_bonus` up to +20% total; on a successful escape each assister is exposed in the captor's orders channel with `_jail.reveal_chance`. Guards (`escape_guard_mon`/`escape_guard_paid`) subtract 5% per 2 Mon; raising pays the difference now, `_renew_escape_guards` charges each resolve. Rescue: a prisoner's own-clan member with a pending `infiltrate_province` order on the province where they're held adds `_jail.rescue_bonus(authority)` (25 + 2×Authority, max +75; best infiltrator only); on success those infiltrators move to the escape destination and their order is cleared. Final = `_jail.escape_odds` (0–100). Every path that frees a prisoner resets `captured_resolves` and guards and clears assists; transfers reset guards and clear assists too.
- Revive: `/econ recruit-character` stores `order_meta = "revive:{discord_id}"`; `_revive_player` in `_resolvers_econ.py` restores them and swaps the Discord clan role (roles are authoritative for faction in `_sync_player_roles`).

### Jail Threads

One private thread per prisoner in a single `#jail` channel (config key `jail`, else found/created by name). `_jail.open_thread` (aliased as `resolvers._create_jail_thread`) reuses the prisoner's thread if it's in #jail, else creates one and archives the old. `_sync_jails` (run first in post-resolution syncs) moves prisoners to their captor's capital and syncs thread members (prisoner + active captors where held; non-roster members such as umpires are never removed). Threads auto-archive after 7 days; `sync_thread_members` unarchives (unless locked) before changing members, since Discord rejects member changes on archived threads.

### Prisoner Channel Sync

`_sync_prisoner_channels(state)` in `_post_resolution_checks`:
- Captured characters' `{faction}_team_chat` and `{faction}_orders` get restricted overwrites (no send, react, create threads).
- Active characters in same faction get stale overwrites removed (only if overwrite exists — avoids unnecessary DELETE API calls).
- Colocation overwrites in `_check_player_colocation`: captured included but with `send_messages=False`.
- Requires `members=True` intent (already set in `bot/core.py`).
- Between resolves: `ResolversCog._restrict_new_prisoner` mutes an instant `/clan capture` prisoner; `_sync_clan_change_access` (called by `change_clan` and revive) drops other clans' member overwrites, swaps letter threads and leaves the old clan's jail threads.

### Tech Selection

`/tech-check` → `check_and_prompt_all()` polls clans for unallocated tech points, sends Discord button interactions to Daimyo (or Shikibu Kyo) to pick a tech tree (Expansion, Development, Warfare, Piety, Learning). Loops until all points allocated.

## Incomplete / Stub Areas

- See `docs/limits.md` for what packs can't change yet.
- `_check_hostile_army_presence` is disabled pending rework.
- Defection with an army (rules Section 2) not implemented; plain defection works via `/clan invite` + `/player clan` (`bot/cogs/_membership.py`, `clan_invites` table cleared each resolve; `change_clan` swaps Discord roles since roles are authoritative).
