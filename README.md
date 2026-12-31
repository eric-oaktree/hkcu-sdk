# HKCU SDK

> **This is an alpha.** Settings, pack files and database tables can change between versions
> without an upgrade path, so finish a running game on the version you started it with.
> Please report bugs and rough edges in
> [GitHub issues](https://github.com/eric-oaktree/hkcu-sdk/issues).

An engine for play-by-Discord strategy games: factions of players share a map, give
orders in slash commands, and a turn resolves on a deadline.

The engine is Python. A **game pack** is a folder of YAML and CSV that supplies the
map, factions, units, techs, buildings, seasons, prices and wording. You can make a
different game without writing code, as long as it uses the engine's kinds of rules.

Two examples show how far that goes: [`games/norse`](games/norse), jarls in 9th-century
Scandinavia, which the bot runs by default, and [`games/mars`](games/mars), companies with
railguns on Mars.

## Make a game

**New here? [Make your first game in 30 minutes](docs/tutorial.md).**

```bash
uv sync
uv run python -m bot.game new mygame              # asks for a name, factions and systems
uv run python -m bot.game validate mygame         # every mistake, with its file and line
uv run python -m bot.game preview mygame --open   # the map and player guides in your browser
uv run python -m bot.game battle mygame "Raiders 10" "Bondi 12"   # the odds of a battle
uv run python -m bot.game simulate mygame         # bots play whole games (needs Docker)
uv run python -m bot.game guides mygame           # player guides for the admin site
```

None of these need Discord or a database of your own.

Then edit the files, validating as you go:

- [docs/game-pack.md](docs/game-pack.md): every file and setting
- [docs/map-format.md](docs/map-format.md): the map
- [docs/effects.md](docs/effects.md): what techs, buildings, titles and seasons can do
- [docs/settings.md](docs/settings.md): every rule number and on/off switch, with its default
- [docs/orders.md](docs/orders.md): what each order gains and costs, and how to add your own
- [docs/limits.md](docs/limits.md): what a pack can't change yet

## Run it

You need PostgreSQL 16, Python 3.13 with [uv](https://docs.astral.sh/uv/), and a
Discord bot with the **Server Members** and **Message Content** intents.

```bash
cp .env.example .env                        # set the token, database and GAME_PACK
export GAME_PACK=mygame DATABASE_URL=postgresql://user:pass@host/db
uv run playwright install chromium          # draws the map
uv run python -m bot.game seed              # creates the tables and opening position
uv run --env-file .env python main.py
```

`seed` only works on a database with no game in it. It never overwrites one. A pack is
read when the bot starts, so restart after editing. Editing the map, factions or
building prices after seeding has no effect on a running game; change those in the
[admin site](#admin-site).

### Turns

An admin ends a turn with `/resolve`. Or set a deadline with `/admin set-deadline` and turn on
`/admin auto-res`: the game locks at the deadline, resolves a few minutes later and sets the
next deadline. This works on any host.

A resolved turn can't be undone, so back up the database before each one, for example with
`pg_dump`. On Railway the bot can do it before each automatic turn: set `RAILWAY_API_TOKEN`.

### Discord setup

1. Create a Discord server and a bot application with the two intents above.
2. In `config.yaml`, set `guild_id` and `admins.user_ids`.
3. Preview what the pack needs. If the bot isn't in the server yet, this prints its
   invite link.

   ```bash
   uv run --env-file .env python -m bot.game discord mygame
   ```
4. Run it again with `--apply`. It creates the roles, channels and categories and adds
   their IDs to `config.yaml`.
5. Give each player their faction's role. Roles decide which faction a player belongs to.

You can run it again at any time. It keeps roles and channels that already exist, matched
by ID or name, without changing their permissions, and never deletes any. The bot needs
the Administrator permission, and its role must sit above the roles it manages.

To set a server up by hand instead, create:

- **Roles**, named exactly: one per faction, one per officer title, the leader and
  supreme titles, and `Umpire`.
- **Channels** under `channels:`: `world_decs`, `graveyard`, `umpire`, `deadlines`,
  `resolution`, `dry_run`, and for each faction `<name>_orders` and `<name>_team_chat`, with the name
  in lower case.
- **Categories**: one for each region in `game.yaml`, under the key the pack gives it, and
  one for diplomacy channels in `diplo_category_ids`.

### Admin site

A website where umpires view and correct the running game, and players read the rules and
see the map. It needs a seeded database, and [Node.js](https://nodejs.org) 22. From the
repository's folder:

```bash
export DATABASE_URL=postgresql://user:pass@host/db    # the same database as the bot
export JWT_SECRET=$(openssl rand -hex 32)             # signs logins: keep it secret, and reuse it
uv run python -m bot.game admin-invite                # prints a code for your first account
cd admin
npm ci
npm run dev                                           # http://localhost:3000
```

Register at `/register` with the code. That account is a super admin, who can invite others
under **Admin → Invites**:

- **super_admin** can do everything, including managing accounts.
- **admin** can view and edit the game.
- **player** can only change their own password.

The rules, bot guide and map are public: anyone who can reach the site can read them. Before
you put it on the internet, build it (`npm run build`) and serve it over HTTPS, because
login cookies are only sent over HTTPS in production.

### With Docker

Docker Compose runs the database, bot and admin site together. In `.env`, set
`DISCORD_BOT_TOKEN`, `POSTGRES_PASSWORD` (letters and digits only) and `JWT_SECRET`, and
`GAME_PACK` if it isn't `norse`. Fill in `config.yaml` as under
[Discord setup](#discord-setup). Then:

```bash
docker compose build
docker compose run --rm bot uv run python -m bot.game seed
docker compose run --rm bot uv run python -m bot.game admin-invite
docker compose up -d
```

## Develop

```bash
uv run pytest                      # unit tests
uv run pytest tests/integration    # against a real Postgres
cd admin && npm test               # the admin site
```

The integration tests start a throwaway Postgres container and remove it when they finish,
so they need Docker but no setup, and never touch your game's database. Without Docker, set
`TEST_DATABASE_URL` to a server where they may create and drop databases of their own.

Unit tests assert exact rule numbers, so they run on their own pack, `tests/packs/reference`.

## Licence

This program is free software: you can redistribute it and/or modify it under the terms
of the GNU General Public License as published by the Free Software Foundation, either
version 3 of the License, or (at your option) any later version. It comes with no
warranty. See [LICENSE](LICENSE).
