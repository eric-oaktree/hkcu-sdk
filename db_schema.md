# Database Schema

PostgreSQL database for a Hegemon SDK game. All tables created by `migrations/versions/` in numbered order.

A new game's rows come from its pack: `python -m bot.game seed`. That also fills `provinces.map_x`, `provinces.map_y` (0–1 layout position), `clans.color` and `terrain_types.emoji`, which the admin map uses.

---

## `schema_migrations`

Tracks applied migration files so the migration runner can skip already-applied scripts.

| Column | Type | Description |
|--------|------|-------------|
| `filename` | TEXT PK | Migration filename (e.g. `001_initial_schema.sql`) |
| `applied_at` | TIMESTAMPTZ | When the migration was applied |

---

## `game_state`

Singleton row (enforced by `id BOOLEAN PRIMARY KEY DEFAULT TRUE`) holding global game state.

| Column | Type | Description |
|--------|------|-------------|
| `id` | BOOLEAN PK | Always `TRUE` — enforces single row |
| `current_turn` | INT | Current turn number (increments each resolution cycle) |
| `current_year` | INT | In-game year (starts at the pack's `start_year`) |
| `shogun_clan` | TEXT | Clan name currently holding the Shogun title |
| `locked` | BOOLEAN | When `TRUE`, player order commands are blocked (set during turn resolution) |
| `deadline_ts` | BIGINT | Unix timestamp for the current turn deadline; `NULL` if no deadline set |
| `deadline_24h_sent` | BOOLEAN | Whether the 24-hour reminder notification has been sent |
| `deadline_6h_sent` | BOOLEAN | Whether the 6-hour reminder notification has been sent |
| `deadline_1h_sent` | BOOLEAN | Whether the 1-hour reminder notification has been sent |
| `auto_res` | BOOLEAN | When `TRUE`, automated resolution pipeline runs after deadline lock |
| `res_scheduled_ts` | BIGINT | Unix timestamp when auto-resolution should fire; `NULL` if not scheduled |
| `res_started_ts` | BIGINT | Unix timestamp when the current resolution run started; `NULL` when none is running. Left set if the bot died mid-resolution |

---

## `clans`

One row per playable clan.

| Column | Type | Description |
|--------|------|-------------|
| `clan_name` | TEXT PK | Clan identifier (e.g. `"Oda"`) |
| `treasury_mon` | INT | Current Mon (currency) balance |
| `capital` | TEXT | Province name of the clan's capital |
| `order_channel_id` | TEXT | Discord channel ID where orders are submitted |
| `team_chat_id` | TEXT | Discord channel ID for the clan's team chat |
| `fortress_points` | INT | Accumulated fortress-building points |
| `gun_stockpile` | INT | Stockpile of firearms available for army recruitment |
| `letter_thread_id` | TEXT | Discord thread ID used for the clan's letter inbox |
| `levy_mode` | TEXT | Controls where bonus levies are deposited each turn: `'new_army'` (always create a new army) or `'largest_army'` (add to the largest existing army in the province) |
| `reputation_score` | INT | Clan reputation from -100 to 100. Tier thresholds: honorable ≥80, respected ≥30, neutral ≥-20, dishonorable ≥-61, pariah <-61 |
| `orders_channel_id` | BIGINT | Discord channel ID for the clan's orders channel; set when a ronin-created clan is founded |
| `team_chat_channel_id` | BIGINT | Discord channel ID for the clan's team chat; set when a ronin-created clan is founded |
| `discord_role_id` | BIGINT | Discord role ID for the clan; set when a ronin-created clan is founded |
| `eliminated` | BOOLEAN | `TRUE` if this clan has been eliminated (no armies, no controlled provinces) |

---

## `clan_relations`

Alliances, defensive pacts and wars between clans.

| Column | Type | Description |
|--------|------|-------------|
| `clan_a` | VARCHAR | One clan in the relation |
| `clan_b` | VARCHAR | The other clan |
| `state` | VARCHAR | `'allied'`, `'defensive_pact'` or `'at_war'` |
| `established_turn` | INT | Absolute turn the relation began |
| `alliance_milestone_awarded` | BOOLEAN | Whether the long-standing alliance bonus has been paid |
| `combats_fought` | INT | Battles fought during a war; gates the peace bonus |
| `declared_by` | VARCHAR | Clan that declared the war, used to identify the aggressor |

Primary key: `(clan_a, clan_b)`

---

## `diplo_queue`

Pending diplomacy changes queued for end-of-turn processing.

| Column | Type | Description |
|--------|------|-------------|
| `id` | SERIAL PK | Auto-incrementing row ID |
| `clan` | TEXT | Clan initiating the change |
| `target` | TEXT | Clan being targeted by the change |
| `change` | TEXT | Nature of the change (e.g. `"ally"`, `"break_alliance"`) |

---

## `pending_war_opportunities`

Tracks a one-turn window during which a clan bonded (allied or defensive-pact)
to one of two fresh war principals may declare war on the opposing principal
for free. Lapses (auto-breaking the bond at double penalty) if unexercised.

| Column | Type | Description |
|--------|------|-------------|
| `clan` | VARCHAR | Eligible clan who may exercise the opportunity |
| `ally_clan` | VARCHAR | Bonded clan whose relation with `clan` is at risk |
| `enemy_clan` | VARCHAR | Clan `clan` may declare war on for free |
| `bond_type` | VARCHAR | `allied` or `defensive_pact` — for messaging |
| `created_turn` | INTEGER | Absolute turn the opportunity was created |
| `expires_turn` | INTEGER | Absolute turn the opportunity lapses if unexercised |

Primary key: `(clan, ally_clan, enemy_clan)` — includes `enemy_clan` so a clan declaring war on two different targets in the same turn
doesn't collide (an ally can get two independent opportunities against two
enemies via the same bond).

