-- Tech tree levels move from one column per tree to one JSONB column keyed by the
-- tree's name in techs.yaml, so a pack can have any number of trees.
ALTER TABLE clan_knowledge
    ADD COLUMN IF NOT EXISTS tech_levels JSONB NOT NULL DEFAULT '{}';

UPDATE clan_knowledge SET tech_levels = jsonb_build_object(
    'expansion', expansion,
    'development', development,
    'warfare', warfare,
    'piety', piety,
    'learning', learning
);

ALTER TABLE clan_knowledge
    DROP COLUMN expansion,
    DROP COLUMN development,
    DROP COLUMN warfare,
    DROP COLUMN piety,
    DROP COLUMN learning;
