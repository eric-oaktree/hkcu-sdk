-- Unit counts move from one column per unit to one JSONB column keyed by the unit's
-- key in units.yaml, so a pack can have any units it likes.
ALTER TABLE armies ADD COLUMN IF NOT EXISTS units JSONB NOT NULL DEFAULT '{}';
ALTER TABLE fortress_status ADD COLUMN IF NOT EXISTS units JSONB NOT NULL DEFAULT '{}';

UPDATE armies SET units = jsonb_build_object(
    'spear_levies', spear_levies,
    'sword_levies', sword_levies,
    'archer_levies', archer_levies,
    'cavalry', cavalry,
    'firearm_levies', firearm_levies,
    'samurai', samurai,
    'siege_weapons', siege_weapons
);

UPDATE fortress_status SET units = jsonb_build_object(
    'spear_levies', spear_levies,
    'sword_levies', sword_levies,
    'archer_levies', archer_levies,
    'cavalry', cavalry,
    'firearm_levies', firearm_levies,
    'samurai', samurai
);

ALTER TABLE armies
    DROP COLUMN spear_levies,
    DROP COLUMN sword_levies,
    DROP COLUMN archer_levies,
    DROP COLUMN cavalry,
    DROP COLUMN firearm_levies,
    DROP COLUMN samurai,
    DROP COLUMN siege_weapons;

ALTER TABLE fortress_status
    DROP COLUMN spear_levies,
    DROP COLUMN sword_levies,
    DROP COLUMN archer_levies,
    DROP COLUMN cavalry,
    DROP COLUMN firearm_levies,
    DROP COLUMN samurai;

-- The pack's units, copied here for the admin site. The bot refreshes it on startup.
CREATE TABLE IF NOT EXISTS unit_types (
    unit_key         TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    role             TEXT NOT NULL,
    position         INT NOT NULL DEFAULT 0,
    strength         DOUBLE PRECISION NOT NULL DEFAULT 0,
    terrain_strength JSONB NOT NULL DEFAULT '{}',
    paired_with      TEXT NOT NULL DEFAULT ''
);
