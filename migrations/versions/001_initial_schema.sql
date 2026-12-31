-- The whole schema for a new game. Add later changes as 002_<name>.sql and so on.
-- See db_schema.md for what each column means.

CREATE TABLE IF NOT EXISTS schema_migrations (
    filename   TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS game_state (
    id           BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (id),
    current_turn INT NOT NULL DEFAULT 1,
    current_year INT NOT NULL DEFAULT 1560,
    shogun_clan  TEXT NOT NULL DEFAULT '',
    locked       BOOLEAN NOT NULL DEFAULT FALSE,
    deadline_ts       BIGINT,
    deadline_24h_sent BOOLEAN NOT NULL DEFAULT FALSE,
    deadline_6h_sent  BOOLEAN NOT NULL DEFAULT FALSE,
    deadline_1h_sent  BOOLEAN NOT NULL DEFAULT FALSE,
    auto_res          BOOLEAN NOT NULL DEFAULT FALSE,
    res_scheduled_ts  BIGINT,
    res_started_ts    BIGINT
);
INSERT INTO game_state DEFAULT VALUES ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS clans (
    clan_name        TEXT PRIMARY KEY,
    treasury_mon     INT NOT NULL DEFAULT 0,
    capital          TEXT NOT NULL DEFAULT '',
    order_channel_id TEXT NOT NULL DEFAULT '',
    team_chat_id     TEXT NOT NULL DEFAULT '',
    fortress_points  INT NOT NULL DEFAULT 0,
    gun_stockpile    INT NOT NULL DEFAULT 0,
    letter_thread_id TEXT NOT NULL DEFAULT '',
    levy_mode        TEXT NOT NULL DEFAULT 'new_army',
    reputation_score INT NOT NULL DEFAULT 0,
    orders_channel_id    BIGINT,
    team_chat_channel_id BIGINT,
    discord_role_id      BIGINT,
    eliminated       BOOLEAN NOT NULL DEFAULT FALSE,
    consecutive_peace_turns INT NOT NULL DEFAULT 0,
    color            TEXT
);

CREATE TABLE IF NOT EXISTS clan_relations (
    clan_a           VARCHAR NOT NULL,
    clan_b           VARCHAR NOT NULL,
    state            VARCHAR NOT NULL,
    established_turn INT NOT NULL DEFAULT 0,
    alliance_milestone_awarded BOOLEAN NOT NULL DEFAULT FALSE,
    combats_fought   INT NOT NULL DEFAULT 0,
    declared_by      VARCHAR,
    PRIMARY KEY (clan_a, clan_b)
);

CREATE TABLE IF NOT EXISTS pending_war_opportunities (
    clan         VARCHAR NOT NULL,
    ally_clan    VARCHAR NOT NULL,
    enemy_clan   VARCHAR NOT NULL,
    bond_type    VARCHAR NOT NULL,
    created_turn INT NOT NULL,
    expires_turn INT NOT NULL,
    PRIMARY KEY (clan, ally_clan, enemy_clan)
);

CREATE TABLE IF NOT EXISTS clan_invites (
    clan       TEXT NOT NULL,
    target_id  TEXT NOT NULL,
    invited_by TEXT NOT NULL,
    PRIMARY KEY (clan, target_id)
);

CREATE TABLE IF NOT EXISTS diplo_queue (
    id     SERIAL PRIMARY KEY,
    clan   TEXT NOT NULL,
    target TEXT NOT NULL,
    change TEXT NOT NULL,
    action_type VARCHAR,
    action_meta VARCHAR
);

CREATE TABLE IF NOT EXISTS characters (
    discord_id       TEXT PRIMARY KEY,
    character_name   TEXT NOT NULL DEFAULT '',
    faction          TEXT NOT NULL DEFAULT '',
    location         TEXT NOT NULL DEFAULT '',
    mission          TEXT NOT NULL DEFAULT '',
    authority        INT NOT NULL DEFAULT 0,
    score            INT NOT NULL DEFAULT 0,
    title            TEXT NOT NULL DEFAULT '',
    order_meta       TEXT NOT NULL DEFAULT '',
    status           TEXT NOT NULL DEFAULT 'active',
    current_location TEXT NOT NULL DEFAULT '',
    capturing_clan      TEXT,
    jail_thread_id      BIGINT,
    used_rally_peasants BOOLEAN NOT NULL DEFAULT FALSE,
    letter_thread_id    TEXT NOT NULL DEFAULT '',
    captured_resolves   INT NOT NULL DEFAULT 0,
    last_escape_year    INT,
    escape_guard_mon    INT NOT NULL DEFAULT 0,
    escape_guard_paid   INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS escape_assists (
    prisoner_id TEXT NOT NULL,
    assister_id TEXT NOT NULL,
    PRIMARY KEY (prisoner_id, assister_id)
);

CREATE TABLE IF NOT EXISTS rally_peasants_progress (
    discord_id    TEXT PRIMARY KEY,
    province      TEXT NOT NULL,
    attempt_count INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS provinces (
    province_name              TEXT PRIMARY KEY,
    province_owner             TEXT NOT NULL DEFAULT '',
    province_terrain           TEXT NOT NULL DEFAULT '',
    rgo_type                   TEXT NOT NULL DEFAULT '',
    province_type              TEXT NOT NULL DEFAULT '',
    coastal                    BOOLEAN NOT NULL DEFAULT FALSE,
    unit_produced_type         TEXT NOT NULL DEFAULT '',
    tax_stockpile_current      INT NOT NULL DEFAULT 0,
    mon_bonus                  INT NOT NULL DEFAULT 0,
    tax_regen_per_turn         INT NOT NULL DEFAULT 0,
    tax_stockpile_cap          INT NOT NULL DEFAULT 0,
    manpower_stockpile_current INT NOT NULL DEFAULT 0,
    levy_bonus                 INT NOT NULL DEFAULT 0,
    manpower_regen_per_turn    INT NOT NULL DEFAULT 0,
    manpower_stockpile_cap     INT NOT NULL DEFAULT 0,
    building_cost_reduction    INT NOT NULL DEFAULT 0,
    building_slot_1            TEXT NOT NULL DEFAULT '',
    building_slot_2            TEXT NOT NULL DEFAULT '',
    building_slot_3            TEXT NOT NULL DEFAULT '',
    building_slot_4            TEXT NOT NULL DEFAULT '',
    building_slot_5            TEXT NOT NULL DEFAULT '',
    controlled_by              TEXT NOT NULL DEFAULT '',
    region                     TEXT NOT NULL DEFAULT '',
    fortress_no_retreat        BOOLEAN NOT NULL DEFAULT FALSE,
    map_x                      DOUBLE PRECISION,
    map_y                      DOUBLE PRECISION
);

CREATE TABLE IF NOT EXISTS province_connections (
    province_a   TEXT NOT NULL,
    province_b   TEXT NOT NULL,
    mountain     BOOLEAN NOT NULL DEFAULT FALSE,
    has_river    BOOLEAN NOT NULL DEFAULT FALSE,
    has_crossing BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (province_a, province_b)
);

CREATE TABLE IF NOT EXISTS fortress_status (
    province_name  TEXT PRIMARY KEY,
    fortress_level INT NOT NULL DEFAULT 0,
    siege_timer    INT NOT NULL DEFAULT 0,
    siege_status   TEXT NOT NULL DEFAULT '',
    spear_levies   INT NOT NULL DEFAULT 0,
    sword_levies   INT NOT NULL DEFAULT 0,
    archer_levies  INT NOT NULL DEFAULT 0,
    cavalry        INT NOT NULL DEFAULT 0,
    firearm_levies INT NOT NULL DEFAULT 0,
    samurai        INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS armies (
    army_name      TEXT PRIMARY KEY,
    location       TEXT NOT NULL DEFAULT '',
    leader_id      TEXT,
    clan           TEXT NOT NULL DEFAULT '',
    spear_levies   INT NOT NULL DEFAULT 0,
    sword_levies   INT NOT NULL DEFAULT 0,
    archer_levies  INT NOT NULL DEFAULT 0,
    cavalry        INT NOT NULL DEFAULT 0,
    firearm_levies INT NOT NULL DEFAULT 0,
    samurai        INT NOT NULL DEFAULT 0,
    siege_weapons  INT NOT NULL DEFAULT 0,
    retreated      BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS clan_knowledge (
    clan           TEXT PRIMARY KEY REFERENCES clans(clan_name),
    knowledge      INT NOT NULL DEFAULT 0,
    techs_unlocked INT NOT NULL DEFAULT 0,
    expansion      INT NOT NULL DEFAULT 0,
    development    INT NOT NULL DEFAULT 0,
    warfare        INT NOT NULL DEFAULT 0,
    piety          INT NOT NULL DEFAULT 0,
    learning       INT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS murder_queue (
    id                SERIAL PRIMARY KEY,
    discord_id        TEXT NOT NULL,
    target_discord_id TEXT NOT NULL,
    secret            BOOLEAN NOT NULL DEFAULT FALSE,
    entry_type        TEXT NOT NULL DEFAULT 'execute'
);

CREATE TABLE IF NOT EXISTS letters (
    id                SERIAL PRIMARY KEY,
    sender_discord_id TEXT NOT NULL,
    sender_character  TEXT NOT NULL DEFAULT '',
    sender_title      TEXT NOT NULL DEFAULT '',
    sender_clan       TEXT NOT NULL DEFAULT '',
    recipient_clan    TEXT NOT NULL DEFAULT '',
    content           TEXT NOT NULL DEFAULT '',
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    status            TEXT NOT NULL DEFAULT 'pending',
    letter_type          TEXT NOT NULL DEFAULT 'clan',
    recipient_discord_id TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS building_types (
    building_key    TEXT PRIMARY KEY,
    name            TEXT NOT NULL DEFAULT '',
    effect          TEXT NOT NULL DEFAULT '',
    building_type   TEXT NOT NULL DEFAULT '',
    resource_locked TEXT NOT NULL DEFAULT '',
    cost            INT NOT NULL DEFAULT 0,
    tech_locked     BOOLEAN NOT NULL DEFAULT FALSE,
    coastal_locked  BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS terrain_types (
    terrain_name      TEXT PRIMARY KEY,
    base_attack_power INT NOT NULL DEFAULT 0,
    base_defend_power INT NOT NULL DEFAULT 0,
    emoji             TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS titles (
    title_name TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS mission_log (
    id             SERIAL PRIMARY KEY,
    discord_id     TEXT NOT NULL,
    character_name TEXT NOT NULL DEFAULT '',
    faction        TEXT NOT NULL DEFAULT '',
    location       TEXT NOT NULL DEFAULT '',
    mission        TEXT NOT NULL DEFAULT '',
    title          TEXT NOT NULL DEFAULT '',
    order_meta     TEXT NOT NULL DEFAULT '',
    year           INT NOT NULL,
    turn           INT NOT NULL,
    logged_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS character_log (
    id               SERIAL PRIMARY KEY,
    discord_id       TEXT NOT NULL,
    character_name   TEXT NOT NULL DEFAULT '',
    year             INT NOT NULL,
    turn             INT NOT NULL,
    authority        INT NOT NULL DEFAULT 0,
    authority_delta  INT NOT NULL DEFAULT 0,
    mon_earned       INT NOT NULL DEFAULT 0,
    buildings_built  INT NOT NULL DEFAULT 0,
    knowledge_gained INT NOT NULL DEFAULT 0,
    units_killed     INT NOT NULL DEFAULT 0,
    battles_won      INT NOT NULL DEFAULT 0,
    units_lost       INT NOT NULL DEFAULT 0,
    battles_lost     INT NOT NULL DEFAULT 0,
    logged_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS clan_log (
    id               SERIAL PRIMARY KEY,
    clan             TEXT NOT NULL,
    year             INT NOT NULL,
    turn             INT NOT NULL,
    mon              INT NOT NULL DEFAULT 0,
    provinces        INT NOT NULL DEFAULT 0,
    armies           INT NOT NULL DEFAULT 0,
    units            INT NOT NULL DEFAULT 0,
    knowledge        INT NOT NULL DEFAULT 0,
    battles          INT NOT NULL DEFAULT 0,
    kills            INT NOT NULL DEFAULT 0,
    letters_sent     INT NOT NULL DEFAULT 0,
    letters_received INT NOT NULL DEFAULT 0,
    guns             INT NOT NULL DEFAULT 0,
    murders          INT NOT NULL DEFAULT 0,
    logged_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS pit_order_log (
    id                    SERIAL PRIMARY KEY,
    submitted_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    turn                  INT NOT NULL,
    year                  INT NOT NULL,
    submitter_discord_id  TEXT NOT NULL,
    target_discord_id     TEXT NOT NULL,
    target_character_name TEXT NOT NULL DEFAULT '',
    target_faction        TEXT NOT NULL DEFAULT '',
    is_proxy              BOOLEAN NOT NULL DEFAULT FALSE,
    order_data            JSONB NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS diplo_log (
    id          SERIAL PRIMARY KEY,
    logged_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    turn        INT NOT NULL,
    year        INT NOT NULL,
    clan        VARCHAR NOT NULL,
    target      VARCHAR NOT NULL,
    action_type VARCHAR NOT NULL,
    action_meta VARCHAR NOT NULL DEFAULT '',
    event       VARCHAR NOT NULL,
    discord_id  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS admin_users (
    id             SERIAL PRIMARY KEY,
    username       TEXT NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL,
    role           TEXT NOT NULL DEFAULT 'player'
                   CHECK (role IN ('super_admin', 'admin', 'player')),
    must_change_pw BOOLEAN NOT NULL DEFAULT FALSE,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS invite_codes (
    code        TEXT PRIMARY KEY,
    created_by  INT REFERENCES admin_users(id),
    used_by     INT REFERENCES admin_users(id),
    role        TEXT NOT NULL DEFAULT 'admin'
                CHECK (role IN ('super_admin', 'admin', 'player')),
    used_at     TIMESTAMPTZ,
    expires_at  TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
