# Your first game in 30 minutes

You'll make a small game about three bird clans fighting over a coast, look at it in your
browser, and let bots play it. You need [uv](https://docs.astral.sh/uv/) and, for the last
step, Docker. No Discord server, database or code.

Run the commands in the repository's folder, after `uv sync`.

## 1. Create it

```bash
uv run python -m bot.game new shorebirds --minimal --name "Shorebirds" --factions "Gulls, Herons, Terns"
uv run python -m bot.game preview shorebirds --open
```

The first command makes the folder `games/shorebirds`, with a map on which all three factions
start alike. The second shows the game as a web page: the map, how each faction starts, and
the guides your players will read, written from your files.

Without options, `new shorebirds` asks you the same questions. `--minimal` holds only what a
game must have. Without it you get a copy of the bigger example, with every setting there is.

Keep the page open. After each step below, run `preview` again and reload it.

## 2. Use your own words

Open `games/shorebirds/game.yaml`. Change the setting, the title and the wording:

```yaml
setting: a windy coast

titles:
  leader: Old Beak
  supreme: Storm Crown

terms:
  Mon: Fish
  clan: flock
```

Keep the other lines. `terms` swaps a word of the engine for yours, everywhere the bot speaks.
Messages, commands and guides now say *Fish* and *flock*.

If your editor supports YAML schemas, it completes settings and explains them as you point at
them. In VS Code, install the *YAML* extension by Red Hat.

## 3. Add a unit and a building

In `units.yaml`, add a line under `units:`, and add its key to `casualty_order`:

```yaml
  divers: {name: Divers, role: levy, strength: 1, terrain_strength: {Plains: 2}}
casualty_order: [spearmen, divers, knights]
```

Divers count double on Plains. Provinces raise spearmen unless a building says otherwise, so
add one under `buildings:` in `buildings.yaml`:

```yaml
  Diving Rock: {unit: divers, cost: 3, description: Province raises Divers}
```

Now check your work:

```bash
uv run python -m bot.game validate shorebirds
```

It should say `Shorebirds: OK`. Try misspelling `strength` as `strenght`:

```
error: units.yaml:6: units.divers.strenght is not a setting; did you mean 'strength'?
```

`validate` names the file and line of every mistake. Run it whenever something seems off.

## 4. Add a tech

Techs, buildings, titles and seasons all work through **effects**: named rules with a number.
In `techs.yaml`, give the War tree a third level:

```yaml
      3: {winter_loss_reduction: 0.2, no_pillage: 1}
```

[effects.md](effects.md) lists them all. An effect you never use is a rule your game doesn't
have.

## 5. Shape the map

Open `map/provinces.csv` in a spreadsheet or text editor. Rename `Crossroads` to `Lighthouse`
there and in `map/connections.csv`, and run `validate`: it tells you if you missed one.
`x` and `y` run from 0 to 1, from the top left corner. [map-format.md](map-format.md) explains
rivers, sea crossings and mountains.

## 6. Test the rules

What are 10 Divers worth against 12 Spearmen?

```bash
uv run python -m bot.game battle shorebirds "Divers 10" "Spearmen 12"
```

This shows each side's strength, chance of winning and usual losses. Try `--terrain Hills`, or
`--attacker-techs "War 2"`. Too bloody? Lower `combat.die` or the `terrain` numbers in
`rules.yaml`.

Then let bots play 40 whole games. This needs Docker running:

```bash
uv run python -m bot.game simulate shorebirds
```

Each turn is resolved exactly as in a real game. If one faction wins far more than its share,
the report says so: look at its neighbours, its terrain and the way to the middle. Change the
map and run it again. The bots don't make alliances, spy or bluff, so this tests your starting
positions, not your players.

## 7. Go further

- [game-pack.md](game-pack.md) describes every file.
- [settings.md](settings.md) and [orders.md](orders.md) list every number, with its default.
  Copy a line into `rules.yaml` to change it.
- `games/norse` and `games/mars` are complete examples in very different styles.
- The [README](../README.md#run-it) explains how to set up Discord and run the bot.
