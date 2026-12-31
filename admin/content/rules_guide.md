# Winter Kings: Rules Guide
_An HKCU game powered by Aornos Simulations, designed by Hobbes_

This guide explains the rules of Winter Kings, set in 9th-century Scandinavia. For how to give orders through Discord, see the [Player Command Guide](/bot).

It describes what the bot does. If anything else you've read disagrees with it, this guide is correct.

---

## Table of Contents

- [Table of Contents](#table-of-contents)
- [Section 1: Turn Structure](#section-1-turn-structure)
  - [Seasons](#seasons)
  - [Resolution Order](#resolution-order)
- [Section 2: Characters](#section-2-characters)
  - [Character Slots](#character-slots)
  - [Character Death and Recruitment](#character-death-and-recruitment)
- [Section 3: Missions](#section-3-missions)
  - [Economic Missions](#economic-missions)
  - [Military Missions](#military-missions)
  - [Social Missions](#social-missions)
  - [Rally Peasants — Detailed Rules](#rally-peasants-detailed-rules)
- [Section 4: Resources](#section-4-resources)
  - [Silver (Currency)](#silver-currency)
  - [Knowledge](#knowledge)
  - [Tax Stockpile and Manpower Stockpile](#tax-stockpile-and-manpower-stockpile)
- [Section 5: Provinces](#section-5-provinces)
  - [Province Types](#province-types)
  - [Province Stats](#province-stats)
  - [Province Control and Ownership](#province-control-and-ownership)
  - [Province Connections](#province-connections)
  - [Terrain](#terrain)
  - [Non-aligned Provinces](#non-aligned-provinces)
  - [Vision](#vision)
- [Section 6: Buildings](#section-6-buildings)
  - [Building Slots](#building-slots)
  - [Building List](#building-list)
  - [Building Discounts](#building-discounts)
- [Section 7: Knowledge and Technology](#section-7-knowledge-and-technology)
  - [How Knowledge Works](#how-knowledge-works)
  - [Knowledge Breakpoints](#knowledge-breakpoints)
  - [Choosing Which Tree to Advance](#choosing-which-tree-to-advance)
  - [Tech Tree](#tech-tree)
- [Section 8: Military](#section-8-military)
  - [Unit Types](#unit-types)
  - [Armies](#armies)
  - [Army Movement](#army-movement)
  - [Post-Resolution: Battle Resolution](#post-resolution-battle-resolution)
  - [Ringfort Garrison and Siege](#ringfort-garrison-and-siege)
  - [Long Night](#long-night)
- [Section 9: Authority and Titles](#section-9-authority-and-titles)
  - [Titles](#titles)
  - [Authority Score](#authority-score)
  - [Claim Jarl (Power Struggle)](#claim-jarl-power-struggle)
  - [Claim High Seat](#claim-high-seat)
- [Section 10: Diplomacy](#section-10-diplomacy)
  - [Alliance](#alliance)
  - [War Declarations](#war-declarations)
  - [Establish Relations](#establish-relations)
  - [Breaking an Alliance](#breaking-an-alliance)
  - [Declare Peace](#declare-peace)
  - [Defensive Pact](#defensive-pact)
  - [Province Transfer](#province-transfer)
  - [Cancel a Diplo Action](#cancel-a-diplo-action)
- [Section 11: Reputation](#section-11-reputation)
  - [Reputation Score and Tiers](#reputation-score-and-tiers)
  - [Reputation Deltas](#reputation-deltas)
  - [Passive Reputation Changes](#passive-reputation-changes)
  - [Tier Effects](#tier-effects)
- [Section 12: Execution and Capture](#section-12-execution-and-capture)
  - [Valid Targets](#valid-targets)
  - [Global Per-Target Limit](#global-per-target-limit)
  - [Resolution](#resolution)
  - [Prisoners and Jail Threads](#prisoners-and-jail-threads)
  - [Releasing Captured Characters](#releasing-captured-characters)
  - [Transferring Prisoners](#transferring-prisoners)
  - [Escape](#escape)
- [Section 13: Letters](#section-13-letters)
  - [Recipients](#recipients)
  - [Dispatch Rules](#dispatch-rules)
  - [Outlaw Letters](#outlaw-letters)
  - [Player-to-Player Letters](#player-to-player-letters)
- [Section 14: Faction Elimination](#section-14-faction-elimination)
- [Section 15: Summary of Derived Stats](#section-15-summary-of-derived-stats)
  - [Province Stats Formula Reference](#province-stats-formula-reference)

---

## Section 1: Turn Structure

The game is played in **turns**. Turns are grouped into seasons, and 6 turns make a year.

### Seasons

| Season | Turns | Effect |
| --- | --- | --- |
| Thaw | 1–2 | +1 unit each time levies are raised |
| Harvest | 3–4 | +2 Silver each time a province is taxed |
| Long Night | 5–6 | Army attrition and Huscarls upkeep. No army movement, recruiting or retreat. When it ends, provinces you control become yours |

### Resolution Order

Each turn, every character submits one order. At the end of the turn, resolution runs in a fixed sequence:

1. **Queues** are processed first, before any order: executions, then diplomacy (alliances and pacts, then breaks and downgrades, then peace, then war declarations). Expired war opportunities are also swept here.
2. **Sally Out** resolves before every other order, so a garrison that leaves its Ringfort is in the field for this turn's battles.
3. **Social and economic orders** resolve in this order: Travel, Slander Opponent, Bestow Praises, Promote Self, Promote Hold, Infamize Hold, Establish Relations, Counterspy, Transfer, Produce Rams, Hire Huscarls, Rally Huscarls, Lead Trade Mission, Facilitate Foreign Trade, Tax Province, Research, Administrate Province, Recruit Levies, Bribe Hostile Army, Recruit Character, Oversee Construction, Remove Building.
4. **Assault Management** orders are read: armies are marked for assault and siege weapon fire is queued.
5. **Lead Army** orders resolve, including armies that meet on the march.
6. **Claim Jarl**, **Claim High Seat**, **Rally Peasants** and **Track Down** resolve, in that order. Track Down is last because it reports where characters end the turn.
7. **Income and other per-turn effects** apply: Mead Hall income, and passive Reputation changes.
8. **Battles** are fought automatically wherever opposing armies share a province. Where a siege is under way, an assault (besiegers against garrison) comes first and uses the Ringfort modifiers; then any battle between rival field armies uses the province's terrain. If nobody assaults, the siege timer ticks before the field battle.
9. **Infiltrate Province** resolves after battles, so reports show armies as they stand afterwards.
10. **Cleanup:** Long Night attrition, faction elimination, capital relocation and pillage. Then tax and manpower stockpiles regenerate. A stockpile does not regenerate in a turn when it was collected, pillaged, captured or sabotaged, nor in a province controlled by a hold other than its owner.
11. **New tech advances** are offered to each hold that earned one.

---

## Section 2: Characters

Holds are made up of characters. Each character is controlled by a player, or by the ruling Jarl if the team has fewer players than character slots.

### Character Slots

| Condition | Slots |
|---|---|
| Any hold | 4 |
| The High Seat's hold | 5 |
| Tech | Seafaring 2 (+1) |
| Pariah holds | +1 |

Captured and dead characters do not count toward the limit.

### Character Death and Recruitment

Characters can die in battle (see Section 8), be executed (see Section 12), or be captured (see Section 12). **Captured** characters retain their Title, Faction and Authority but cannot take any actions until they are released or escape (see Section 12).

While captured, a character's Discord access is automatically restricted:
- They **cannot** send messages to their hold's team chat or orders channel (read-only).
- They have a private **jail thread** in the `#jail` channel. Only they and their captors' members at the place they are held can see it, and it is the only place in `#jail` they can write.
- In the colocation channel for their current location, they can read but cannot send messages, create threads, or add reactions.

A capture made with `/hold capture` applies these restrictions straight away; captures from battle or Counterspy apply them at the resolve. Being freed lifts them straight away.

If your hold is below its character limit, you may gain characters in these ways:

- **Recruit Character** (requires Runes 2): costs 3 Silver (free for Honorable holds) and must be taken in your capital. Instead of a new NPC, you may **revive a fallen player**: they rejoin your hold at your capital with no title and Authority 0, at the same cost. If two holds revive the same player in one turn, the first order resolved wins and the other hold is not charged.
- **Invitation** (`/hold invite`, free): your Jarl may invite any player at your capital, whether an Outlaw or a member of another hold (but not a Jarl or a prisoner). The player accepts with `/player hold` before the next resolve, while still at your capital and while you have an open slot. A member of another hold who accepts **defects**: they leave their old hold, lose their title and this turn's order, and give up command of any army (the army stays with the old hold).

Any member other than a Jarl may also **leave their hold** with `/player hold` and become an Outlaw. This clears their title and order, and they give up command of any army.

Joining, defecting, leaving and being revived take effect on Discord at once: the old hold and title roles are removed and the new hold role is added, the player leaves the old hold's letter thread and the jail threads of its prisoners, and joins the new hold's letter thread.

---

## Section 3: Missions

Each turn, every character submits exactly one mission. **Two characters of the same hold may not perform the same mission in the same province on the same turn** (enforced at order time for most economic and political missions).

Missions marked with ✦ have prerequisites.

### Economic Missions

| Mission | Effect | Requirement |
|---|---|---|
| Tax Province | Collect the province's Tax Stockpile as Silver; +1 Authority | Owned and controlled province |
| Recruit Levies | Convert the province's Manpower Stockpile into units; +1 Authority; no levies can be raised in Long Night | Owned and controlled province |
| Oversee Construction | Build a building in the province, paying its Silver cost; +1 Authority | Owned and controlled province |
| Remove Building | Demolish one building other than a Ringfort, at no cost | Owned and controlled province |
| Lead Trade Mission | Earn 2 Silver and 1 Knowledge, plus bonuses from buildings and the trade partner (below); −1 Authority | Coastal, owned and controlled province |
| Facilitate Foreign Trade | Open your ports, so holds trading with you this turn deliver their bonus (+1 Silver and +1 Knowledge) to you; −1 Authority; +1 Reputation; one per hold per turn | Coastal, owned and controlled province |
| Transfer | Send Silver from your hold to another; your character does not move | — |
| Administrate Province ✦ | Collect both the Tax and Manpower Stockpiles in one order; +1 Authority; +1 Reputation | Runes 2; owned and controlled province |
| Recruit Character ✦ | Recruit a new character for your hold for 3 Silver | Runes 2; capital; below the character limit |

**Trade partners:**

| Trade partner | Extra Silver | Extra Knowledge | Reputation |
| --- | --- | --- | --- |
| Franks | +1 | +1 | −1 |
| Miklagard | +3 | — | −2 |

You may also trade with another player's hold. Your own yield has no bonus, and the target hold receives +1 Silver and +1 Knowledge, **provided it has a character running Facilitate Foreign Trade the same turn**. If not, no bonus is delivered.

**Trading with another hold:**
- The target hold must own at least one **coastal province**.
- Your hold may trade with each other hold **once per turn**.
- You cannot trade with a hold you are **at war** with.

**High King trade tribute:** If the High Seat is held by another hold, the High King **automatically receives a bonus equal to 10% of the Silver earned across all eligible trading holds (rounded down)** at the end of trade resolution — this is new Silver generated for the High King, not deducted from anyone. This applies to all holds except the High King itself and any hold currently at war with the High King or their allies. Trades that directly target the High King hold (domestic trade sending Silver to them) are excluded from the calculation — only the Silver earned *by* the trading hold counts. The tribute is collected automatically; there is no opt-out.

### Military Missions

| Mission | Effect | Requirement |
|---|---|---|
| Sally Out | Turn a besieged garrison into a field army in the same province. The garrison is emptied and the siege ends; the new army cannot retreat into the Ringfort while hostile armies remain | Owned province with an active siege and a garrison |
| Lead Army | Move an army up to 1 province, or further through friendly territory with Seafaring 1 (+1); your character moves with it; +3 Authority | — |
| Hire Huscarls | Recruit up to 3 Huscarls at 5 Silver each; −1 Authority if any are hired; Pariah holds cannot hire | Owned and controlled province |
| Rally Huscarls ✦ | Recruit up to 5 Huscarls at 4 Silver each | Your hold has the High Seat |
| Produce Rams ✦ | Recruit one Rams unit for 8 Silver | Workyard in the province |
| Assault Management | Assault a Ringfort you are besieging, or fire rams at it; +3 Authority | Your army is besieging a Ringfort |
| Bribe Hostile Army ✦ | Bid Silver to take over the hostile armies in a province (see below); −1 Authority whatever happens | Runes 3 |

#### Bribing armies

The province must be within 2 provinces of one you control or of one of your armies. Your bid must **exceed the combined CS** of every eligible hostile army there; leaders don't add to it. If it does, all of them join your hold and you lose 10 Reputation. If it doesn't, nothing changes. **The Silver is spent either way.**

Some armies are not eligible:

- **Led armies** of a hold with Shieldwall 3. Armies without a leader can always be bribed.
- **Armies of the hold that controls a Ringfort there.** A Ringfort of any level protects them, but never the armies besieging it. Pariah holds ignore this protection.
- **Any army in a province with a Mead Hall.** The bribe fails automatically, for Pariah holds too.

### Social Missions

| Mission | Effect | Requirement |
|---|---|---|
| Research | Gain 1 Knowledge, plus extra with Grove (+1); +1 Reputation | Owned and controlled province |
| Travel | Move character to any province, or follow another character to the location they occupied at the start of the turn; −1 Authority; hold gains +1 Knowledge | — |
| Slander Opponent | Target character loses 5 Authority (1 if actor is Outlaw); actor loses 2 Authority; announced publicly in #world-declarations (attacker's name not revealed) | — |
| Bestow Praises | Target character gains 2 Authority (0 if actor is Outlaw); announced publicly in #world-declarations; no hold Reputation effect | — |
| Promote Self | Gain 10 Authority (2 if Outlaw); announced publicly in #world-declarations; no hold Reputation effect | — |
| Establish Relations | Create a private Discord channel with a target hold; +1 Authority | — |
| Promote Hold | Your hold's Reputation increases by +3. Announced publicly in #world-declarations. Character does not move | — |
| Infamize Hold | Your hold's Reputation decreases by −3. Announced publicly in #world-declarations. Character does not move | — |
| Infiltrate Province | Drain target province's Tax and Manpower Stockpile by 1 each (omit with `sabotage: False` for stealth); deliver full province intel (stats, buildings, armies present) to your faction orders channel; 3% capture chance + 3% kill chance, each raised by 1 percentage point per point of Authority of the highest-Authority army leader in the province (any hold); Authority −2 (also if captured); a sabotaged province does not regenerate either stockpile that turn | — |
| Counterspy | The character moves to the hold capital. One enemy spy is picked at random from those running **Infiltrate Province** or an Outlaw running **Rally Peasants** in a province you **Control**. Capture chance = 50% + 2.5% per point your Authority exceeds the spy's (clamped 0–100%); the player does not choose the target. On a miss the spy's province (but not faction) is revealed. Targeted spies deliver intel first before the capture roll is applied. Capturing an Outlaw doing Rally Peasants resets their agitation progress | — |
| Track Down | Reveal a named character's current location, active mission and end-of-turn destination. Always succeeds. The report is posted to your orders channel. Your character does not move | — |
| Rally Peasants ✦ | Found a new hold where you stand (see below) | No hold (Outlaw); Authority above the controlling Jarl's; once per game |
| Claim Jarl | Challenge your hold's current Jarl for leadership | — |
| Claim High Seat ✦ | Claim the High Seat, the supreme position | Must be a Jarl; conditions in Section 9 |

### Rally Peasants — Detailed Rules

**Rally Peasants** is a special mission available exclusively to **Outlaw** (characters with no hold affiliation). It is how an Outlaw can re-enter the game as a fully independent faction by agitating the local population and founding a new hold.

#### Who Can Use It

- You must currently be an **Outlaw** — i.e., have no hold. Characters belonging to any hold cannot use this mission.
- This mission can only be used **once per game per character**. A character who has already successfully founded a hold cannot use it again.
- You must supply a **hold name** when submitting the order. The name must not already be taken by an existing hold; capital letters don't make a name different. If two Outlaw found holds with the same name in the same turn, only the first succeeds; the other keeps their agitation progress and can resubmit under a new name.

#### Target Province Requirements

The province you are currently in must be controlled by a hold that is **Neutral, Dishonorable, or Pariah** in Reputation. You cannot rally peasants against a Respected or Honorable hold — their good standing keeps the population loyal. If the province is uncontrolled (no controlling hold), the action is also allowed.

**Reputation tiers that can be targeted:** Neutral, Dishonorable, Pariah, or no controlling hold.
**Reputation tiers that block the action:** Respected, Honorable.

**Mead Hall blocks Rally Peasants:** If the province contains a **Mead Hall**, Rally Peasants always fails there, with no progress recorded. The controlling hold is told that an attempt was thwarted.

#### Authority Check

Your **Authority** must exceed the controlling Jarl's Authority. If the province is uncontrolled, the controlling Jarl's Authority counts as 0, so you still need Authority above 0. If you fail the authority check at resolution, the mission fails with no progress recorded.

#### Multi-Turn Agitation

Rallying peasants is not a single-turn action — it requires sustained effort over multiple consecutive turns in the same province. The number of successful turns required depends on the controlling hold's Reputation:

| Controlling Hold Reputation | Turns Required |
|---|---|
| Pariah or Uncontrolled | 1 |
| Dishonorable | 2 |
| Neutral | 3 |

Each turn you run Rally Peasants in the **same province** and pass the Authority check, your agitation count increases by 1. You do not have to agitate every turn — you can stay in the province and run a different mission, which pauses progress without resetting it and makes you immune to Counterspy that turn. You can even Travel away and return; **progress only resets if you submit Rally Peasants while in a different province.** The core decision is timing: pick the right moment to agitate and advance your count, or lie low and wait for the counterspy threat to pass.

When you submit the order, the bot tells you your current attempt number out of the threshold (e.g. "attempt 2/3"), so you always know how much progress you have.

#### Warning to the Defending Hold

Each turn your agitation attempt succeeds (whether or not the threshold is reached), the controlling hold receives a message in their orders channel: *"The peasants in [province] are agitated."* This is a deliberate warning — they know something is happening but not who is behind it. They can attempt to catch you with **Counterspy**.

#### Counterspy Risk

Any hold that controls the province can assign a character to **Counterspy**. A counterspy can catch characters running Rally Peasants (alongside Infiltrate Province operatives). If caught:

- You are **captured** and moved to the captor's dungeon.
- Your Rally Peasants progress is **completely reset** — all prior turns of agitation are lost.
- You must escape or be released before you can try again.

Capture chance is: **50% + 2.5% per point the counterspy's Authority exceeds yours** (clamped to 0–100%).

#### On Success: What You Get

When you reach the threshold, the following all happen automatically at resolution:

1. **New hold created** — the hold name you specified is registered.
2. **Province ownership claimed** — the province becomes the new hold's **capital** and **owner**. Control is **not** immediately granted — the rebel army must assert it through normal battle and occupation mechanics. If the old hold still has armies present, combat occurs first; if the province is undefended, the rebel army occupies it naturally.
3. **Starting army** — the province's Manpower Stockpile is converted into a rebel army of the **province's native levy type** at **3× the stockpile amount**, plus a base of **5 Bondi** (so even a drained province raises a force), located in the founding province. The stockpile is then zeroed out. The exact size is not publicly announced. The rebel army fights or occupies **the same turn** it is raised.
4. **Your character** is made **Jarl** of the new hold.
5. **War with the controlling hold** — the new hold is automatically **at war** with the hold that controlled the province, so the rebel army takes no undeclared-war or capture-without-war Reputation penalties. The controller's allies and pact partners are **not** drawn in and receive no war opportunity. No war is created if the province was uncontrolled.
6. **Discord infrastructure** — a hold role, orders channel, and team-chat channel are created automatically. You gain access to them immediately.
7. **Public announcement** — a message is posted in #world-declarations announcing the founding of your hold and the war.

Your new hold starts with **0 Silver** in the treasury and no tech levels.

#### Strategic Notes

- A province with a large Manpower Stockpile gives you a bigger starting army.
- The hold that controlled the province keeps **control** until your army defeats any defenders or occupies it unopposed. If they have armies there, expect a battle at once.
- Pariah provinces take 1 turn, but that hold may have little to lose and be willing to Counterspy aggressively.
- The controlling hold is warned every turn, so long agitation gives them more chances to catch you.
- You are only exposed on turns when you submit Rally Peasants. On any other turn you are safe from Counterspy, but make no progress.

---

## Section 4: Resources

### Silver (Currency)

Silver is your hold's spendable currency, held in the **hold treasury**. It is spent on military recruitment, buildings, and special actions. The main source of Silver is taxing your provinces.

When you tax a province, you collect its entire **Tax Stockpile**, plus a flat bonus from Silver Mine (+3), plus a seasonal bonus in Harvest (+2). The stockpile then resets to zero and begins regenerating next turn.

### Knowledge

Knowledge fills a shared pool and, each time it reaches a threshold, earns a permanent **tech advance** (see Section 7). You gain it from trade missions, research and travel. Taxing gives it to holders of some titles: Lawspeaker (+1).

### Tax Stockpile and Manpower Stockpile

Every province generates two stockpiles each turn:

- **Tax Stockpile**: collected as Silver with Tax Province or Administrate Province

- **Manpower Stockpile**: turned into units with Recruit Levies or Administrate Province

Both grow by their **Regen** value each turn, up to their **Cap**. Whatever would go over the cap is lost. A stockpile does not regenerate in the turn it was collected. Provinces controlled by a hold other than their owner do not regenerate until the owner regains control or the controller becomes the owner at the end of Long Night.

---

## Section 5: Provinces

### Province Types

| Province type | Urban | Regen per turn | Stockpile cap | Levy that earns a free Huscarls unit |
| --- | --- | --- | --- | --- |
| Town | Yes | 2 | 5 | 4 units |
| Farmstead | No | 1 | 3 | 3 units |

**Urban** provinces get the tech bonuses that apply to urban provinces.

Your hold has one **Capital** province, which may get further bonuses from tech. If another hold takes control of it, your capital moves at the end of resolution to your largest remaining province: by province type first, then by Tax and Manpower regen, preferring provinces you both own and control.

### Province Stats

Tax and manpower regenerate by the same rules. [Section 15](#section-15-summary-of-derived-stats) lists everything that changes regen and caps. A new building or tech level takes effect in the next resolution.

### Province Control and Ownership

Every province has both an **Owner** and a **Controller**. At game start, all provinces are controlled by their owners.

- **Province Owner**: who may tax, recruit and build there. Changes only at the end of Long Night.

- **Controlled by**: who occupies the province now. Changes immediately when the province is captured.

At the end of Long Night, every province where the Controller differs from the Owner transfers **full ownership** to the controlling hold.

Economic missions (taxing, recruiting, building and so on) require an owned province; social missions such as Travel, Infiltrate Province, Track Down and Rally Peasants, and Lead Army, may be conducted elsewhere.

Most productive actions require you to both own and control a province.

### Province Connections

Armies can only move between connected provinces. Three kinds of border have extra rules:

- **River crossings** and **ocean crossings** reduce the attack of the side that crosses (see Section 8). Later battles in the same province do not, provided your army has not left it.
- **Mountain borders** are impassable without Shieldwall 3.

### Terrain

Every province has a terrain type, which sets the combat modifiers for battles there (see Section 8). Some units fight better on some terrain; the table in [Unit Types](#unit-types) shows which.

### Non-aligned Provinces

At game start, some provinces may belong to no hold. These **non-aligned provinces** take no actions and their garrisons do not grow. They are always at war with every hold.

| Province type | Starting garrison |
| --- | --- |
| Town | 5 Bondi, 1 Huscarls |
| Farmstead | 3 Bondi |

### Vision

Each turn, your hold can see foreign armies **within 2 provinces** of any province you own, and in the province where your own character stands.

---

## Section 6: Buildings

### Building Slots

Each province has **3 building slots**. If a province is full, you may replace an existing building with a new one.

A **Ringfort** has its own slot, separate from the others.

### Building List

| Building | Where | Cost | Effect | Requires |
| --- | --- | --- | --- | --- |
| Longhouse | Any province | 3 Silver | The province raises Raiders | — |
| Archery Butts | Any province | 3 Silver | The province raises Bowmen | — |
| Horse Pens | Provinces with Horses | 3 Silver | The province raises Riders | — |
| Silver Mine | Provinces with Silver | 3 Silver | +3 Silver each time the province is taxed | — |
| Smokehouse | Provinces with Fish | 3 Silver | +1 tax stockpile cap. +1 manpower stockpile cap | — |
| Harbour | Town provinces | 3 Silver | +2 Silver from trade missions here. Trade missions here also raise one levy | — |
| Grove | Any province | 3 Silver | +1 Knowledge when researching here. +1 Reputation when built | — |
| Mead Hall | Town provinces | 8 Silver | Moves your capital here (one per hold). Pays Silver each turn equal to half the provinces you own, rounded down. Blocks bribery and Rally Peasants here | — |
| Workyard | Any province | 3 Silver | Allows Produce Rams here. −1 Silver on other buildings in the province | — |
| Ringfort | Any province | 6 Silver | Garrison and defence. Has its own slot and also costs Ringfort Points | — |

A second copy of a building in the same province adds nothing. A province can hold only one building that decides which levies it raises. A Ringfort also costs 2 Ringfort Points (see Section 8).

### Building Discounts

These add up:

- Buildings, for other buildings in the same province: Workyard (−1)

---

## Section 7: Knowledge and Technology

### How Knowledge Works

Your hold's Knowledge goes into a shared pool. Each time its total reaches the next threshold, you earn one **advance**, which raises one tech tree by one level. Knowledge is never spent: the pool keeps growing.

### Knowledge Breakpoints

| Advance | Total Knowledge needed |
| --- | --- |
| 1 | 2 |
| 2 | 5 |
| 3 | 9 |
| 4 | 14 |
| 5 | 20 |
| 6 | 27 |
| 7 | 35 |
| 8 | 44 |
| 9 | 54 |
| 10 | 65 |
| 11 | 77 |

You can spread your advances over several trees. Within a tree, levels are taken in order.

### Choosing Which Tree to Advance

When your hold earns an advance, the bot posts a prompt in your hold's channel after the resolution, with a button for each tree. Your **Jarl** or **Lawspeaker** picks the tree. If you have several advances, a new prompt follows each choice.

If a prompt is missed (for example, because the bot restarted), an admin can run `/tech-check` to post it again.

### Tech Tree

| Level | Seafaring | Shieldwall | Old Gods | Runes |
| --- | --- | --- | --- | --- |
| **1** | +1 province per move order, through friendly territory | Unlocks the Marshal title | A large enough levy also raises one Huscarls unit | +1 Ringfort Point per turn. Unlocks the Lawspeaker title |
| **2** | +1 character slot | +3 CS from a battle leader. −20% Long Night losses | Your provinces can't be pillaged | No limit on letters sent per turn. Unlocks Recruit Character. Unlocks Administrate Province |
| **3** | +2 tax and manpower stockpile cap in every province | Armies can cross mountain borders. Your led armies can't be bribed | — | Unlocks Bribe Hostile Army |

---

## Section 8: Military

### Unit Types

| Unit | Source | CS each | Notes |
| --- | --- | --- | --- |
| Bondi | Levies where no building says otherwise | 1 | — |
| Raiders | Levies in a province with Longhouse | 1 | 2 on Fjord |
| Bowmen | Levies in a province with Archery Butts | 1 | +1 for each pair with Bondi |
| Riders | Levies in a province with Horse Pens | 1 | 2 on Farmland |
| Huscarls | Hire Huscarls (5 Silver) or Rally Huscarls (4 Silver) | 3 | — |
| Rams | Produce Rams (8 Silver), at Workyard | — | Doesn't fight; lowers a Ringfort by 1 level |

Rams are not lost in battle.

### Armies

Units are grouped into named **armies**. Each army has a location and may have a leader (a character from your hold). When units are recruited, a new army is created in that province unless the order names an existing army to join. New armies are led by the recruiting character.

Multiple armies from the same hold can exist simultaneously in different provinces.

### Army Movement

The Lead Army mission moves an army **up to 1 province** through any territory. The leading character moves with it. You may also target the army's **current province** to hold position: the army stays, and your character moves to it.

Armies may always enter any province. Moving into territory controlled by your own hold or a mutual ally is always permitted, even when pinned. The **consequences** of where an army ends up are determined at resolution time based on the relationship between the moving hold and the province controller (see Movement Consequence Matrix below).

**Longer moves:** armies can go further with Seafaring 1 (+1), but every province past the usual range, including those passed through, must be controlled by your hold, a mutual ally or a defensive-pact partner.

**Hostile armies block passage:** An army may move **into** a province containing a non-allied army, but may not pass **through** one. At resolution, if any legal route to the destination avoids every province holding a non-allied army, the move completes. If every route passes through such a province, the army is **halted** in the first hostile-occupied province along the way (where battle follows normally) and your orders channel is notified. Armies are checked at their positions at the start of resolution, and armies belonging to mutual allies never block.

**Armies move simultaneously:** All Lead Army orders resolve at the same time, one province per step, so non-allied armies cannot pass through each other while marching. If two non-allied armies would be in the same province on the same step, both halt there and battle follows. If they would cross the same border in opposite directions on the same step (e.g. A→B while B→A), the larger army (by total unit count) wins and enters the other's province; the smaller army is stopped short, and both fight there. If the head-on crossing happens on the first step, the smaller army is **blocked** and stays at its origin. On a tie, the army with more Riders wins, then a coin flip. Each army is assumed to take the shortest route that avoids hostile-occupied provinces (alphabetical tiebreak). Allied armies never conflict.

**Siege-lock:** An army currently besieging a ringfort may only move to provinces controlled by your hold or by a **mutual ally**. Defensive-pact partners' territory does **not** count for siege withdrawal.

**Pinning:** An army may not move to a province **not** controlled by your hold if either of the following applies to its current province:
- A hostile (non-allied) army is present in the same province
- The province is not controlled by your hold **and** has a ringfort of any level

Moving to your own controlled territory is always permitted regardless of hostile presence.

#### Movement Consequence Matrix

When an army occupies a province at resolution, the following rules apply based on the relationship between the army's hold and the province controller:

| Relationship | Battle | Pillage | Province Capture | Reputation |
|---|---|---|---|---|
| **Allied** | No | No | No | None |
| **Not allied, uncontested** (no opposing army present) | No | Yes | Yes | −[Silver seized] to the hold whose province was pillaged; −5 to captor if province captured without war |
| **Not allied, contested** (opposing army present) | Yes | Yes | Yes | −5 to attacker per battle if no war declared; −5 to captor if province captured without war (the two stack); −[Silver seized] to the hold whose province was pillaged |

**Allied** means both holds have a mutual alliance or defensive pact (both sides declared). A one-sided declaration has no effect.

### Post-Resolution: Battle Resolution

After all orders resolve, battles are processed **automatically**. Any province containing armies from two or more non-cooperating holds triggers combat. Allied holds fight on the same side; all others form opposing sides. A hold that is allied or pacted with every other hold present stands aside as an observer and does not fight.

**Sides are never chained:** every hold on a side must be allied (or pacted) with **every** other hold on that side. A hold allied to two holds that are hostile to each other cannot merge them into one side — the battle still happens, and that hold joins one of them. When a hold could join more than one side, it sides with its **oldest** alliance or pact among the holds present (hold name breaks any remaining tie).

#### Combat Strength (CS)

Each army's Combat Strength is calculated at battle time:

- **Units:** the CS of each unit is in the [Unit Types](#unit-types) table.
- **Leader:** +4 CS. Only a side's best leader counts. Tech adds more: Shieldwall 2 (+3). So do titles: Marshal (+5).

- **Huscarls support** and **Reputation**, below.

**Huscarls support:** Huscarls fight better with basic units around them. Every 3 basic units (anything except Huscarls and rams) give +1 CS, up to +3 CS per Huscarls unit in the army.

**Reputation:**

| Tier | Huscarls | Levies |
|---|---|---|
| Honorable | +1 CS each | +25% of the number of levies other than Bondi, rounded |
| Respected | +1 CS each | — |
| Neutral | — | — |
| Dishonorable | −1 CS each | — |
| Pariah | −1 CS each | — |

#### Damage Formula

Each side rolls a **d6**. Attacker and defender are determined as follows:

1. **One side moved in, the other was already present** — the side that moved in is the attacker; the stationary side is the defender.
2. **Both sides moved, or neither side moved** — if one side controls the province, that side is the defender (regardless of CS); otherwise the higher-CS side is the attacker.
3. **CS tie (case 2, no controller)** — a coin flip decides which side is the attacker.

In battles with more than two sides, each side-vs-side pairing applies the rules above independently, judged on alliance status alone.

```
Damage = ROUND((terrain modifier + roll) / 100 × CS)
```

**Terrain modifiers:**

| Terrain | Attacker | Defender |
| --- | --- | --- |
| Fjord | 12 | 18 |
| Forest | 10 | 15 |
| Farmland | 15 | 15 |

Assaults on a Ringfort use its own modifiers instead (see [Ringfort Garrison and Siege](#ringfort-garrison-and-siege)).

**River and ocean crossings:**

If the attacking side moved into the province across a river or an ocean crossing, its modifier changes:

| Crossing | Attacker modifier |
|---|---|
| River | −5 |
| Ocean | −10 |

For multi-province moves, only the **final hop** into the battle province is checked: crossing a river earlier along the route carries no penalty, but crossing one on the last step does. If more than one shortest route could have been taken, the route most favourable to the attacker is assumed.

The penalty only applies if more than half of the side's troops crossed. It applies only on the first battle in that province after crossing. If the attacking army remains without leaving, subsequent battles do not incur the crossing penalty. Defenders never suffer a crossing penalty.

#### Damage Application

Calculated damage is distributed in two stages.

**Stage 1 — Cross-army distribution:** Total damage dealt to a side is split proportionally across all armies on that side, weighted by each army's share of the side's total unit count. The floor of each army's allotment is applied first; any unallocated remainder is distributed one unit at a time to armies that still have capacity, in army order.

**Stage 2 — Within-army distribution:** Each army's damage is spread across its unit types, in proportion to their share of the army. What is left after rounding down is taken in this order: Bondi, Bowmen, Raiders, Riders, then Huscarls.

Because damage is proportional first, every unit type in an army takes a share of the casualties. Huscarls are not fully shielded by cheaper units.

#### Retreat and Destruction

Retreat is determined at the **side (coalition) level**, not per army. The side that dealt the most damage as a fraction of the opposing units (on a tie, the side that did not move in) is the battle winner and never retreats. For every other side, if the combined casualties across all armies on one side reach **50% or more** of that side's total unit count, the entire side is forced to retreat. If the side-wide threshold is not met, no armies on that side retreat — even individual armies that suffered heavy losses.

When a side is forced to retreat, each army on that side retreats individually:

- If it moved into the province this turn, it retreats to its origin, provided the origin is still controlled by its hold or an ally and holds no hostile army. If the origin is not available, the army will try to find another valid province.
- Otherwise, it retreats to the nearest province controlled by its hold or an ally (or defensive-pact partner) that it can reach safely. The path may pass through neutral provinces but never through a province holding a hostile army. If its own and allied provinces are equally close, it prefers its own.
- If no valid retreat exists, the army is **destroyed**. Retreat is impossible in Long Night, so routed armies are destroyed. Neutral armies are always destroyed when routed.

An army that was forced to retreat and is attacked again the following turn without having moved or recovered is **disbanded**.

A retreating army can recover before the next battle resolves if it receives reinforcements equal to **at least 30% of its size before reinforcement**. It then fights normally and is not disbanded.

Reinforcements are a **shared pool, and each unit counts only once**:

1. **Direct reinforcements first.** Units hired or rallied into a retreating army this turn count toward that army's own 30% first.
2. **Surplus goes to the pool.** Any beyond that can cover other retreating armies of your hold, a mutual ally, or a defensive-pact partner in the **same province**.
3. **Armies that did not retreat** — your own, a mutual ally's, or a defensive-pact partner's, in the same province — also add their full unit count to the pool.
4. **Retreated armies don't support each other.** A retreating army's existing units never count toward another retreating army's recovery.

When the pool is shared, the smallest shortfalls are filled first, drawing on your own hold's armies before allies'. An army only takes from the pool if the pool covers its full shortfall.

A retreating army **cannot be split** until it recovers.

#### Battle Authority Awards

When a battle has a clear winner (one side holds the field), the winning side receives Authority bonuses:

- The **battle leader** (the leader with the highest Authority on the winning side, with any Marshal first in line) gains **+5 Authority**.
- Each winning faction's **Jarl** gains **+2 Authority**.

Characters who were killed or captured during the same battle are excluded from these awards.

#### Province Capture and Pillage

When all opposing sides are forced to retreat or destroyed **and no garrison holds the ringfort**, the victorious side captures the province:

- The **Controlled by** field changes to the winning hold.
- The province's **Tax Stockpile** is immediately pillaged and added to the winner's treasury. The hold that lost control loses Reputation equal to the Silver seized (see [Reputation Deltas](#reputation-deltas)).
- If the winner has no `at_war` relation with the previous controller, the winner also loses **−5 Reputation** for capturing without war — on top of the −5 for the undeclared battle itself.

**Garrison exception:** If the defending side retreated into a Ringfort and a siege has started, control does **not** transfer. It transfers only when the siege ends: the garrison surrenders, is destroyed in an assault, or loses its Ringfort.

**Pillage protection:** If the losing hold has Old Gods 2, control still transfers but the Tax Stockpile is not looted.

*Capture changes who controls the province, not who owns it. Ownership follows at the end of Long Night.*

**Captured rams:** Rams belonging to a routed army pass to a surviving enemy army. Rams left in a province with an enemy army and no fighting units to guard them are captured too.

#### Leader Death and Capture

If a leader's army suffers **30% or more** casualties, that leader faces a death/capture roll. The base death probability `p` follows a quadratic curve: **10% at 30% casualties**, rising to **50% at 100% casualties**. Below 30% casualties, there is no risk.

A 20% band centered on `p` determines the outcome:

| Roll range | Outcome |
|---|---|
| `r < p − 0.1` | Dies (normal) |
| `p − 0.1 ≤ r < p + 0.1` | **Captured** |
| `r ≥ p + 0.1` | Survives |

If `p < 0.1`, the lower death band disappears (only capture and survival are possible). If `p > 0.9`, the upper survival band disappears.

**On death:** The leader is marked dead, stripped of their title, hold and Discord roles, and announced in the graveyard channel.

**On capture:** Only leaders of armies that retreated or were destroyed can be captured; a victorious leader passes the roll. The leader's status is set to `"captured"` and they are held in the captor's capital with a jail thread. Title and Faction are unchanged. No Discord role changes. An announcement is posted to `#world-declarations`.

### Ringfort Garrison and Siege

A province with a **Ringfort** has a garrison that shelters defending units. In an assault, the Ringfort's modifiers replace the terrain's:

| Ringfort level | Garrison capacity | Attacker | Defender |
| --- | --- | --- | --- |
| 1 | 10 units | 6 | 25 |
| 2 | 25 units | 4 | 50 |

A besieged Ringfort holds out for **2 turns**.

#### Building and Upgrading a Ringfort

- **Constructing** a Ringfort costs 6 Silver and 2 Ringfort Points.
- **Upgrading** costs **2 Ringfort Points** per level and no Silver.
- The highest level is **2**.
- You gain Ringfort Points each turn from Runes 1 (+1).

#### Ringfort Garrison During Battle

Battle damage and the winner are worked out first (see Retreat). Then, for every side that did **not** win and whose hold controls the province, the defending units fall back into the Ringfort. This needs a Ringfort that is not already besieged and was not captured earlier in the same resolution, and it cannot happen in Long Night. Units enter in this order, up to capacity: Huscarls, Riders, Raiders, Bowmen, then Bondi. The battle is then recalculated without them. If every defending unit fits inside, no field battle is fought and a **siege** begins at once. Control does **not** transfer.

> **No-retreat provinces:** An umpire may mark a province so that defenders cannot fall back into the Ringfort. Battles there are fought in the field regardless.

#### Post-Battle Ringfort Retreat

When the defending side loses a field battle in a province with a Ringfort:

1. As many defeated units as possible move into the garrison first, in the same order. They are left out of the battle's damage calculation.
2. Units that don't fit retreat as normal.
3. If **all** defeated units fit, a **siege begins immediately**. Control does **not** transfer while the garrison holds.

**No retreat into a freshly captured ringfort:** Assaults and field battles in the same province resolve in the same pass. If a side captures a ringfort by assault and then loses the field battle that same turn, it **cannot** fall back into that ringfort — it retreats normally (or is destroyed), and the field battle is reported as usual.

#### Garrison Release

After battles each turn, any unbesieged ringfort garrison with no hostile army in the province is released as a new leaderless field army.

#### Empty Garrison

If an army moves into a province with a Ringfort but **no defending units are present**, no siege is initiated — the province is captured instantly and control transfers to the attacker.

#### Siege Mechanics

Each turn of a siege, its timer drops by one. Each **Rams** unit ordered to fire is used up and lowers the Ringfort by one level (up to 4 units per turn). The garrison is then cut to the new level's capacity and the excess units are lost. At level 0 the Ringfort is **destroyed**: the siege ends and the exposed garrison fights the besiegers in the open, on the province's normal terrain.

When the timer reaches 0, the garrison **surrenders**: units are disbanded and control of the province transfers to the besieger.

**Assault:** The besieger may storm the Ringfort instead of waiting, with `/army assault-management` and `assault: True`. Only the holds that ordered an assault, and their mutual allies, take part. If neither side is routed, the timer drops by 1 (0 means surrender). If the attackers take 50% or more casualties and the garrison survives, they are repelled: they retreat (or are destroyed in Long Night), the timer does not drop, and the siege lifts if no besiegers remain. If the garrison is destroyed, the siege ends and the province is captured. Leaders of assaulting armies face the usual death or capture check. **A garrison that takes 50% or more casualties does not retreat**; it stays in the Ringfort at its reduced strength.

**Auto-lift:** If all besieging field armies are absent from the province at resolution time — whether because they routed, were destroyed, or moved away — the siege is automatically lifted. The garrison and ringfort remain intact; the controlling hold is notified.

**Sally Out:** The controlling hold may order the garrison to abandon the ringfort via the Sally Out mission. All garrison units are transferred into a new field army at the same location; the garrison is emptied and the siege status is cleared. The new field army is created **before** any other missions or battles resolve that turn. The province gains a **no-retreat flag** — armies in that province cannot fall back into the ringfort and will fight any open-field battle without the option to retreat to the walls. The flag persists as long as any hostile (non-allied) army remains in the province; once the province is clear of enemies, the flag is removed and normal retreat rules apply. An army that sallies out is still eligble to retreat to another province using the normal rules.

**Allied exclusion:** Armies that are mutual allies of the controlling hold are not counted as besiegers and do not trigger or participate in siege resolution.

**Siege weapon fire** is also ordered with `/army assault-management`: `rams` (0–4) is how many to fire that turn. If you assault in the same turn, they fire first. If they destroy the Ringfort, the garrison fights in the open and there is no assault.

**Second battle:** If hostile field armies are also in the province, a field battle follows the assault or the siege tick, on the province's own terrain. Garrison units take no part in it.

**Timer on first engagement:** If an attacker wins a field battle in a province where the garrison was already full, the siege starts with its timer one lower than normal. This stops defenders from stalling by feeding in single units each turn.

### Long Night

These effects apply on every Long Night turn, whatever your orders:

**Army attrition:** Levies drift home. Each army and each garrison loses **40%** of its levies, rounded up, taken in this order: Riders, Bondi, Bowmen, then Raiders. Tech lowers the rate by percentage points: Shieldwall 2 (−20%). Rams are never lost to attrition.

**Huscarls upkeep:** Huscarls do not go home, but they must be paid. Each Long Night turn your hold pays **1 Silver per Huscarls unit**, counted across all its armies and garrisons. If the treasury runs out, every unpaid Huscarls unit is lost. Tech does not reduce this. Upkeep is paid after battles and before attrition.

**No movement:** Lead Army orders are cancelled. The character still travels to the ordered destination, but the army stays.

**No recruiting, no retreat:** No levies can be raised, from any source. Armies cannot retreat, so a routed army is destroyed, and defenders cannot fall back into a Ringfort.

---

## Section 9: Authority and Titles

### Titles

Each character may hold one **Title**.

| Title | Requires | Effect |
| --- | --- | --- |
| **Jarl** | — | Leads the hold. Chooses tech advances |
| **Marshal** | Shieldwall 1 | +5 CS when leading an army, and first choice as battle leader |
| **Lawspeaker** | Runes 1 | May choose tech advances, like the Jarl. +1 Knowledge when taxing or administrating a province |

Only one character per hold may hold a given title. The Jarl grants and revokes the others.

### Authority Score

Authority measures a character's standing and influence. It is used in Jarl succession contests, High Seat claims, spying, executions and captures. A character's Authority is **secret** from other players.

Authority changes with every mission:

| Mission | Actor's Authority Change | Notes |
|---|---|---|
| Tax Province | +1 | |
| Recruit Levies | +1 | |
| Lead Army | +3 | On successful move or hold; armies blocked by crossing-path conflict gain nothing |
| Oversee Construction | +1 | |
| Administrate Province | +1 | |
| Establish Relations | +1 | |
| Infiltrate Province | −2 | Whatever the outcome |
| Assault Management | +3 | |
| End of every turn | −1 | Every character loses 1 Authority (minimum 0) |
| Counterspy | 0 | |
| Claim High Seat | +12 | Only for the winner |
| Research | 0 | |
| Produce Rams | 0 | |
| Recruit Character | 0 | |
| Transfer | 0 | |
| Rally Huscarls | 0 | |
| Promote Self | +10 | Announced in #world-declarations |
| **Win a battle (battle leader)** | **+5** | See Section 8 |
| **Win a battle (Jarl of a winning hold)** | **+2** | See Section 8 |
| Lead Trade Mission | −1 | |
| Hire Huscarls | −1 | Only on successful hire |
| Bribe Hostile Army | −1 | Regardless of success or failure |
| Travel | −1 | Hold gains +1 Knowledge |
| Slander Opponent | −2 | Target also loses 5 Authority separately; outcome announced in #world-declarations (attacker's name not revealed) |
| Bestow Praises | 0 | Target gains +2 Authority; outcome announced in #world-declarations |
| Promote Hold | 0 | Hold gains +3 Reputation; announced in #world-declarations |
| Infamize Hold | 0 | Hold loses −3 Reputation; announced in #world-declarations |
| Track Down | 0 | Intel delivered to orders channel; no authority change |
| Rally Peasants | 0 | Founds a new hold on success; no authority change |

### Claim Jarl (Power Struggle)

When a character submits `/social claim-jarl`, they challenge the current Jarl at turn resolution.

**If the hold has no living Jarl**, the claimant takes the vacant title unopposed, with no roll. If several claim it, the one with the highest Authority gets it. NPCs cannot take a vacant title.

**If multiple hold members attempt a coup in the same turn**, only the one with the highest Authority gets to challenge. The rest have their orders cancelled.

**Resolution:**
1. The higher-Authority challenger wins. On a tie, a coin flip decides.
2. The **winner** becomes Jarl.
3. The **loser** takes a flee/capture/die check (d20):

**Flee threshold** `T` = 10 − (winner's Authority − loser's Authority) + modifiers

A dominant winner lowers `T`, making the loser more likely to die. A loser who outclassed the winner raises `T`, making them more likely to flee.

| Modifier | Effect |
|---|---|
| Loser has a Ringfort in their province | +4 |
| Loser is currently leading an army | +3 |

Minimum threshold: 2. Maximum: 18.

**Example T values (no ringfort, no army):**

| Loser Auth | Winner Auth | T | Flee (≤ T−2) | Captured (T−1 to T+2) | Dies (≥ T+3) |
|---|---|---|---|---|---|
| 10 | 30 | 2 (floor) | impossible | 1–4 | 5+ |
| 10 | 15 | 5 | ≤ 3 (15%) | 4–7 | 8+ |
| 10 | 10 | 10 | ≤ 8 (40%) | 9–12 | 13+ |
| 15 | 10 | 15 | ≤ 13 (65%) | 14–17 | 18+ |
| 20 | 10 | 18 (cap) | ≤ 16 (80%) | 17–20 | impossible |

**Ringfort and army modifiers (equal auth baseline, T=10):**

| Scenario | T | Flee chance |
|---|---|---|
| No modifiers | 10 | 40% |
| Ringfort only | 14 | 60% |
| Leading army only | 13 | 55% |
| Both | 17 | 75% |

A 20% capture band is always centered on T:

| Roll | Outcome |
|---|---|
| ≤ T − 2 | **Flees.** Faction becomes **Rebel [Hold]** and title is stripped. If the loser is already leading an army, that army also becomes **Rebel [Hold]** and stays under their command. Otherwise, assigned as leader of a leaderless hold army outside the capital (also turned Rebel), or exiled to a random province within 2 hops of the capital if no such army exists. |
| T − 1 to T + 2 | **Captured.** Status set to `"captured"`, held in the hold's capital jail (Authority kept). Faction is retained but the loser's Title is cleared (the Jarl title passes to the winner). Only the Jarl Discord role is removed if the loser held it. Announced in `#world-declarations`. |
| ≥ T + 3 | **Dies.** Title, hold, and Discord roles removed; announced in the graveyard. |

When the usurper wins, the change is announced publicly. When the Jarl successfully defends, no announcement is made.

> **Note on Rebel armies:** A Rebel [Hold] army has no entry in the diplo grid and is therefore hostile to all other holds, including its former hold. It will trigger battles and pillage resolution the same turn the rebellion occurs.

### Claim High Seat

The High Seat is the supreme political position in the game. Only a Jarl can claim it.

**If a High King already exists**, the claimant must satisfy all three of the following:

- Their hold owns **25% or more provinces** than the current High King's hold
- Their hold has **25% or more deployed units** (total across all armies) than the High King's hold
- The claimant's **Authority** exceeds the current High King's

The High Seat belongs to the hold. If the High King's hold currently has no living Jarl, the province and unit requirements still apply and the Authority requirement is dropped.

If no hold holds the High Seat (e.g., at game start, or if the High King's hold has been eliminated), these requirements are waived.

**If multiple holds qualify simultaneously**, the one with the highest province count wins (tiebreak: Authority).

**Benefits of holding the High Seat:**
- The hold's character limit is 5 instead of 4, before other bonuses
- Rally Huscarls recruits up to 5 Huscarls at **4 Silver** each (Hire Huscarls: up to 3 at 5 Silver)
- A tribute worth 10% of other holds' trade income (see Section 3)
- +1 Reputation per turn

**The High Seat has no special protection from war.** Armies may move into High Seat-controlled territory the same as any other hold's territory, and war may be declared on the High Seat the same as on any other hold — there is no Authority requirement or immunity to bypass.

---

## Section 10: Diplomacy

Diplomacy actions are submitted by the Jarl via `/diplo` commands. All actions are **queued** and take effect at turn resolution.

### Alliance

Alliances are formed via `/diplo propose-alliance`. **Both holds must submit the command targeting each other in the same turn** for an alliance to form. A one-sided proposal has no effect.

**Mutual alliance** has gameplay effects:
- Mutually allied armies do not trigger a battle when they share a province
- Crossing-path conflicts do not occur between mutually allied armies
- Both holds fight on the same side in battles

An alliance can be broken by submitting `/diplo break-alliance` targeting the partner. This is unilateral: only one hold needs to submit. Breaking an alliance that has stood for a full year (6 turns) costs the breaking hold **−10 Reputation** (no penalty if both holds submit a break). Use `downgrade: True` to turn the alliance into a defensive pact instead, at −5 Reputation for an alliance that old.

### War Declarations

Use `/diplo declare-war [target_hold]` to declare war. Takes effect at turn resolution.

**Effects of a war declaration:**
- The holds enter the `at_war` state in the diplomacy grid
- **Reputation penalty is proportional, not flat, and scoped to the declaration turn only.** The declaring hold's per-instance rate is fixed by the target's tier at declaration time — **−10** per battle/capture instance if the target is Honorable, **−5** if Respected, 0 otherwise — but the penalty is only charged for battle and capture instances between the two declared belligerents **on the turn the war is declared**. Declaring war and never fighting that turn costs no reputation. Fighting three times against an Honorable target the turn you declare costs −30 (−10 × 3). Combat against a third hold does not count. This tally is applied once, after battle resolution finishes, and does **not** carry over — fighting the same enemy on later turns of an ongoing war incurs no further reputation cost from this mechanic.
- **Surprise-attack penalty (separate, additional, also declaration-turn only):** If you attack the target in a battle **on the same turn** you declare war on them, you incur a second, flat, one-time-per-pair penalty on top of the tiered penalty above: **−35** if the target is Honorable, **−25** if Respected, **−15** otherwise (waived entirely if the target is Pariah). This fires once per attacker/defender pair regardless of how many battles occur that turn, and stacks with the tiered per-instance penalty — declaring war on an Honorable hold and fighting them twice the same turn costs −20 (tiered) **and** −35 (surprise attack) = −55 total. It does not recur on later turns — it only ever applies to combat on the declaration turn itself.
- **Undeclared-war combat (a different mechanic):** Attacking a hold you have **not** declared war on at all costs a flat **−5 Reputation per battle** (each province where you fight them counts separately, so two battles in one turn cost −10), every turn it happens, for as long as no `at_war` relation exists between the two holds (see [Reputation Deltas](#reputation-deltas)). Once you formally declare war on them, this flat penalty stops applying to that pair and the tiered/surprise-attack penalties above take over for that turn only.
- **War opportunities (opt-in cascade):** Third parties are never forced into the war. Instead:
  - Any hold **directly (1st-order) allied** with the aggressor, any hold **directly allied** with the defender, and any hold holding a **defensive pact** with the defender (pact partners of the aggressor are excluded — pacts are defender-only) each receive a **war opportunity**: the right to declare war on the opposing principal before next turn resolves, at **no reputation cost** (the tiered penalty and the surprise-attack penalty are both waived) and with immediate freedom to move against them that same turn. The eligible hold's orders channel is notified when the opportunity is created.
  - The opportunity **expires** at the start of the following turn's resolution if unexercised. On expiry, the hold's alliance or pact with the bonded ally is **automatically broken**, at **double** the normal long-standing-alliance penalty (**−20** if the bond is 6+ turns old, 0 otherwise). This is announced publicly in #world-declarations.
  - Opportunities are 1st-order only — they do not chain to allies-of-allies, and exercising one does not itself create new opportunities.
  - A hold allied to **both** principals gets two independent opportunities. Exercising either one automatically discards the other with no extra penalty — declaring war on one principal already breaks the alliance with them through the normal "broke an alliance to declare war" path, so nothing is left for the other opportunity to protect.

Once at war, armies from both holds may freely enter each other's provinces (hostile entry is always permitted).

**High King aggression:** If the High King moves an army into, or fights in, territory held by a hold not cooperating with them, that hold receives a 1-turn war opportunity against the High Seat at no reputation cost. Declaring war on the High Seat has no other special gate.

### Establish Relations

The `/social establish-relations` order creates a private Discord text channel between your hold and the target hold.

**Resolution:**
- A new text channel is created under the diplomacy category, named **"Your Hold - Target Hold"**
- The channel is private: @everyone is denied access; both hold roles are granted view, send, and read access
- The channel has a **2-hour slowmode**
- Both hold roles are mentioned in the channel on creation
- Both holds' orders channels receive a notification that relations have been established

**If a channel for this pair already exists** (in either name order), no new channel is created. The mission still completes and Authority is still awarded.

### Breaking an Alliance

Use `/diplo break-alliance [target_hold]`. This is unilateral — only one hold needs to submit, and it takes effect when the queue is processed at the start of the next resolution.

**Effects:**
- The alliance is dissolved. Both holds' armies may still share provinces until the next turn resolves.
- If the alliance had been in place for a full year (**6 or more turns**), the breaking hold loses **−10 Reputation**.

### Declare Peace

Use `/diplo declare-peace [target_hold]`. **Both holds must submit the command targeting each other in the same turn** for peace to be declared. One-sided proposals have no effect.

**Effects:**
- The `at_war` state is removed.
- Each hold gains **+5 Reputation (Peace of Honour)** — but only if the war lasted **at least 4 turns** and saw **at least 2 battles** between the two holds. Wars that fall short of both thresholds grant no Reputation bonus.
- **Defender's Honour:** The hold that did **not** start the war receives an extra **+5 Reputation**, under the same 4-turn, 2-battle minimum.

### Defensive Pact

Use `/diplo propose-defensive-pact [target_hold]`. **Both holds must submit the command targeting each other in the same turn** for the pact to form.

A defensive pact works like an alliance for movement and battles (pact partners share provinces and fight on the same side), but it is defensive: when a hold is declared war upon, its pact partner receives a **war opportunity** (see above) rather than being drawn in automatically. If the opportunity lapses the pact is broken.

### Province Transfer

Use `/diplo transfer-province [province] [target_hold]`. Transfers control of a province that one hold currently **controls but does not own** to the other hold. **Both holds must submit the command targeting each other with the same province in the same turn** for the transfer to resolve. A one-sided submission has no effect.

The province must be an occupied/captured territory — provinces owned outright by the controlling hold cannot be transferred. The transfer resolves at end-of-turn: the controlling hold's control is removed and the receiving hold gains control.

### Cancel a Diplo Action

Use `/diplo cancel [action_type] [target_hold]` to cancel a diplomacy action you submitted this turn before it resolves.

---

## Section 11: Reputation

Every hold has a **Reputation Score**, a number from −100 to +100, starting at 0. It tracks how honourable or infamous the hold is perceived to be.

### Reputation Score and Tiers

| Tier | Score |
| --- | --- |
| **Honorable** | 80 to 100 |
| **Respected** | 30 to 79 |
| **Neutral** | −20 to 29 |
| **Dishonorable** | −61 to −21 |
| **Pariah** | −100 to −62 |

Use `/hold reputation` to see your hold's current score and tier.

### Reputation Deltas

| Action | Reputation Change |
|---|---|
| Promote Hold | +3 |
| Infamize Hold | −3 |
| Bribe Hostile Army (success) | −10 |
| Oversee Construction (Grove) | +1 |
| Research | +1 |
| Facilitate Foreign Trade | +1 |
| Lead Trade Mission with a partner off the map | See [Economic Missions](#economic-missions) |
| Downgrade an alliance (6+ turns) | −5 |
| Administrate Province | +1 |
| Execute (public success, or any failure) | −10 |
| Province Pillaged | −[Silver seized] to the hold controlling the pillaged province (applies to uncontested pillage and to the stockpile seized when a province is captured) |
| Fight alongside allies in a battle | +1 (to each allied hold on all allied sides) |
| Undeclared war combat | −5 to the attacking hold per battle where no `at_war` relation exists |
| Province capture without war | −5 to the capturing hold if no `at_war` relation with the controller (by battle or by uncontested occupation; stacks with the undeclared war combat penalty) |
| Declare War on an Honorable hold | −10 per battle/capture instance against that target on the declaration turn only (0 if no combat that turn) |
| Declare War on a Respected hold | −5 per battle/capture instance against that target on the declaration turn only (0 if no combat that turn) |
| Surprise attack (fight the target the same turn you declare war on them) | −35 (Honorable) / −25 (Respected) / −15 (otherwise, 0 if Pariah) — once per attacker/defender pair, stacks with the tiered penalty above |
| Break a long-standing alliance (6+ turns) | −10 |
| War-opportunity lapse (6+ turn bond, unexercised) | −20 |
| Declare Peace — Peace of Honour (4+ turns, 2+ battles) | +5 each |
| Defender's Honour (did not start the war, same threshold) | +5 additional to the non-initiating hold |

### Passive Reputation Changes

At the end of each turn resolution, passive reputation adjustments are applied. **A hold doing nothing earns +1 Reputation per turn** (the base peace bonus), provided it is not at war.

| Condition | Effect |
|---|---|
| You are **not at war** with anyone this turn | +1 (base peace bonus) |
| You hold the **High Seat** | +1 additional |
| You are allied with a **Dishonorable** hold | −1 per such ally |
| You are allied with a **Pariah** hold | −2 per such ally |
| Your alliance has lasted **6+ turns** *(bordering holds only)* | +1/turn to both holds |
| Alliance first reaches 6 turns *(bordering, one-time)* | +5 to both holds |
| **6 consecutive turns of peace** | +3 bonus; repeats every 6 turns |

> **Alliance adjacency requirement:** The long-standing alliance bonus and milestone only apply when the two allied holds share a border (at least one province from each hold is directly connected). Long-distance alliances do not qualify.

### Tier Effects

Reputation also changes combat strength (see [Combat Strength](#combat-strength-cs)). Beyond that:

- **Honorable** holds pay nothing for Recruit Character.
- **Pariah** holds cannot hire Huscarls and get no free Huscarls from levies.
- **Pariah** holds have 1 extra character slot.
- **Pariah** holds can bribe a Ringfort holder's armies.
- **Neutral**, **Dishonorable** and **Pariah** holds can be targeted by Rally Peasants.

---

## Section 12: Execution and Capture

The `/hold execute` and `/hold capture` commands are both **free actions** (do not use the character's turn order) available only to the Jarl. Both commands share the same target eligibility rules and roll mechanics.

**Capture resolves immediately** when the command is issued — no waiting for end-of-turn resolution.

**Execution is queued** and resolves before mission resolution each turn.

### Valid Targets

- Any member of your own hold, regardless of their location
- Any foreign character currently located at **your capital**
- Any prisoner your hold has (execute only)

Both orders are refused if your hold does not control its capital, and a character leading an army that is besieging your capital cannot be targeted.

### Global Per-Target Limit

A character may only be the target of **one** capture or execute attempt per turn, across all executors. Once any attempt (successful or failed) has been made against a character this turn, no further capture or execute orders may target them until the next turn's queue is cleared. This applies regardless of who made the previous attempt.

### Resolution

Both commands use a **d20 roll**. Success if roll ≤ threshold.

**Base threshold: 18** (modified by the authority difference between executor and target, capped at ±5)

| Modifier | Effect on Threshold |
|---|---|
| Each point of authority executor has above target (max +5) | +1 |
| Each point of authority target has above executor (max −5) | −1 |
| Secret order | −4 |
| Target is currently leading an army | −3 |
| Target is a foreign character (not in your hold) | −3 |

Threshold is capped between 1 and 20.

Because Authority is secret, the capture and execution panels show a **minimum** chance: the odds if the target's Authority were 5 or more above yours. The real roll uses both characters' actual Authority.

**On success (execute):** Target is marked dead. Their title, hold, and Discord roles are removed. A public announcement is posted to the graveyard channel and `#world-declarations` (unless secret). If the order was public, a notice is also posted to the **target's colocation channel**.

**On success (capture):** Target's status is set to `"captured"`. Title, Faction, Authority and Discord roles are **unchanged**. The target is held in your capital's jail with a jail thread and their pending orders are cleared. An announcement is posted to `#world-declarations` (unless secret). Captured characters cannot take actions until released.

**Secret successes are fully silent** — no colocation notice, and the target's hold orders channel is never notified regardless of outcome.

**On failure (execute):** The executor's hold orders channel is notified of the failure — this notification is always sent, even if the order was secret. If the order was public (not secret), the target's hold orders channel also receives a notification. A notice is always posted to the **target's colocation channel** (if one exists), visible to all characters sharing that province — this happens on any failure, even secret ones. Additionally, the **target is moved to their hold capital** when a roll fails.

**On failure (capture):** The executor's hold orders channel is notified of the failure — this notification is always sent, even if the order was secret. If the order was public (not secret), the target's hold orders channel also receives a notification. Additionally, the **target is moved to their hold capital** when a roll fails.

A Jarl may execute as many valid targets as they wish per turn — each is processed independently, subject to the global per-target limit above.

### Prisoners and Jail Threads

Prisoners are held at their captor's capital. Each prisoner has one private thread in `#jail`. It holds the prisoner and the captor hold's active members at the place the prisoner is held, and the members are updated every resolve. If the captor's capital moves, the prisoner moves with it at the next resolve (unless the new capital is itself in enemy hands). The thread stays the same, so its history is kept.

### Releasing Captured Characters

A Jarl can release a prisoner at any time from `/hold prisoners`. No roll is needed. The prisoner is freed immediately and may act normally next turn. Releasing a prisoner also cancels any execution you had queued for them.

### Transferring Prisoners

A Jarl can hand a prisoner to another active hold from `/hold prisoners`. This happens immediately, and the receiving hold does not need to accept. The prisoner moves to the new captor's capital (unless that capital is in enemy hands) and keeps their jail thread, whose members switch to the new captors. Any execution the old captor had queued for them is cancelled. A prisoner can't be transferred to their own hold; release them instead.

### Escape

A prisoner may attempt to escape with `/player escape` (or from `/hold prisoners`), **once per game year**:

- **Chance:** for every resolve spent captured, the chance rises by **5% + 1% per 10 Authority** (rounded down), up to **80%**. The count of resolves carries over through transfers and resets when the prisoner is freed. Prisoners keep their Authority while captured, so high-Authority prisoners escape much sooner:

| Authority | Per resolve | Resolves to reach 80% |
|---|---|---|
| 0 | 5% | 16 |
| 50 | 10% | 8 |
| 100 | 15% | 6 |
| 200 | 25% | 4 |

- **Assist (+ up to 20%) is a betrayal:** any free, non-Jarl member of the **captor's** hold may secretly help one of their hold's prisoners escape, from `/hold prisoners`. It is a free action that stays on from turn to turn until withdrawn or the prisoner leaves the hold's hands (freed, escaped, died or transferred). Their Jarl is not told. Each assister adds **Authority × 0.4%** (+20% at 50 Authority); all assists together add at most **+20%**, so the final chance can reach **100%**. Assisters who are captured, die, leave the hold or become Jarl stop counting.
- **Rescue (+75%):** if a member of the prisoner's **own** hold has a pending **Infiltrate Province** order on the province where the prisoner is held, the prisoner's escape attempts that turn get **+25%, plus 2% per point of the infiltrator's Authority**, up to **+75%** (reached at 25 Authority). Only the best infiltrator's bonus counts, however many hold members infiltrate. If the escape succeeds, every such infiltrator returns home with the prisoner (to the same destination) and their Infiltrate Province order ends. If the prisoner doesn't escape, the infiltration resolves as normal at end of turn.
- **Guards (− 5% per 2 Silver):** the captor's Jarl may pay **2 Silver per turn for every −5%** on a prisoner, up to 40 Silver (−100%), so the chance can fall to **0%**. Setting or raising a guard pays this turn's cost immediately; lowering it gives no refund. Each resolve charges the next turn; a hold that can't pay for every guard keeps what it can afford (prisoners in name order) and is told. Guards (and assists) end when the prisoner is freed or changes hands.
- **Final chance** = base + assist + rescue − guards, between 0% and 100%. The prisoner sees the full breakdown.
- The roll happens immediately. A failed attempt still uses up that year's attempt, and the captor is told.
- **Exposing traitors:** after a **successful** escape, each assister is exposed in their own (the captor) hold's orders channel with a **(100 − Authority)%** chance, rolled separately (100% at 0 Authority, 50% at 50, 0% at 100 or more). A failed escape never exposes anyone.
- **On success:** the prisoner is freed and goes to their hold capital. If the captor controls that capital, they go to the nearest province the captor doesn't control, preferring one their own hold controls. Both holds are told, and the escape is announced in `#world-declarations`.

Prisoners are also freed when their own hold takes the province they are held in. If another hold takes it, that hold becomes their captor.

---

## Section 13: Letters

Characters can write letters to other holds — or issue public world declarations — via `/letter write`. Letters are **not delivered immediately** — they are staged as "Pending" and dispatched during turn resolution.

### Recipients

- **Hold letters:** Select any hold as the recipient. At dispatch, the letter appears in that hold's private thread in the letters channel, showing the sender's character name, title, and faction.
- **World declarations:** Select **"World"** as the recipient. At dispatch, the letter is posted publicly to the main letters channel, visible to all players. Use this for proclamations, ultimatums, or any announcement intended for the entire server.

### Dispatch Rules

Every hold can send **one letter per turn**: the Jarl's most recent letter, or the hold's most recent if the Jarl wrote none. With Runes 2, **all pending letters** are sent.

The limit covers hold letters and world declarations together.

### Outlaw Letters

Outlaw characters may also write letters. A personal private thread in the letters channel serves as their mailbox. They can send **one letter per turn**, their most recent, whatever anyone's tech.

### Player-to-Player Letters

Characters may also send private letters directly to a named character. The letter is delivered to that character's personal thread, visible only to the recipient.

**Dispatch limit:** Player-to-player letters have their own limit for each sender, separate from the hold's. The same rules apply. A hold member can send one hold letter and one personal letter in the same turn.

---

## Section 14: Faction Elimination

A hold that ends a turn with **no armies and no controlled provinces** is automatically **eliminated** at resolution.

When elimination is triggered:
- The hold is dissolved and its Discord role is removed.
- Its orders channel and team-chat channel are deleted.
- Its private diplomatic channels (created via Establish Relations) are archived, not deleted: renamed with an `archived-` prefix, locked to read-only for other holds, and hidden from everyone else.
- All non-dead characters in the hold are converted to **Outlaw** status — they retain their character name and Authority but have no hold affiliation. This includes characters who were captured at the time of elimination (they remain captured but lose their faction).

Prisoners held by the eliminated hold are freed.

Outlaw survivors may subsequently attempt `/social rally-peasants` if they meet the Authority requirement, or may potentially be absorbed by another hold if one has an open character slot.

> **Eliminated dead:** Characters who were dead at the time of elimination are not converted — they have already been removed from play.

> **Siege timing:** A hold whose last army is destroyed and whose last province is captured in the same resolution pass will be eliminated that turn. Do not allow your only remaining army to be besieged with no reinforcements incoming.

---

## Section 15: Summary of Derived Stats

The bot recalculates province stats before and after each resolution. This is what goes into them.

### Province Stats Formula Reference

**Tax and manpower regen:** the province type's base.

**Tax stockpile cap:** the province type's base, Seafaring 3 (+2), Smokehouse (+1).

**Manpower stockpile cap:** the province type's base, Seafaring 3 (+2), Smokehouse (+1).

**Silver bonus when taxing:** Silver Mine (+3), Harvest (+2).

**Extra units when recruiting levies:** Thaw (+1).

**Passive Silver income:** a Mead Hall pays half the number of provinces you own, rounded down, every turn.

Building discounts are in [Section 6](#building-discounts).