---

## `characters`

Player characters (Discord users mapped to in-game characters).

| Column | Type | Description |
|--------|------|-------------|
| `discord_id` | TEXT PK | Discord user snowflake ID |
| `character_name` | TEXT | In-game character name |
| `faction` | TEXT | Clan this character belongs to |
| `location` | TEXT | Province where the character is currently ordered to go / mission target location |
| `mission` | TEXT | Active mission type (e.g. `"idle"`, `"lead_army"`, `"tax_province"`); `""` means no order submitted |
| `authority` | INT | Authority score — determines what actions the character can take |
| `score` | INT | Victory point score |
| `title` | TEXT | Character's title (e.g. `"Daimyo"`, `"Samurai"`) |
| `order_meta` | TEXT | Extra mission parameters serialized as a string (format varies by mission type) |
| `status` | TEXT | Character status: `'active'`, `'captured'`, or `'dead'` |
| `current_location` | TEXT | Province where the character physically is at the start of each turn (before orders resolve) |
| `capturing_clan` | TEXT | Clan that captured this character; `NULL` if not captured |
| `jail_thread_id` | TEXT | Discord thread ID for the character's jail thread; `NULL` if not captured |
| `used_rally_peasants` | BOOLEAN | `TRUE` if this ronin has already successfully founded a clan — prevents a second rebellion |

---

## `provinces`

One row per map province.

