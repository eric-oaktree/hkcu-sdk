# Map format

A map is a list of provinces (dots) and the connections between them (lines). There are no
borders or background image. Two CSV files in the pack's `map/` folder describe it, and any
spreadsheet can edit them.

## provinces.csv

```csv
name,x,y,terrain,type,resource,coastal,region,owner,fortress,buildings
Uppsala,0.70,0.40,Farmland,Town,Silver,yes,Sweden,Svear,1,
Rogaland,0.12,0.62,Fjord,Farmstead,Fish,yes,Norway,Vestfold,,Longhouse
Jamtland,0.45,0.22,Forest,Farmstead,Timber,,Sweden,,,
```

| Column | Value |
|---|---|
| `name` | Unique. Players see it in every list |
| `x`, `y` | Position from 0 to 1. `0,0` is the top left, `1,1` the bottom right |
| `terrain` | A terrain from `rules.yaml` |
| `type` | A province type from `rules.yaml` |
| `resource` | Any word. `RGO` buildings match it. May be blank |
| `coastal` | `yes` or blank. Trade missions need a coast |
| `region` | A region from `game.yaml` |
| `owner` | A faction from `factions.yaml`, or blank for neutral |
| `fortress` | Starting level, or blank for none |
| `buildings` | Starting buildings, separated by `\|` |

Everything after `type` may be left blank except `region`.

## connections.csv

```csv
a,b,river,crossing,mountain
Uppsala,Gautland,yes,,
Uppsala,Gotland,,yes,
Trondelag,Jamtland,,,yes
```

Armies move along connections, in both directions, so list each pair once. Mark a column
`yes` where it applies:

- `river`: attackers across it take `combat.river_penalty`
- `crossing`: a sea crossing, with `combat.crossing_penalty`
- `mountain`: closed to armies without the `cross_mountains` effect

Every province must be reachable from every other.

## Drawing one

`python -m bot.game new mygame --factions "Red, Blue, Green"` draws an even map to start from,
and `python -m bot.game preview mygame --open` shows it. To draw your own:

1. Sketch the map with a dot for each province. Six to eight dots in a row fit comfortably;
   About 53 provinces, in rows of up to sixteen, also fit.
2. The canvas is 1580 × 620, so a step in `x` looks 2.5 times as long as the same step in `y`.
   Keep dots at least 0.06 apart in `x` or 0.12 in `y`, or their names collide.
3. To trace an image, divide each pixel position by the image's width and height.
4. Run `python -m bot.game validate mygame`. It reports misspelt names, provinces cut off from
   the rest, and dots that overlap.

## Balance to look for

`python -m bot.game simulate mygame` lets bots play the map and reports who wins too often.

- Give each faction the same number of borders with neutrals, or it will grow faster or slower.
- Two to four connections per province gives players a choice of routes and still allows a front.
- Mountains split a map until factions reach `cross_mountains`. Check that nobody is walled in.
- Each `RGO` resource should appear in more than one region if factions are meant to fight over it.