| Column | Type | Description |
|--------|------|-------------|
| `province_name` | TEXT PK | Province identifier |
| `province_owner` | TEXT | Clan that owns this province |
| `province_terrain` | TEXT | Terrain type (references `terrain_types.terrain_name`) |
| `rgo_type` | TEXT | Resource-gathering operation type — determines which buildings are available |
| `province_type` | TEXT | Classification (e.g. `"capital"`, `"normal"`) |
| `coastal` | BOOLEAN | Whether the province has a coastline (enables naval-related options) |
| `unit_produced_type` | TEXT | Unit type levied from this province |
| `tax_stockpile_current` | INT | Current Mon stockpile available to collect |
| `mon_bonus` | INT | Flat Mon bonus added to tax income |
| `tax_regen_per_turn` | INT | Mon regenerated to the stockpile each turn |
| `tax_stockpile_cap` | INT | Maximum Mon the stockpile can hold |
| `manpower_stockpile_current` | INT | Current manpower (levy units) available to raise |
| `levy_bonus` | INT | Flat manpower bonus added each turn |
| `manpower_regen_per_turn` | INT | Manpower regenerated to the stockpile each turn |
| `manpower_stockpile_cap` | INT | Maximum manpower the stockpile can hold |
| `building_cost_reduction` | INT | Percentage cost reduction applied to building construction here |
| `building_slot_1` … `building_slot_5` | TEXT | Up to five building slots; empty string means unoccupied |
| `controlled_by` | TEXT | Clan currently controlling the province (may differ from `province_owner` during occupation) |
| `region` | TEXT | Geographic region: `'North'`, `'Central'`, or `'South'` — used to route colocation channels to the correct Discord category |
| `fortress_no_retreat` | BOOLEAN | When `TRUE`, the battle resolver skips the fortress pre-check for this province — the defender cannot retreat into the fortress regardless of combat strength |

---

## `province_connections`

Adjacency graph for the map. Each undirected edge is stored as a single row with `province_a < province_b` ordering (conventional — always query both directions).

| Column | Type | Description |
|--------|------|-------------|
| `province_a` | TEXT | One endpoint of the connection |
| `province_b` | TEXT | The other endpoint |
| `mountain` | BOOLEAN | Whether the border crosses mountain terrain (movement penalty) |
| `has_river` | BOOLEAN | Whether the border crosses a river (combat penalty) |
| `has_crossing` | BOOLEAN | Whether there is a bridge/ford that negates the river penalty |

Primary key: `(province_a, province_b)`

---

## `fortress_status`

Fortress garrison and siege state for provinces that have a fortress. Only provinces with a fortress level > 0 have a row here.

| Column | Type | Description |
|--------|------|-------------|
| `province_name` | TEXT PK | References the province |
| `fortress_level` | INT | Current fortress upgrade level |
| `siege_timer` | INT | Turns elapsed under active siege |
| `siege_status` | TEXT | Current siege state (e.g. `""`, `"besieged"`) |
| `units` | JSONB | Garrison units: `{unit key: count}`, e.g. `(units->>'cavalry')::int`. Keys are in `unit_types`; a missing key is 0 |

---

## `armies`

Field armies belonging to clans. Each army has a name, location, and unit composition.

| Column | Type | Description |
|--------|------|-------------|
| `army_name` | TEXT PK | Unique army name |
| `location` | TEXT | Province where the army is currently stationed |
| `leader_id` | TEXT \| NULL | `discord_id` of the character leading this army; `NULL` for leaderless armies |
| `clan` | TEXT | Owning clan |
| `units` | JSONB | Units in the army: `{unit key: count}`, e.g. `(units->>'samurai')::int`. Keys are in `unit_types`; a missing key is 0 |
| `retreated` | BOOLEAN | Set to `TRUE` after the army retreats in battle; cleared at the start of the next resolution cycle |

---

## `unit_types`

The game pack's units. The bot refreshes it from `units.yaml` on every start; edits here are lost.

| Column | Type | Description |
|--------|------|-------------|
| `unit_key` | TEXT | Primary key; the key used in the `units` columns |
| `name` | TEXT | Name players see |
| `role` | TEXT | `levy`, `elite` or `siege` |
| `position` | INT | Order in `units.yaml` |
| `strength` | DOUBLE PRECISION | Combat strength of each unit |
| `terrain_strength` | JSONB | Strength on particular terrains, replacing `strength` |
| `paired_with` | TEXT | Unit key it gains +1 strength per pair with; empty for none |

---

## `clan_knowledge`

Tech tree and knowledge accumulation for each clan. One row per clan.

| Column | Type | Description |
|--------|------|-------------|
| `clan` | TEXT PK FK → clans | Owning clan |
| `knowledge` | INT | Unspent knowledge points available for tech allocation |
| `techs_unlocked` | INT | Total number of tech upgrades this clan has purchased |
| `tech_levels` | JSONB | Level reached in each tech tree, keyed by the tree's key in the pack's `techs.yaml`, e.g. `{"warfare": 2}`. A missing key is level 0. In SQL: `(tech_levels->>'warfare')::int` |

---

## `murder_queue`

Pending execute/capture orders awaiting end-of-turn resolution. Also holds tombstone rows for instant-resolve captures.

| Column | Type | Description |
|--------|------|-------------|
| `id` | SERIAL PK | Auto-incrementing row ID |
| `discord_id` | TEXT | `discord_id` of the character performing the action |
| `target_discord_id` | TEXT | `discord_id` of the target character |
| `secret` | BOOLEAN | Whether this is a secret (hidden) operation |
| `entry_type` | TEXT | `'execute'` for a queued execute order; `'capture_done'` for a tombstone left after an instant-resolved capture — the tombstone prevents duplicate targeting within the same turn |

Cleared in full at the start of each turn's resolution pass.

---

## `rally_peasants_progress`

Tracks each ronin's accumulated agitation progress toward founding a new clan. One row per ronin; province field resets the count when the ronin moves.

| Column | Type | Description |
|--------|------|-------------|
| `discord_id` | TEXT PK | Discord ID of the ronin |
| `province` | TEXT | Province where attempts are being made; changing province resets `attempt_count` to 0 |
| `attempt_count` | INT | Number of successful agitation attempts made in this province so far |

Required attempts by controlling clan tier: neutral = 3, dishonorable = 2, pariah = 1, uncontrolled = 1.
Row is deleted when the rebellion succeeds or when the ronin is captured by a counterspy.

---

## `letters`

Clan-to-clan diplomatic letters submitted via `/letter` and delivered at end-of-turn.

| Column | Type | Description |
|--------|------|-------------|
| `id` | SERIAL PK | Auto-incrementing letter ID |
| `sender_discord_id` | TEXT | Discord ID of the sending character |
| `sender_character` | TEXT | Display name of the sender |
| `sender_title` | TEXT | Title of the sender at time of writing |
| `sender_clan` | TEXT | Clan of the sender |
| `recipient_clan` | TEXT | Clan receiving the letter |
| `content` | TEXT | Letter body |
| `created_at` | TIMESTAMPTZ | When the letter was submitted |
| `status` | TEXT | `'pending'` until delivered; `'sent'` after delivery |

---

## `building_types`

Reference table of all buildable structures. Populated at setup, not modified during play.

| Column | Type | Description |
|--------|------|-------------|
| `building_key` | TEXT PK | Internal identifier (e.g. `"castle"`) |
| `name` | TEXT | Display name shown to players |
| `effect` | TEXT | Description of the building's gameplay effect |
| `building_type` | TEXT | Category of building |
| `resource_locked` | TEXT | RGO type required for the province to construct this building (`""` means no restriction) |
| `cost` | INT | Mon cost to construct |
| `tech_locked` | BOOLEAN | Whether a tech unlock is required before this building is available |
| `coastal_locked` | BOOLEAN | Whether the province must be coastal to build this |

---

## `terrain_types`

Reference table of terrain modifiers for combat. Populated at setup.

| Column | Type | Description |
|--------|------|-------------|
| `terrain_name` | TEXT PK | Terrain identifier (e.g. `"mountains"`, `"plains"`) |
| `base_attack_power` | INT | Modifier applied to attacking combat strength in this terrain |
| `base_defend_power` | INT | Modifier applied to defending combat strength in this terrain |

---

## `titles`

Valid character title values. Populated at setup; used for validation and autocomplete.

| Column | Type | Description |
|--------|------|-------------|
| `title_name` | TEXT PK | Title string (e.g. `"Daimyo"`, `"Samurai"`, `"Shikibu Kyo"`) |

---

## `mission_log`

Append-only audit log of every mission order submitted each turn.

| Column | Type | Description |
|--------|------|-------------|
| `id` | SERIAL PK | Auto-incrementing log entry ID |
| `discord_id` | TEXT | Character's Discord ID |
| `character_name` | TEXT | Character name at time of logging |
| `faction` | TEXT | Clan at time of logging |
| `location` | TEXT | Mission target location |
| `mission` | TEXT | Mission type |
| `title` | TEXT | Character title at time of logging |
| `order_meta` | TEXT | Extra mission parameters |
| `year` | INT | In-game year |
| `turn` | INT | Turn number |
| `logged_at` | TIMESTAMPTZ | Wall-clock time the log entry was written |

---

## `character_log`

Per-turn stat snapshot for each character. One row per character per turn, written during resolution.

| Column | Type | Description |
|--------|------|-------------|
| `id` | SERIAL PK | Auto-incrementing log entry ID |
| `discord_id` | TEXT | Character's Discord ID |
| `character_name` | TEXT | Character name at time of logging |
| `year` | INT | In-game year |
| `turn` | INT | Turn number |
| `authority` | INT | Authority score at end of resolution |
| `authority_delta` | INT | Change in authority this turn |
| `mon_earned` | INT | Mon earned this turn |
| `buildings_built` | INT | Buildings constructed this turn |
| `knowledge_gained` | INT | Knowledge points gained this turn |
| `units_killed` | INT | Enemy units killed this turn |
| `battles_won` | INT | Battles won this turn |
| `units_lost` | INT | Friendly units lost this turn |
| `battles_lost` | INT | Battles lost this turn |
| `logged_at` | TIMESTAMPTZ | Wall-clock time the log entry was written |

---

## `clan_log`

Per-turn stat snapshot for each clan. One row per clan per turn, written during resolution.

| Column | Type | Description |
|--------|------|-------------|
| `id` | SERIAL PK | Auto-incrementing log entry ID |
| `clan` | TEXT | Clan name |
| `year` | INT | In-game year |
| `turn` | INT | Turn number |
| `mon` | INT | Treasury balance at end of resolution |
| `provinces` | INT | Number of provinces owned |
| `armies` | INT | Number of active field armies |
| `units` | INT | Total unit count across all armies |
| `knowledge` | INT | Total knowledge accumulated |
| `battles` | INT | Battles fought this turn |
| `kills` | INT | Enemy units killed this turn |
| `letters_sent` | INT | Letters sent this turn |
| `letters_received` | INT | Letters received this turn |
| `guns` | INT | Firearm stockpile at end of resolution |
| `murders` | INT | Successful executions/captures this turn |
| `logged_at` | TIMESTAMPTZ | Wall-clock time the log entry was written |

---

## `admin_users`

Web admin panel users (separate from Discord-based player auth).

| Column | Type | Description |
|--------|------|-------------|
| `id` | SERIAL PK | Auto-incrementing user ID |
| `username` | TEXT UNIQUE | Login username |
| `password_hash` | TEXT | Bcrypt hash of the user's password |
| `role` | TEXT | Access level: `'super_admin'`, `'admin'`, or `'player'` |
| `must_change_pw` | BOOLEAN | Forces a password change on next login when `TRUE` |
| `created_at` | TIMESTAMPTZ | Account creation timestamp |

---

## `invite_codes`

One-time invite codes for registering new admin panel accounts.

| Column | Type | Description |
|--------|------|-------------|
| `code` | TEXT PK | The invite code string |
| `created_by` | INT FK → admin_users | Admin who generated the code |
| `used_by` | INT FK → admin_users | Account that redeemed the code; `NULL` if unused |
| `role` | TEXT | Role granted to the account that uses this code |
| `used_at` | TIMESTAMPTZ | When the code was redeemed; `NULL` if unused |
| `expires_at` | TIMESTAMPTZ | Expiry time; `NULL` means no expiry |
| `created_at` | TIMESTAMPTZ | When the code was generated |
