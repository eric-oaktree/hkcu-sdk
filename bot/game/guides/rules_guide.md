# {{ game }}: Rules Guide
_Built with the HKCU SDK_

This guide explains the rules of {{ game }}, set in {{ setting }}. For how to give orders through Discord, see the [Player Command Guide](/bot).

It describes what the bot does. If anything else you've read disagrees with it, this guide is correct.

---

## Table of Contents

[[contents]]

---

## Section 1: Turn Structure

The game is played in **turns**. Turns are grouped into seasons, and {{ year }} turns make a year.

### Seasons

{{ g.season_table() }}

### Resolution Order

Each turn, every character submits one order. At the end of the turn, resolution runs in a fixed sequence:

1. **Queues** are processed first, before any order: executions, then diplomacy (alliances and pacts, then breaks and downgrades, then peace, then war declarations). Expired war opportunities are also swept here.
2. **Sally Out** resolves before every other order, so a garrison that leaves its Fortress is in the field for this turn's battles.
3. **Social and economic orders** resolve in this order: {{ g.listed('travel', 'slander_opponent', 'bestow_praises', 'promote_self', 'promote_clan', 'infamize_clan', 'establish_relations', 'counterspy', 'conduct_experiments', 'transfer', 'produce_siege_weapons', 'hire_samurai', 'rally_samurai', 'lead_trade_mission', 'facilitate_foreign_trade', 'tax_province', 'research', 'administrate_province', 'recruit_levies', 'firearm_drill', 'bribe_hostile_army', 'recruit_character', 'oversee_construction', 'remove_building') }}{% for o in g.custom_orders %}, {{ o.name }}{% endfor %}.
4. **Assault Management** orders are read: armies are marked for assault{% if g.siege_weapons %} and siege weapon fire is queued{% endif %}.
5. **Lead Army** orders resolve, including armies that meet on the march.
6. These resolve next, in this order: {{ g.listed('claim_daimyo', 'claim_shogunate', 'rally_peasants', 'track_down') }}.{% if g.allows('track_down') %} Track Down is last because it reports where characters end the turn.{% endif %}
7. **Income and other per-turn effects** apply: {% if g.tech('capital_free_levies') %}free levies in the capital, {% endif %}{% if g.built('seat') %}Court income, {% endif %}{% if g.bonuses('income') or g.bonuses('knowledge_per_turn') %}income from tech and buildings, {% endif %}{% if g.guns and g.built('guns_per_turn') %}gun production, {% endif %}{% if g.has('reputation') %}and passive Reputation changes{% else %}and others{% endif %}.
8. **Battles** are fought automatically wherever opposing armies share a province. Where a siege is under way, an assault (besiegers against garrison) comes first and uses the Fortress modifiers; then any battle between rival field armies uses the province's terrain. If nobody assaults, the siege timer ticks before the field battle.
9. **Infiltrate Province** resolves after battles, so reports show armies as they stand afterwards.
10. **Cleanup:** {% if g.season_with('winter') %}Winter attrition, {% endif %}faction elimination, capital relocation and pillage. Then tax and manpower stockpiles regenerate. A stockpile does not regenerate in a turn when it was collected, pillaged, captured or sabotaged, nor in a province controlled by a clan other than its owner.
11. **New tech advances** are offered to each clan that earned one.

---

## Section 2: Characters

Clans are made up of characters. Each character is controlled by a player, or by the ruling Daimyo if the team has fewer players than character slots.

### Character Slots

| Condition | Slots |
|---|---|
| Any clan | {{ characters.slots }} |
{% if g.has('supreme') %}
| The Shogunate's clan | {{ characters.slots_supreme }} |
{% endif %}
{% if g.tech('character_slots') %}
| Tech | {{ g.sources('character_slots') }} |
{% endif %}
{% if characters.slots_pariah_bonus and g.has('reputation') %}
| Pariah clans | {{ signed(characters.slots_pariah_bonus) }} |
{% endif %}

{% if g.has('captivity') %}Captured and dead{% else %}Dead{% endif %} characters do not count toward the limit.

### Character Death and Recruitment

Characters can die in battle (see Section 8) or be executed (see Section 12).{% if g.has('captivity') %} They can also be captured (see Section 12). **Captured** characters retain their Title, Faction and Authority but cannot take any actions until they are released or escape.{% endif %}


{% if g.has('captivity') %}
While captured, a character's Discord access is automatically restricted:
- They **cannot** send messages to their clan's team chat or orders channel (read-only).
- They have a private **jail thread** in the `#jail` channel. Only they and their captors' members at the place they are held can see it, and it is the only place in `#jail` they can write.
- In the colocation channel for their current location, they can read but cannot send messages, create threads, or add reactions.

A capture made with `/clan capture` applies these restrictions straight away; captures from battle or Counterspy apply them at the resolve. Being freed lifts them straight away.

{% endif %}
If your clan is below its character limit, you may gain characters in these ways:

{% if g.tech('recruit_character') %}
- **Recruit Character** (requires {{ g.req('recruit_character') }}): costs {{ characters.recruit_cost }} Mon{{ g.honorable_price() }} and must be taken in your capital. Instead of a new NPC, you may **revive a fallen player**: they rejoin your clan at your capital with no title and Authority 0, at the same cost. If two clans revive the same player in one turn, the first order resolved wins and the other clan is not charged.
{% endif %}
- **Invitation** (`/clan invite`, free): your Daimyo may invite any player at your capital, whether a Ronin or a member of another clan (but not a Daimyo{% if g.has('captivity') %} or a prisoner{% endif %}). The player accepts with `/player clan` before the next resolve, while still at your capital and while you have an open slot. A member of another clan who accepts **defects**: they leave their old clan, lose their title and this turn's order, and give up command of any army (the army stays with the old clan).


Any member other than a Daimyo may also **leave their clan** with `/player clan` and become a Ronin. This clears their title and order, and they give up command of any army.

Joining, defecting, leaving and being revived take effect on Discord at once: the old clan and title roles are removed and the new clan role is added, the player leaves the old clan's letter thread{% if g.has('captivity') %} and the jail threads of its prisoners{% endif %}, and joins the new clan's letter thread.

---

## Section 3: Missions

Each turn, every character submits exactly one mission. **Two characters of the same clan may not perform the same mission in the same province on the same turn** (enforced at order time for most economic and political missions).

Missions marked with ✦ have prerequisites.

{% if g.letters %}
**Orders by letter:** Orders don't move your character. Your character can act in the province they are in, or send an order by letter to a province {% if g.pack.letter_range %}up to {{ count(g.pack.letter_range, 'province') }} away, counting every border, mountains included{% else %}any distance away{% endif %}. Orders by letter work the same and cost nothing extra. Orders run from the capital, {% if g.has('supreme') %}such as Claim Shogunate, {% endif %}count the distance to the capital.

**In person only:** some orders can't be given by letter: {{ g.listed('lead_army', 'assault_management', 'sally_out', 'firearm_drill', 'infiltrate_province', 'counterspy', 'claim_daimyo', 'rally_peasants') }}. Your character must already be there: use **Travel** on an earlier turn, which takes that turn's order. For orders to an army, that is where the army is; for orders run from the capital, such as Counterspy, it is the capital.

The bot refuses an order your character is in the wrong place for, and cancels it at resolution if that has become true since.

{% elif g.pack.require_presence %}
**Being there:** Orders don't move your character. To act in a province, your character must already be there: use **Travel** on an earlier turn, which takes that turn's order. Orders run from the capital, such as Counterspy, need your character at the capital. Leading, drilling or assaulting with an army needs your character where the army is. The bot refuses an order your character is in the wrong place for, and cancels it at resolution if they are no longer there.

{% endif %}
### Economic Missions

| Mission | Effect | Requirement |
|---|---|---|
| Tax Province | Collect the province's Tax Stockpile as Mon{{ g.also('tax_province') }} | Owned and controlled province |
| Recruit Levies | Convert the province's Manpower Stockpile into units{{ g.also('recruit_levies') }}{% if g.season_with('winter') %}; no levies can be raised in Winter{% endif %} | Owned and controlled province |
| Oversee Construction | Build a building in the province, paying its Mon cost{{ g.also('oversee_construction') }}{% if g.tech('construction_knowledge') %}; extra Knowledge from {{ g.sources('construction_knowledge') }}{% endif %} | Owned and controlled province |
| Remove Building | Demolish one building other than a Fortress{{ g.also('remove_building') }} | Owned and controlled province |
| Lead Trade Mission | Earn {{ economy.trade_income }} Mon and {{ economy.trade_knowledge }} Knowledge, plus bonuses from buildings and the trade partner (below){{ g.also('lead_trade_mission') }} | Coastal, owned and controlled province |
| Facilitate Foreign Trade | Open your ports, so clans trading with you this turn deliver their bonus ({{ g.change('lead_trade_mission', 'partner_mon') }} Mon and {{ g.change('lead_trade_mission', 'partner_knowledge') }} Knowledge) to you{{ g.also('facilitate_foreign_trade') }}; one per clan per turn | Coastal, owned and controlled province |
{% if g.built('laboratory') %}
| Conduct Experiments ✦ | Convert Mon to Knowledge, {{ g.order('conduct_experiments', 'mon_per_knowledge') }} Mon for 1 Knowledge{{ g.also('conduct_experiments') }} | {{ g.building_names('laboratory') }} in the province |
{% endif %}
| Transfer | Send Mon{% if g.guns %} or guns{% endif %} from your clan to another; your character does not move{{ g.also('transfer') }} | — |
{% if g.tech('administrate_province') %}
| Administrate Province ✦ | Collect both the Tax and Manpower Stockpiles in one order{{ g.also('administrate_province') }} | {{ g.req('administrate_province') }}; owned and controlled province |
{% endif %}
{% if g.tech('recruit_character') %}
| Recruit Character ✦ | Recruit a new character for your clan for {{ characters.recruit_cost }} Mon{{ g.also('recruit_character') }} | {{ g.req('recruit_character') }}; capital; below the character limit |
{% endif %}

**Trade partners:**

{% if g.pack.trade_partners %}
{{ g.trade_table() }}

You may also trade with another player's clan. Your own yield has no bonus, and the target clan receives {{ g.change('lead_trade_mission', 'partner_mon') }} Mon and {{ g.change('lead_trade_mission', 'partner_knowledge') }} Knowledge, **provided it has a character running Facilitate Foreign Trade the same turn**. If not, no bonus is delivered.
{% else %}
Trade is between player clans. The target clan receives {{ g.change('lead_trade_mission', 'partner_mon') }} Mon and {{ g.change('lead_trade_mission', 'partner_knowledge') }} Knowledge, **provided it has a character running Facilitate Foreign Trade the same turn**. If not, no bonus is delivered.
{% endif %}
{% if g.guns and g.pack.gun_traders() and g.tech('buy_guns') %}

With {{ g.req('buy_guns') }} you may buy guns from partners that sell them, at {{ economy.gun_cost }} Mon each. They are added to your clan's stockpile.{% if g.has('reputation') %} The Reputation cost is the same however many you buy.{% endif %}
{% endif %}

**Trading with another clan:**
- The target clan must own at least one **coastal province**.
- Your clan may trade with each other clan **once per turn**.
- You cannot trade with a clan you are **at war** with.

{% if g.has('supreme') %}
**Shogun trade tribute:** If the Shogunate is held by another clan, the Shogun **automatically receives a bonus equal to {{ g.order('lead_trade_mission', 'tribute_percent') }}% of the Mon earned across all eligible trading clans (rounded down)** at the end of trade resolution — this is new Mon generated for the Shogun, not deducted from anyone. This applies to all clans except the Shogun itself and any clan currently at war with the Shogun or their allies. Trades that directly target the Shogun clan (domestic trade sending Mon to them) are excluded from the calculation — only the Mon earned *by* the trading clan counts. The tribute is collected automatically; there is no opt-out.

{% endif %}
### Military Missions

| Mission | Effect | Requirement |
|---|---|---|
| Sally Out | Turn a besieged garrison into a field army in the same province. The garrison is emptied and the siege ends; the new army cannot retreat into the Fortress while hostile armies remain{{ g.also('sally_out') }} | Owned province with an active siege and a garrison |
| Lead Army | Move an army up to {{ count(combat.move_range, 'province') }}{% if g.tech('friendly_move_range') %}, or further through friendly territory with {{ g.sources('friendly_move_range') }}{% endif %}; your character moves with it{{ g.also('lead_army') }} | — |
| Hire Samurai | Recruit up to {{ g.order('hire_samurai', 'max_units') }} Samurai at {{ g.cost(g.pack.elites) }} Mon each{% if g.bonuses('elite_discount') %}, less with {{ g.bonuses('elite_discount', -1) }}{% endif %}{% if g.gains('hire_samurai') %}; {{ g.gains('hire_samurai') }} if any are hired{% endif %}{% if g.has('reputation') %}; Pariah clans cannot hire{% endif %} | Owned and controlled province |
| Rally Samurai ✦ | Recruit up to {{ g.order('rally_samurai', 'max_units') }} Samurai at {{ g.cost(g.pack.elites, supreme=True) }} Mon each{% if g.bonuses('elite_discount') %}, with the same discounts{% endif %}{{ g.also('rally_samurai') }} | Your clan has the Shogunate |
{% if g.siege_weapons %}
| Produce Siege Weapons ✦ | Recruit one Siege Weapons unit for {{ g.cost(g.pack.siege_units) }} Mon{{ g.also('produce_siege_weapons') }} | {{ g.building_names('siege_works') }} in the province |
{% endif %}
| Assault Management | Assault a Fortress you are besieging{% if g.siege_weapons %}, or fire siege weapons at it{% endif %}{{ g.also('assault_management') }} | Your army is besieging a Fortress |
{% if g.guns %}
| Firearm Drill | Convert levies in one army to Firearm Levies, using 1 gun each. You choose how many of each type to convert, and the bot converts as many as your units and guns allow, in this order: {{ g.drill_order() }}. A drilled army cannot move that turn{{ g.also('firearm_drill') }} | Guns in the clan stockpile |
{% endif %}
{% if g.tech('bribe_army') %}
| Bribe Hostile Army ✦ | Bid Mon to take over the hostile armies in a province (see below){% if g.change('bribe_hostile_army') != '0' %}; {{ g.change('bribe_hostile_army', 'authority') }} Authority whatever happens{% endif %} | {{ g.req('bribe_army') }} |

#### Bribing armies

The province must be within {{ count(g.pack.order('bribe_hostile_army', 'range'), 'province') }} of one you control or of one of your armies. Your bid must **exceed the combined CS** of every eligible hostile army there; leaders don't add to it. If it does, all of them join your clan{% if g.gains('bribe_hostile_army', ('authority',)) %} ({{ g.gains('bribe_hostile_army', ('authority',)) }}){% endif %}. If it doesn't, nothing changes. **The Mon is spent either way.**

Some armies are not eligible:

{% if g.tech('bribe_immunity') %}
- **Led armies** of a clan with {{ g.req('bribe_immunity') }}. Armies without a leader can always be bribed.
{% endif %}
- **Armies of the clan that controls a Fortress there.** A Fortress of any level protects them, but never the armies besieging it. {% if g.has('reputation') %}Pariah clans ignore this protection.{% endif %}
{% if g.built('seat') %}
- **Any army in a province with a Court.** The bribe fails automatically{% if g.has('reputation') %}, for Pariah clans too{% endif %}.
{% endif %}
{% endif %}

### Social Missions

| Mission | Effect | Requirement |
|---|---|---|
| Research | Gain {{ economy.research_knowledge }} Knowledge{% if g.bonuses('research_knowledge') %}, plus extra with {{ g.bonuses('research_knowledge') }}{% endif %}{% if g.bonuses('research_income') %}; gain Mon with {{ g.bonuses('research_income') }}{% endif %}{{ g.also('research') }} | Owned and controlled province |
| Travel | Move character to any province{% if g.order('travel', 'range') %} up to {{ g.order('travel', 'range') }} away, counting every border{% endif %}, or follow another character to the location they occupied at the start of the turn{% if g.order('travel', 'range') %}, if that is within range{% endif %}{{ g.also('travel') }} | — |
| Slander Opponent | Target character: {{ g.change('slander_opponent', 'target_authority') }} Authority ({{ g.change('slander_opponent', 'target_authority_ronin') }} if actor is Ronin){% if g.gains('slander_opponent') %}; actor: {{ g.gains('slander_opponent') }}{% endif %}; announced publicly in #world-declarations (attacker's name not revealed) | — |
| Bestow Praises | Target character: {{ g.change('bestow_praises', 'target_authority') }} Authority ({{ g.change('bestow_praises', 'target_authority_ronin') }} if actor is Ronin){% if g.gains('bestow_praises') %}; actor: {{ g.gains('bestow_praises') }}{% endif %}; announced publicly in #world-declarations | — |
| Promote Self | {{ g.change('promote_self', 'authority') }} Authority ({{ g.change('promote_self', 'authority_ronin') }} if Ronin){{ g.also('promote_self', 'authority') }}; announced publicly in #world-declarations | — |
| Establish Relations | Create a private Discord channel with a target clan{{ g.also('establish_relations') }} | — |
| Promote Clan | Raises your clan's standing: {{ g.gains('promote_clan') or 'no change' }}. Announced publicly in #world-declarations. Character does not move | — |
| Infamize Clan | Shames your own clan: {{ g.gains('infamize_clan') or 'no change' }}. Announced publicly in #world-declarations. Character does not move | — |
| Infiltrate Province | Drain target province's Tax and Manpower Stockpile by {{ g.order('infiltrate_province', 'stockpile_drain') }} each (omit with `sabotage: False` for stealth); deliver full province intel (stats, buildings, armies present) to your faction orders channel; {% if g.has('captivity') %}{{ g.order('infiltrate_province', 'capture_chance') }}% capture chance + {% endif %}{{ g.order('infiltrate_province', 'kill_chance') }}% kill chance, {% if g.has('captivity') %}each {% endif %}raised by 1 percentage point per point of Authority of the highest-Authority army leader in the province (any clan){% if g.gains('infiltrate_province') %}; {{ g.gains('infiltrate_province') }}{% if g.has('captivity') %} (also if captured){% endif %}{% endif %}{% if g.bonuses('spy_defense') %}; both chances are higher where the controlling clan has {{ g.bonuses('spy_defense') }}{% endif %}; a sabotaged province does not regenerate either stockpile that turn | — |
| Counterspy | {% if g.pack.require_presence %}The character must be at the clan capital.{% else %}The character moves to the clan capital.{% endif %} One enemy spy is picked at random from those running **Infiltrate Province**{% if g.allows('rally_peasants') %} or a Ronin running **Rally Peasants**{% endif %} in a province you **Control**. Chance to catch them = {{ g.order('counterspy', 'catch_chance') }}% + {{ g.order('counterspy', 'catch_per_authority') }}% per point your Authority exceeds the spy's (clamped 0–100%); the player does not choose the target. On a miss the spy's province (but not faction) is revealed. {% if g.has('captivity') %}Whoever is caught is captured. Targeted spies deliver intel first before the capture roll is applied.{% else %}Whoever is caught is sent home, and a spy learns nothing.{% endif %}{% if g.allows('rally_peasants') %} Catching a Ronin doing Rally Peasants resets their agitation progress.{% endif %}{{ g.also('counterspy') }} | — |
| Track Down | Reveal a named character's current location, active mission and end-of-turn destination. Always succeeds. The report is posted to your orders channel. Your character does not move{{ g.also('track_down') }} | — |
| Rally Peasants ✦ | Found a new clan where you stand (see below) | No clan (Ronin); Authority above the controlling Daimyo's; once per game |
| Claim Daimyo | Challenge your clan's current Daimyo for leadership | — |
| Claim Shogunate ✦ | Claim the Shogunate, the supreme position | Must be a Daimyo; conditions in Section 9 |

{% if g.custom_orders %}
### Special Missions

These exist only in {{ game }}. Give them with `/special`. The price is paid even if the attempt fails.

| Mission | Effect | Cost | Requirement |
|---|---|---|---|
{% for o in g.custom_orders %}
| {{ o.name }} | {{ o.effect }} | {{ o.cost or '—' }} | {{ o.needs }} |
{% endfor %}

{% endif %}
{% if g.allows('rally_peasants') %}
### Rally Peasants — Detailed Rules

**Rally Peasants** is a special mission available exclusively to **Ronin** (characters with no clan affiliation). It is how a Ronin can re-enter the game as a fully independent faction by agitating the local population and founding a new clan.

#### Who Can Use It

- You must currently be a **Ronin** — i.e., have no clan. Characters belonging to any clan cannot use this mission.
- This mission can only be used **once per game per character**. A character who has already successfully founded a clan cannot use it again.
- You must supply a **clan name** when submitting the order. The name must not already be taken by an existing clan; capital letters don't make a name different. If two Ronin found clans with the same name in the same turn, only the first succeeds; the other keeps their agitation progress and can resubmit under a new name.

#### Target Province Requirements

{% if g.has('reputation') %}
You act against the clan that controls the province you are in. It depends on that clan's Reputation. An uncontrolled province is always allowed.

**Reputation tiers that can be targeted:** {{ g.rally_tiers() or 'none' }}.
{% if g.rally_tiers(False) %}

**Reputation tiers that block the action:** {{ g.rally_tiers(False) }}. Their good standing keeps the population loyal.
{% endif %}
{% else %}
Any province will do, controlled or not.
{% endif %}

{% if g.built('seat') %}
**Court blocks Rally Peasants:** If the province contains a **Court**, Rally Peasants always fails there, with no progress recorded. The controlling clan is told that an attempt was thwarted.
{% endif %}

#### Authority Check

Your **Authority** must exceed the controlling Daimyo's Authority. If the province is uncontrolled, the controlling Daimyo's Authority counts as 0, so you still need Authority above 0. If you fail the authority check at resolution, the mission fails with no progress recorded.

#### Multi-Turn Agitation

Rallying peasants is not a single-turn action — it requires sustained effort over multiple consecutive turns in the same province. {% if g.has('reputation') %}The number of successful turns required depends on the controlling clan's Reputation:

{{ g.rally_table() }}
{% else %}It takes {{ count(g.pack.rally_attempts('neutral'), 'successful turn') }} against a clan, or {{ g.pack.rally_attempts('') }} in an uncontrolled province.
{% endif %}

Each turn you run Rally Peasants in the **same province** and pass the Authority check, your agitation count increases by 1. You do not have to agitate every turn — you can stay in the province and run a different mission, which pauses progress without resetting it and makes you immune to Counterspy that turn. You can even Travel away and return; **progress only resets if you submit Rally Peasants while in a different province.** The core decision is timing: pick the right moment to agitate and advance your count, or lie low and wait for the counterspy threat to pass.

When you submit the order, the bot tells you your current attempt number out of the threshold (e.g. "attempt 2/3"), so you always know how much progress you have.

#### Warning to the Defending Clan

Each turn your agitation attempt succeeds (whether or not the threshold is reached), the controlling clan receives a message in their orders channel: *"The peasants in [province] are agitated."* This is a deliberate warning — they know something is happening but not who is behind it. They can attempt to catch you with **Counterspy**.

#### Counterspy Risk

Any clan that controls the province can assign a character to **Counterspy**. A counterspy can catch characters running Rally Peasants (alongside Infiltrate Province operatives). If caught:

{% if g.has('captivity') %}
- You are **captured** and moved to the captor's dungeon.
{% endif %}
- Your Rally Peasants progress is **completely reset** — all prior turns of agitation are lost.
{% if g.has('captivity') %}
- You must escape or be released before you can try again.
{% endif %}

The chance is: **{{ g.order('counterspy', 'catch_chance') }}% + {{ g.order('counterspy', 'catch_per_authority') }}% per point the counterspy's Authority exceeds yours** (clamped to 0–100%).

#### On Success: What You Get

When you reach the threshold, the following all happen automatically at resolution:

1. **New clan created** — the clan name you specified is registered.
2. **Province ownership claimed** — the province becomes the new clan's **capital** and **owner**. Control is **not** immediately granted — the rebel army must assert it through normal battle and occupation mechanics. If the old clan still has armies present, combat occurs first; if the province is undefended, the rebel army occupies it naturally.
3. **Starting army** — the province's Manpower Stockpile is converted into a rebel army of the **province's native levy type** at **{{ rebellion.levies_per_manpower }}× the stockpile amount**, plus a base of **{{ rebellion.levies }} {{ g.default_levy }}** (so even a drained province raises a force), located in the founding province. The stockpile is then zeroed out. The exact size is not publicly announced. The rebel army fights or occupies **the same turn** it is raised.
4. **Your character** is made **Daimyo** of the new clan.
5. **War with the controlling clan** — the new clan is automatically **at war** with the clan that controlled the province, so the rebel army {% if g.has('reputation') %}takes no undeclared-war or capture-without-war Reputation penalties{% else %}may attack it at once{% endif %}. The controller's allies and pact partners are **not** drawn in and receive no war opportunity. No war is created if the province was uncontrolled.
6. **Discord infrastructure** — a clan role, orders channel, and team-chat channel are created automatically. You gain access to them immediately.
7. **Public announcement** — a message is posted in #world-declarations announcing the founding of your clan and the war.

Your new clan starts with **0 Mon** in the treasury and no tech levels.

#### Strategic Notes

- A province with a large Manpower Stockpile gives you a bigger starting army.
- The clan that controlled the province keeps **control** until your army defeats any defenders or occupies it unopposed. If they have armies there, expect a battle at once.
- The controlling clan is warned every turn, so long agitation gives them more chances to catch you.
- You are only exposed on turns when you submit Rally Peasants. On any other turn you are safe from Counterspy, but make no progress.

{% endif %}
---

## Section 4: Resources

### Mon (Currency)

Mon is your clan's spendable currency, held in the **clan treasury**. It is spent on military recruitment, buildings, and special actions. The main source of Mon is taxing your provinces.

When you tax a province, you collect its entire **Tax Stockpile**{% if g.bonuses('tax_yield') %}, plus a bonus from {{ g.bonuses('tax_yield') }}{% endif %}. The stockpile then resets to zero and begins regenerating next turn.{% if g.bonuses('income') %} These also pay Mon every turn: {{ g.bonuses('income') }}. Buildings pay while you own and control their province.{% endif %}

### Knowledge

Knowledge fills a shared pool and, each time it reaches a threshold, earns a permanent **tech advance** (see Section 7). You gain it from trade missions{% if g.pack.order('travel', 'knowledge') > 0 %}, research and travel{% else %} and research{% endif %}.{% if g.built('laboratory') %} Conduct Experiments converts Mon into it.{% endif %}{% if g.officers('tax_knowledge') %} Taxing gives it to holders of some titles: {{ g.officers('tax_knowledge') }}.{% endif %}{% if g.tech('construction_knowledge') %} So does construction, with {{ g.sources('construction_knowledge') }}.{% endif %}{% if g.bonuses('knowledge_per_turn') %} These give it every turn: {{ g.bonuses('knowledge_per_turn') }}.{% endif %}

{% if g.guns %}
### Guns

Guns are held in your clan's stockpile. {% if g.pack.gun_traders() and g.tech('buy_guns') %}You can buy them on trade missions with {{ g.req('buy_guns') }}, at {{ economy.gun_cost }} Mon each. {% endif %}{% if g.built('guns_per_turn') %}These buildings make them each turn: {{ g.buildings('guns_per_turn') }}. {% endif %}Firearm Drill uses 1 gun for each levy it converts to Firearm Levies.

{% endif %}

### Tax Stockpile and Manpower Stockpile

Every province generates two stockpiles each turn:

- **Tax Stockpile**: collected as Mon with Tax Province{% if g.tech('administrate_province') %} or Administrate Province{% endif %}

- **Manpower Stockpile**: turned into units with Recruit Levies{% if g.tech('administrate_province') %} or Administrate Province{% endif %}

Both grow by their **Regen** value each turn, up to their **Cap**. Whatever would go over the cap is lost. A stockpile does not regenerate in the turn it was collected. Provinces controlled by a clan other than their owner do not regenerate until the owner regains control{% if g.season_with('consolidate') %} or the controller becomes the owner at the end of {{ g.season_with('consolidate') }}{% endif %}.

---

## Section 5: Provinces

### Province Types

{{ g.province_table() }}

**Urban** provinces get the tech bonuses that apply to urban provinces{% if g.tech('urban_building_slots') %} and extra building slots{% endif %}.

Your clan has one **Capital** province, which may get further bonuses from tech. If another clan takes control of it, your capital moves at the end of resolution to your largest remaining province: by province type first, then by Tax and Manpower regen, preferring provinces you both own and control.

### Province Stats

Tax and manpower regenerate by the same rules. [Section 15](#section-15-summary-of-derived-stats) lists everything that changes regen and caps. A new building or tech level takes effect in the next resolution.

### Province Control and Ownership

Every province has both an **Owner** and a **Controller**. At game start, all provinces are controlled by their owners.

- **Province Owner**: who may tax, recruit and build there.{% if g.season_with('consolidate') %} Changes only at the end of {{ g.season_with('consolidate') }}.{% endif %}

- **Controlled by**: who occupies the province now. Changes immediately when the province is captured.

{% if g.season_with('consolidate') %}
At the end of {{ g.season_with('consolidate') }}, every province where the Controller differs from the Owner transfers **full ownership** to the controlling clan.
{% endif %}

Economic missions (taxing, recruiting, building and so on) require an owned province; social missions such as Travel and Infiltrate Province, and Lead Army, may be conducted elsewhere.{% if g.letters %} Your character must be there, or in range to order by letter.{% elif g.pack.require_presence %} Either way, your character must be there first.{% endif %}

Most productive actions require you to both own and control a province.

### Province Connections

Armies can only move between connected provinces. Three kinds of border have extra rules:

- **River crossings** and **ocean crossings** reduce the attack of the side that crosses (see Section 8). Later battles in the same province do not, provided your army has not left it.
- **Mountain borders** are impassable{% if g.tech('cross_mountains') %} without {{ g.req('cross_mountains') }}{% endif %}.

### Terrain

Every province has a terrain type, which sets the combat modifiers for battles there (see Section 8). Some units fight better on some terrain; the table in [Unit Types](#unit-types) shows which.

### Non-aligned Provinces

At game start, some provinces may belong to no clan. These **non-aligned provinces** take no actions and their garrisons do not grow. They are always at war with every clan.

{{ g.garrison_table() }}

### Vision

Each turn, your clan can see foreign armies **{{ g.vision() }}** of any province you own, and in the province where your own character stands.{% if g.tech('vision_range') %} Tech extends the distance: {{ g.sources('vision_range') }}.{% endif %}

---

## Section 6: Buildings

### Building Slots

Each province has **{{ economy.building_slots }} building slots**{% if g.tech('urban_building_slots') %}. Urban provinces gain more with {{ g.sources('urban_building_slots') }}{% endif %}. If a province is full, you may replace an existing building with a new one.

A **Fortress** has its own slot, separate from the others.

### Building List

{{ g.building_table() }}

A second copy of a building in the same province adds nothing{% if g.guns and g.built('guns_per_turn') %}, except for gun production{% endif %}. A province can hold only one building that decides which levies it raises. A Fortress also costs {{ economy.fortress_points_per_level }} Fortress Points (see Section 8).

### Building Discounts

{% if g.tech('building_discount') or g.built('building_discount') or g.season_with('building_discount') or g.officers('building_discount') %}
These add up:

{% if g.tech('building_discount') %}
- Tech, for every building your clan constructs: {{ g.sources('building_discount', -1) }}
{% endif %}
{% if g.built('building_discount') %}
- Buildings, for other buildings in the same province: {{ g.buildings('building_discount', -1) }}
{% endif %}
{% if g.officers('building_discount') %}
- Titles, for buildings the holder constructs: {{ g.officers('building_discount', -1) }}
{% endif %}
{% if g.season_with('building_discount') %}
- Season: {{ g.season_bonus('building_discount', -1) }}
{% endif %}
{% else %}
Nothing in this game lowers building costs.
{% endif %}

---

## Section 7: Knowledge and Technology

### How Knowledge Works

Your clan's Knowledge goes into a shared pool. Each time its total reaches the next threshold, you earn one **advance**, which raises one tech tree by one level. Knowledge is never spent: the pool keeps growing.

### Knowledge Breakpoints

{{ g.breakpoints_table() }}

You can spread your advances over several trees. Within a tree, levels are taken in order.

### Choosing Which Tree to Advance

When your clan earns an advance, the bot posts a prompt in your clan's channel after the resolution, with a button for each tree. Your **Daimyo**{% if g.officer_names('choose_tech') %} or **{{ g.officer_names('choose_tech') }}**{% endif %} picks the tree. If you have several advances, a new prompt follows each choice.

If a prompt is missed (for example, because the bot restarted), an admin can run `/tech-check` to post it again.

### Tech Tree

{{ g.tech_table() }}

---

## Section 8: Military

### Unit Types

{{ g.unit_table() }}

{% if g.siege_weapons %}
Siege weapons are not lost in battle.
{% endif %}

### Armies

Units are grouped into named **armies**. Each army has a location and may have a leader (a character from your clan). When units are recruited, a new army is created in that province unless the order names an existing army to join. New armies are led by the recruiting character.

Multiple armies from the same clan can exist simultaneously in different provinces.

### Army Movement

The Lead Army mission moves an army **up to {{ count(combat.move_range, 'province') }}** through any territory. The leading character moves with it. You may also target the army's **current province** to hold position: the army stays{% if not g.pack.require_presence %}, and your character moves to it{% endif %}.

Armies may always enter any province. Moving into territory controlled by your own clan or a mutual ally is always permitted, even when pinned. The **consequences** of where an army ends up are determined at resolution time based on the relationship between the moving clan and the province controller (see Movement Consequence Matrix below).

{% if g.tech('friendly_move_range') %}
**Longer moves:** armies can go further with {{ g.sources('friendly_move_range') }}, but every province past the usual range, including those passed through, must be controlled by your clan, a mutual ally or a defensive-pact partner.
{% endif %}

**Hostile armies block passage:** An army may move **into** a province containing a non-allied army, but may not pass **through** one. At resolution, if any legal route to the destination avoids every province holding a non-allied army, the move completes. If every route passes through such a province, the army is **halted** in the first hostile-occupied province along the way (where battle follows normally) and your orders channel is notified. Armies are checked at their positions at the start of resolution, and armies belonging to mutual allies never block.

**Armies move simultaneously:** All Lead Army orders resolve at the same time, one province per step, so non-allied armies cannot pass through each other while marching. If two non-allied armies would be in the same province on the same step, both halt there and battle follows. If they would cross the same border in opposite directions on the same step (e.g. A→B while B→A), the larger army (by total unit count) wins and enters the other's province; the smaller army is stopped short, and both fight there. If the head-on crossing happens on the first step, the smaller army is **blocked** and stays at its origin. On a tie, {% if g.tie_breakers() %}the army with more {{ g.tie_breakers() }} wins, then {% endif %}a coin flip{% if not g.tie_breakers() %} decides{% endif %}. Each army is assumed to take the shortest route that avoids hostile-occupied provinces (alphabetical tiebreak). Allied armies never conflict.

**Siege-lock:** An army currently besieging a fortress may only move to provinces controlled by your clan or by a **mutual ally**. Defensive-pact partners' territory does **not** count for siege withdrawal.

**Pinning:** An army may not move to a province **not** controlled by your clan if either of the following applies to its current province:
- A hostile (non-allied) army is present in the same province
- The province is not controlled by your clan **and** has a fortress of any level

Moving to your own controlled territory is always permitted regardless of hostile presence.

#### Movement Consequence Matrix

When an army occupies a province at resolution, the following rules apply based on the relationship between the army's clan and the province controller:

| Relationship | Battle | Pillage | Province Capture |{% if g.has('reputation') %} Reputation |{% endif %}
|---|---|---|---|{% if g.has('reputation') %}---|{% endif %}
| **Allied** | No | No | No |{% if g.has('reputation') %} None |{% endif %}
| **Not allied, uncontested** (no opposing army present) | No | Yes | Yes |{% if g.has('reputation') %} {{ g.rep('pillage_per_money') }} per Mon seized to the clan whose province was pillaged; {{ g.rep('undeclared_capture') }} to captor if province captured without war |{% endif %}
| **Not allied, contested** (opposing army present) | Yes | Yes | Yes |{% if g.has('reputation') %} {{ g.rep('undeclared_battle') }} to attacker per battle if no war declared; {{ g.rep('undeclared_capture') }} to captor if province captured without war (the two stack); {{ g.rep('pillage_per_money') }} per Mon seized to the clan whose province was pillaged |{% endif %}

**Allied** means both clans have a mutual alliance or defensive pact (both sides declared). A one-sided declaration has no effect.

### Post-Resolution: Battle Resolution

After all orders resolve, battles are processed **automatically**. Any province containing armies from two or more non-cooperating clans triggers combat. Allied clans fight on the same side; all others form opposing sides. A clan that is allied or pacted with every other clan present stands aside as an observer and does not fight.

**Sides are never chained:** every clan on a side must be allied (or pacted) with **every** other clan on that side. A clan allied to two clans that are hostile to each other cannot merge them into one side — the battle still happens, and that clan joins one of them. When a clan could join more than one side, it sides with its **oldest** alliance or pact among the clans present (clan name breaks any remaining tie).

#### Combat Strength (CS)

Each army's Combat Strength is calculated at battle time:

- **Units:** the CS of each unit is in the [Unit Types](#unit-types) table.
- **Leader:** {{ signed(combat.leader_strength) }} CS. Only a side's best leader counts.{% if g.tech('leader_strength') %} Tech adds more: {{ g.sources('leader_strength') }}.{% endif %}{% if g.officers('leader_strength') %} So do titles: {{ g.officers('leader_strength') }}.{% endif %}

- **Samurai support**{% if g.has('reputation') %} and **Reputation**{% endif %}, below.

**Samurai support:** Samurai fight better with basic units around them. Every {{ combat.levies_per_support }} basic units (anything except Samurai and siege weapons) give {{ signed(combat.elite_support_rate) }} CS, up to {{ signed(combat.elite_support_cap) }} CS per Samurai unit in the army.{% if g.tech('elite_support_rate') %} Tech raises the bonus: {{ g.sources('elite_support_rate') }}.{% endif %}{% if g.tech('elite_support_cap') %} Tech raises the limit: {{ g.sources('elite_support_cap') }}.{% endif %}

{% if g.has('reputation') %}
**Reputation:**

{{ g.tier_strength_table() }}

{% endif %}
#### Damage Formula

Each side rolls a **d{{ combat.die }}**. Attacker and defender are determined as follows:

1. **One side moved in, the other was already present** — the side that moved in is the attacker; the stationary side is the defender.
2. **Both sides moved, or neither side moved** — if one side controls the province, that side is the defender (regardless of CS); otherwise the higher-CS side is the attacker.
3. **CS tie (case 2, no controller)** — a coin flip decides which side is the attacker.

In battles with more than two sides, each side-vs-side pairing applies the rules above independently, judged on alliance status alone.

```
Damage = ROUND((terrain modifier + roll) / 100 × CS)
```

**Terrain modifiers:**

{{ g.terrain_table() }}

{% if g.built('defense') %}
Buildings add to the modifier of the clan that controls the province when it defends there: {{ g.buildings('defense') }}. They don't count in an assault on a Fortress.

{% endif %}
Assaults on a Fortress use its own modifiers instead (see [Fortress Garrison and Siege](#fortress-garrison-and-siege)).

**River and ocean crossings:**

If the attacking side moved into the province across a river or an ocean crossing, its modifier changes:

| Crossing | Attacker modifier |
|---|---|
| River | {{ signed(combat.river_penalty) }} |
| Ocean | {{ signed(combat.crossing_penalty) }} |

For multi-province moves, only the **final hop** into the battle province is checked: crossing a river earlier along the route carries no penalty, but crossing one on the last step does. If more than one shortest route could have been taken, the route most favourable to the attacker is assumed.

The penalty only applies if more than half of the side's troops crossed. It applies only on the first battle in that province after crossing. If the attacking army remains without leaving, subsequent battles do not incur the crossing penalty. Defenders never suffer a crossing penalty.

#### Damage Application

Calculated damage is distributed in two stages.

**Stage 1 — Cross-army distribution:** Total damage dealt to a side is split proportionally across all armies on that side, weighted by each army's share of the side's total unit count. The floor of each army's allotment is applied first; any unallocated remainder is distributed one unit at a time to armies that still have capacity, in army order.

**Stage 2 — Within-army distribution:** Each army's damage is spread across its unit types, in proportion to their share of the army. What is left after rounding down is taken in this order: {{ g.casualty_order() }}.

Because damage is proportional first, every unit type in an army takes a share of the casualties. Samurai are not fully shielded by cheaper units.

#### Retreat and Destruction

Retreat is determined at the **side (coalition) level**, not per army. The side that dealt the most damage as a fraction of the opposing units (on a tie, the side that did not move in) is the battle winner and never retreats. For every other side, if the combined casualties across all armies on one side reach **{{ percent(combat.rout_share) }} or more** of that side's total unit count, the entire side is forced to retreat. If the side-wide threshold is not met, no armies on that side retreat — even individual armies that suffered heavy losses.

When a side is forced to retreat, each army on that side retreats individually:

- If it moved into the province this turn, it retreats to its origin, provided the origin is still controlled by its clan or an ally and holds no hostile army. If the origin is not available, the army will try to find another valid province.
- Otherwise, it retreats to the nearest province controlled by its clan or an ally (or defensive-pact partner) that it can reach safely. The path may pass through neutral provinces but never through a province holding a hostile army. If its own and allied provinces are equally close, it prefers its own.
- If no valid retreat exists, the army is **destroyed**.{% if g.season_with('winter') %} Retreat is impossible in Winter, so routed armies are destroyed.{% endif %} Neutral armies are always destroyed when routed.

An army that was forced to retreat and is attacked again the following turn without having moved or recovered is **disbanded**.

{% set need = (combat.retreat_recovery * 100) | round | int %}
A retreating army can recover before the next battle resolves if it receives reinforcements equal to **at least {{ need }}% of its size before reinforcement**. It then fights normally and is not disbanded.

Reinforcements are a **shared pool, and each unit counts only once**:

1. **Direct reinforcements first.** Units hired or rallied into a retreating army this turn count toward that army's own {{ need }}% first.
2. **Surplus goes to the pool.** Any beyond that can cover other retreating armies of your clan, a mutual ally, or a defensive-pact partner in the **same province**.
3. **Armies that did not retreat** — your own, a mutual ally's, or a defensive-pact partner's, in the same province — also add their full unit count to the pool.
4. **Retreated armies don't support each other.** A retreating army's existing units never count toward another retreating army's recovery.

When the pool is shared, the smallest shortfalls are filled first, drawing on your own clan's armies before allies'. An army only takes from the pool if the pool covers its full shortfall.

A retreating army **cannot be split** until it recovers.

#### Battle Authority Awards

When a battle has a clear winner (one side holds the field), the winning side receives Authority bonuses:

- The **battle leader** (the leader with the highest Authority on the winning side{% if g.officers('leader_strength') %}, with any {{ g.officer_names('leader_strength') }} first in line{% endif %}) gains **{{ signed(authority.battle_leader) }} Authority**.
- Each winning faction's **Daimyo** gains **{{ signed(authority.battle_faction_leader) }} Authority**.

Characters who were killed{% if g.has('captivity') %} or captured{% endif %} during the same battle are excluded from these awards.

#### Province Capture and Pillage

When all opposing sides are forced to retreat or destroyed **and no garrison holds the fortress**, the victorious side captures the province:

- The **Controlled by** field changes to the winning clan.
- The province's **Tax Stockpile** is immediately pillaged and added to the winner's treasury.{% if g.rep_or_not('pillage_per_money') %} The clan that lost control gets {{ g.rep('pillage_per_money') }} Reputation for each Mon seized (see [Reputation Deltas](#reputation-deltas)).{% endif %}
{% if g.has('reputation') %}
- If the winner has no `at_war` relation with the previous controller, the winner also gets **{{ g.rep('undeclared_capture') }} Reputation** for capturing without war — on top of {{ g.rep('undeclared_battle') }} for the undeclared battle itself.
{% endif %}

**Garrison exception:** If the defending side retreated into a Fortress and a siege has started, control does **not** transfer. It transfers only when the siege ends: the garrison surrenders, is destroyed in an assault, or loses its Fortress.

{% if g.bonuses('no_pillage') %}
**Pillage protection:** If {% if g.tech('no_pillage') %}the losing clan has {{ g.req('no_pillage') }}{% if g.built('no_pillage') %} or {% endif %}{% endif %}{% if g.built('no_pillage') %}the province has {{ g.building_names('no_pillage') }}{% endif %}, control still transfers but the Tax Stockpile is not looted.

{% endif %}
*Capture changes who controls the province, not who owns it.{% if g.season_with('consolidate') %} Ownership follows at the end of {{ g.season_with('consolidate') }}.{% endif %}*

{% if g.siege_weapons %}
**Captured siege weapons:** Siege weapons belonging to a routed army pass to a surviving enemy army. Siege weapons left in a province with an enemy army and no fighting units to guard them are captured too.

{% endif %}
{% if g.guns %}
**Recovering guns:** Guns carried by Firearm Levies lost in a battle become spoils. The winner recovers a share of them for its stockpile; the exact share varies.{% if g.tech('gun_recovery') %} Tech raises the average: {{ g.sources('gun_recovery', percent=True) }}.{% else %} No tech raises it, so expect few.{% endif %} No levies are restored.
{% endif %}

#### Leader Death{% if g.has('captivity') %} and Capture{% endif %}


If a leader's army suffers **{{ percent(combat.leader_risk_from) }} or more** casualties, that leader is in danger. The chance of death `p` rises along a curve: **{{ percent(combat.leader_death_min) }} at {{ percent(combat.leader_risk_from) }} casualties**, up to **{{ percent(combat.leader_death_max) }} at 100% casualties**. Below {{ percent(combat.leader_risk_from) }} casualties, there is no risk.

{% if g.has('captivity') %}
A roll `r` between 0 and 1 decides, with a capture band of {{ percent(combat.leader_capture_band) }} on each side of `p`:

| Roll range | Outcome |
|---|---|
| `r < p − {{ combat.leader_capture_band }}` | Dies (normal) |
| `p − {{ combat.leader_capture_band }} ≤ r < p + {{ combat.leader_capture_band }}` | **Captured** |
| `r ≥ p + {{ combat.leader_capture_band }}` | Survives |

{% else %}
A leader who comes within {{ percent(combat.leader_capture_band) }} of death gets away.

{% endif %}
**On death:** The leader is marked dead, stripped of their title, clan and Discord roles, and announced in the graveyard channel.

{% if g.has('captivity') %}
**On capture:** Only leaders of armies that retreated or were destroyed can be captured; a victorious leader passes the roll. The leader's status is set to `"captured"` and they are held in the captor's capital with a jail thread. Title and Faction are unchanged. No Discord role changes. An announcement is posted to `#world-declarations`.

{% endif %}
### Fortress Garrison and Siege

A province with a **Fortress** has a garrison that shelters defending units. In an assault, the Fortress's modifiers replace the terrain's:

{{ g.fortress_table() }}

{% if g.tech('unlimited_garrison') %}
With {{ g.req('unlimited_garrison') }} there is **no garrison limit**.

{% endif %}
A besieged Fortress holds out for **{{ count(combat.siege_turns, 'turn') }}**{% if g.bonuses('siege_turns') %}, plus {{ g.bonuses('siege_turns') }}{% endif %}.

#### Building and Upgrading a Fortress

- **Constructing** a Fortress costs {{ g.fortress_cost }} Mon and {{ economy.fortress_points_per_level }} Fortress Points.
- **Upgrading** costs **{{ economy.fortress_points_per_level }} Fortress Points** per level and no Mon.
- The highest level is **{{ g.pack.fortress_levels | max }}**.
{% if g.bonuses('fortress_points') %}
- You gain Fortress Points each turn from {{ g.bonuses('fortress_points') }}.
{% endif %}

#### Fortress Garrison During Battle

Battle damage and the winner are worked out first (see Retreat). Then, for every side that did **not** win and whose clan controls the province, the defending units fall back into the Fortress. This needs a Fortress that is not already besieged and was not captured earlier in the same resolution{% if g.season_with('winter') %}, and it cannot happen in Winter{% endif %}. Units enter in this order, up to capacity: {{ g.garrison_order() }}. The battle is then recalculated without them. If every defending unit fits inside, no field battle is fought and a **siege** begins at once. Control does **not** transfer.

> **No-retreat provinces:** An umpire may mark a province so that defenders cannot fall back into the Fortress. Battles there are fought in the field regardless.

#### Post-Battle Fortress Retreat

When the defending side loses a field battle in a province with a Fortress:

1. As many defeated units as possible move into the garrison first, in the same order. They are left out of the battle's damage calculation.
2. Units that don't fit retreat as normal.
3. If **all** defeated units fit, a **siege begins immediately**. Control does **not** transfer while the garrison holds.

**No retreat into a freshly captured fortress:** Assaults and field battles in the same province resolve in the same pass. If a side captures a fortress by assault and then loses the field battle that same turn, it **cannot** fall back into that fortress — it retreats normally (or is destroyed), and the field battle is reported as usual.

#### Garrison Release

After battles each turn, any unbesieged fortress garrison with no hostile army in the province is released as a new leaderless field army.

#### Empty Garrison

If an army moves into a province with a Fortress but **no defending units are present**, no siege is initiated — the province is captured instantly and control transfers to the attacker.

#### Siege Mechanics

Each turn of a siege, its timer drops by one.{% if g.siege_weapons %} Each **Siege Weapons** unit ordered to fire is used up and lowers the Fortress by {% if g.siege_power %}the number of levels in the [Unit Types](#unit-types) table{% else %}one level{% endif %} (up to 4 units per turn{% if g.pack.siege_units | length > 1 %}, strongest first{% endif %}). The garrison is then cut to the new level's capacity and the excess units are lost{% if g.tech('unlimited_garrison') %}, unless the clan has {{ g.req('unlimited_garrison') }}{% endif %}. At level 0 the Fortress is **destroyed**: the siege ends and the exposed garrison fights the besiegers in the open, on the province's normal terrain.{% endif %}

When the timer reaches 0, the garrison **surrenders**: units are disbanded and control of the province transfers to the besieger.

**Assault:** The besieger may storm the Fortress instead of waiting, with `/army assault-management` and `assault: True`. Only the clans that ordered an assault, and their mutual allies, take part. If neither side is routed, the timer drops by 1 (0 means surrender). If the attackers take {{ percent(combat.rout_share) }} or more casualties and the garrison survives, they are repelled: they retreat{% if g.season_with('winter') %} (or are destroyed in Winter){% endif %}, the timer does not drop, and the siege lifts if no besiegers remain. If the garrison is destroyed, the siege ends and the province is captured. Leaders of assaulting armies face the usual check (see Leader Death). **A garrison that takes {{ percent(combat.rout_share) }} or more casualties does not retreat**; it stays in the Fortress at its reduced strength.

**Auto-lift:** If all besieging field armies are absent from the province at resolution time — whether because they routed, were destroyed, or moved away — the siege is automatically lifted. The garrison and fortress remain intact; the controlling clan is notified.

**Sally Out:** The controlling clan may order the garrison to abandon the fortress via the Sally Out mission. All garrison units are transferred into a new field army at the same location; the garrison is emptied and the siege status is cleared. The new field army is created **before** any other missions or battles resolve that turn. The province gains a **no-retreat flag** — armies in that province cannot fall back into the fortress and will fight any open-field battle without the option to retreat to the walls. The flag persists as long as any hostile (non-allied) army remains in the province; once the province is clear of enemies, the flag is removed and normal retreat rules apply. An army that sallies out is still eligble to retreat to another province using the normal rules.

**Allied exclusion:** Armies that are mutual allies of the controlling clan are not counted as besiegers and do not trigger or participate in siege resolution.

{% if g.siege_weapons %}
**Siege weapon fire** is also ordered with `/army assault-management`: `siege_weapons` (0–4) is how many to fire that turn. If you assault in the same turn, they fire first. If they destroy the Fortress, the garrison fights in the open and there is no assault.
{% endif %}

**Second battle:** If hostile field armies are also in the province, a field battle follows the assault or the siege tick, on the province's own terrain. Garrison units take no part in it.

**Timer on first engagement:** If an attacker wins a field battle in a province where the garrison was already full, the siege starts with its timer one lower than normal. This stops defenders from stalling by feeding in single units each turn.

{% if g.season_with('winter') %}
### Winter

These effects apply on every Winter turn, whatever your orders:

**Army attrition:** Levies drift home. Each army and each garrison loses **{{ g.winter_loss() }}** of its levies, rounded up, taken in this order: {{ g.winter_order() }}.{% if g.winter_proof() %} These are never lost to attrition: {{ g.winter_proof() }}.{% endif %}{% if g.tech('winter_loss_reduction') %} Tech lowers the rate by percentage points: {{ g.sources('winter_loss_reduction', -1, percent=True) }}.{% endif %}{% if g.built('winter_loss_reduction') %} So do buildings, for armies and garrisons in a province their clan controls: {{ g.buildings('winter_loss_reduction', -1, percent=True) }}.{% endif %}{% if g.siege_weapons %} Siege weapons are never lost to attrition.{% endif %}{% if g.guns %} Guns carried by Firearm Levies lost from an army return to the clan stockpile.{% endif %}


{% if economy.elite_upkeep %}
**Samurai upkeep:** Samurai do not go home, but they must be paid. Each Winter turn your clan pays **{{ economy.elite_upkeep }} Mon per Samurai unit**, counted across all its armies and garrisons. If the treasury runs out, every unpaid Samurai unit is lost. Tech does not reduce this. Upkeep is paid after battles and before attrition.

{% endif %}
**No movement:** Lead Army orders are cancelled. {% if g.pack.require_presence %}The army and the character leading it both stay where they are.{% else %}The character still travels to the ordered destination, but the army stays.{% endif %}

**No recruiting, no retreat:** No levies can be raised, from any source. Armies cannot retreat, so a routed army is destroyed, and defenders cannot fall back into a Fortress.

{% endif %}
---

## Section 9: Authority and Titles

### Titles

Each character may hold one **Title**.

{{ g.title_table() }}

Only one character per clan may hold a given title. The Daimyo grants and revokes the others.

### Authority Score

Authority measures a character's standing and influence. It is used in {% if g.allows('claim_daimyo') %}Daimyo succession contests, {% endif %}{% if g.has('supreme') %}Shogunate claims, {% endif %}spying{% if g.has('captivity') %}, captures{% endif %} and executions. A character's Authority is **secret** from other players.

Authority changes with every mission:

| Mission | Actor's Authority Change | Notes |
|---|---|---|
| Tax Province | {{ g.change('tax_province', 'authority') }} | |
| Recruit Levies | {{ g.change('recruit_levies', 'authority') }} | |
| Lead Army | {{ g.change('lead_army', 'authority') }} | On successful move or hold; armies blocked by crossing-path conflict gain nothing |
| Oversee Construction | {{ g.change('oversee_construction', 'authority') }} | |
{% if g.tech('administrate_province') %}
| Administrate Province | {{ g.change('administrate_province', 'authority') }} | |
{% endif %}
| Establish Relations | {{ g.change('establish_relations', 'authority') }} | |
| Infiltrate Province | {{ g.change('infiltrate_province', 'authority') }} | Whatever the outcome |
| Assault Management | {{ g.change('assault_management', 'authority') }} | |
| Facilitate Foreign Trade | {{ g.change('facilitate_foreign_trade', 'authority') }} | |
| Remove Building | {{ g.change('remove_building', 'authority') }} | |
| Sally Out | {{ g.change('sally_out', 'authority') }} | |
| Claim Daimyo | {{ g.change('claim_daimyo', 'authority') }} | Only for a challenger who wins |
{% if authority.decay %}
| End of every turn | −{{ authority.decay }} | Every character (minimum 0) |
{% endif %}
| Counterspy | {{ g.change('counterspy', 'authority') }} | |
| Claim Shogunate | {{ g.change('claim_shogunate', 'authority') }} | Only for the winner |
| Research | {{ g.change('research', 'authority') }} | |
{% if g.siege_weapons %}
| Produce Siege Weapons | {{ g.change('produce_siege_weapons', 'authority') }} | |
{% endif %}
{% if g.guns %}
| Firearm Drill | {{ g.change('firearm_drill', 'authority') }} | |
{% endif %}
{% if g.tech('recruit_character') %}
| Recruit Character | {{ g.change('recruit_character', 'authority') }} | |
{% endif %}
{% if g.built('laboratory') %}
| Conduct Experiments | {{ g.change('conduct_experiments', 'authority') }} | |
{% endif %}
| Transfer | {{ g.change('transfer', 'authority') }} | |
| Rally Samurai | {{ g.change('rally_samurai', 'authority') }} | |
| Promote Self | {{ g.change('promote_self', 'authority') }} | Announced in #world-declarations |
| **Win a battle (battle leader)** | **{{ signed(authority.battle_leader) }}** | See Section 8 |
| **Win a battle (Daimyo of a winning clan)** | **{{ signed(authority.battle_faction_leader) }}** | See Section 8 |
| Lead Trade Mission | {{ g.change('lead_trade_mission', 'authority') }} | |
| Hire Samurai | {{ g.change('hire_samurai', 'authority') }} | Only on successful hire |
{% if g.tech('bribe_army') %}
| Bribe Hostile Army | {{ g.change('bribe_hostile_army', 'authority') }} | Regardless of success or failure |
{% endif %}
| Travel | {{ g.change('travel', 'authority') }} |{% if g.pack.order('travel', 'knowledge') %} Clan: {{ g.change('travel', 'knowledge') }} Knowledge{% endif %} |
| Slander Opponent | {{ g.change('slander_opponent', 'authority') }} | Target: {{ g.change('slander_opponent', 'target_authority') }} Authority; outcome announced in #world-declarations (attacker's name not revealed) |
| Bestow Praises | {{ g.change('bestow_praises', 'authority') }} | Target: {{ g.change('bestow_praises', 'target_authority') }} Authority; outcome announced in #world-declarations |
| Promote Clan | {{ g.change('promote_clan', 'authority') }} | Clan: {{ g.change('promote_clan', 'reputation') }} Reputation; announced in #world-declarations |
| Infamize Clan | {{ g.change('infamize_clan', 'authority') }} | Clan: {{ g.change('infamize_clan', 'reputation') }} Reputation; announced in #world-declarations |
| Track Down | {{ g.change('track_down', 'authority') }} | Intel delivered to orders channel |
| Rally Peasants | {{ g.change('rally_peasants', 'authority') }} | Founds a new clan on success |

{% if g.allows('claim_daimyo') %}
### Claim Daimyo (Power Struggle)

When a character submits `/social claim-daimyo`, they challenge the current Daimyo at turn resolution.

**If the clan has no living Daimyo**, the claimant takes the vacant title unopposed, with no roll. If several claim it, the one with the highest Authority gets it. NPCs cannot take a vacant title.

**If multiple clan members attempt a coup in the same turn**, only the one with the highest Authority gets to challenge. The rest have their orders cancelled.

**Resolution:**
1. The higher-Authority challenger wins. On a tie, a coin flip decides.
2. The **winner** becomes Daimyo.
3. The **loser** takes a check (d20) that decides their fate:

**Flee threshold** `T` = {{ contest.base_threshold }} − {% if contest.per_authority != 1 %}{{ contest.per_authority }} × {% endif %}(winner's Authority − loser's Authority) + modifiers

A dominant winner lowers `T`, making the loser more likely to die. A loser who outclassed the winner raises `T`, making them more likely to flee.

| Modifier | Effect |
|---|---|
| Loser has a Fortress in their province | +{{ contest.fortress_bonus }} |
| Loser is currently leading an army | +{{ contest.army_bonus }} |

Minimum threshold: {{ contest.threshold_min }}. Maximum: {{ contest.threshold_max }}.

**Example T values (no fortress, no army):**

{{ g.contest_table() }}

**Fortress and army modifiers (equal Authority):**

{{ g.contest_modifiers() }}

| Roll | Outcome |
|---|---|
| {% if g.has('captivity') %}≤ T − {{ contest.flee_margin }}{% else %}≤ T + {{ contest.capture_margin }}{% endif %} | **Flees.** Faction becomes **Rebel [Clan]** and title is stripped. If the loser is already leading an army, that army also becomes **Rebel [Clan]** and stays under their command. Otherwise, assigned as leader of a leaderless clan army outside the capital (also turned Rebel), or exiled to a random province up to {{ count(contest.exile_range, 'province') }} from the capital if no such army exists. |
{% if g.has('captivity') %}
| Up to T + {{ contest.capture_margin }} | **Captured.** Status set to `"captured"`, held in the clan's capital jail (Authority kept). Faction is retained but the loser's Title is cleared (the Daimyo title passes to the winner). Only the Daimyo Discord role is removed if the loser held it. Announced in `#world-declarations`. |
{% endif %}
| Above that | **Dies.** Title, clan, and Discord roles removed; announced in the graveyard. |

When the usurper wins, the change is announced publicly. When the Daimyo successfully defends, no announcement is made.

> **Note on Rebel armies:** A Rebel [Clan] army has no entry in the diplo grid and is therefore hostile to all other clans, including its former clan. It will trigger battles and pillage resolution the same turn the rebellion occurs.

{% endif %}
{% if g.has('supreme') %}
### Claim Shogunate

The Shogunate is the supreme political position in the game. Only a Daimyo can claim it.

**If a Shogun already exists**, the claimant must satisfy all three of the following:

- Their clan owns **{{ g.order('claim_shogunate', 'lead_percent') }}% or more provinces** than the current Shogun's clan
- Their clan has **{{ g.order('claim_shogunate', 'lead_percent') }}% or more deployed units** (total across all armies) than the Shogun's clan
- The claimant's **Authority** exceeds the current Shogun's

The Shogunate belongs to the clan. If the Shogun's clan currently has no living Daimyo, the province and unit requirements still apply and the Authority requirement is dropped.

If no clan holds the Shogunate (e.g., at game start, or if the Shogun's clan has been eliminated), these requirements are waived.

**If multiple clans qualify simultaneously**, the one with the highest province count wins (tiebreak: Authority).

**Benefits of holding the Shogunate:**
- The clan's character limit is {{ characters.slots_supreme }} instead of {{ characters.slots }}, before other bonuses
{% if g.allows('rally_samurai') %}
- Rally Samurai recruits up to {{ g.order('rally_samurai', 'max_units') }} Samurai at **{{ g.cost(g.pack.elites, supreme=True) }} Mon** each (Hire Samurai: up to {{ g.order('hire_samurai', 'max_units') }} at {{ g.cost(g.pack.elites) }} Mon)
{% endif %}
- A tribute worth {{ g.order('lead_trade_mission', 'tribute_percent') }}% of other clans' trade income (see Section 3)
{% if g.rep_or_not('supreme') %}
- {{ g.rep('supreme') }} Reputation per turn
{% endif %}

**The Shogunate has no special protection from war.** Armies may move into Shogunate-controlled territory the same as any other clan's territory, and war may be declared on the Shogunate the same as on any other clan — there is no Authority requirement or immunity to bypass.

{% endif %}
---

## Section 10: Diplomacy

Diplomacy actions are submitted by the Daimyo via `/diplo` commands. All actions are **queued** and take effect at turn resolution.

### Alliance

Alliances are formed via `/diplo propose-alliance`. **Both clans must submit the command targeting each other in the same turn** for an alliance to form. A one-sided proposal has no effect.

**Mutual alliance** has gameplay effects:
- Mutually allied armies do not trigger a battle when they share a province
- Crossing-path conflicts do not occur between mutually allied armies
- Both clans fight on the same side in battles

An alliance can be broken by submitting `/diplo break-alliance` targeting the partner. This is unilateral: only one clan needs to submit.{% if g.has('reputation') %} Breaking an alliance that has stood for a full year ({{ year }} turns) means **{{ g.rep('break_alliance') }} Reputation** for the breaking clan (nothing if both clans submit a break).{% endif %} Use `downgrade: True` to turn the alliance into a defensive pact instead{% if g.has('reputation') %}, at {{ g.rep('downgrade_alliance') }} Reputation for an alliance that old{% endif %}.

### War Declarations

Use `/diplo declare-war [target_clan]` to declare war. Takes effect at turn resolution.

**Effects of a war declaration:**
- The clans enter the `at_war` state in the diplomacy grid
{% if g.has('reputation') %}
- **Reputation penalty for the fighting, on the declaration turn only.** The target's tier when you declare sets a rate for each battle or capture between the two of you **on the turn the war is declared**: **{{ g.rep('war_on_honorable') }}** if it is Honorable, **{{ g.rep('war_on_respected') }}** if Respected, nothing otherwise. Declaring war and not fighting that turn costs nothing. Fighting an Honorable target three times that turn makes {{ g.rep('war_on_honorable', 3) }}. Combat against a third clan does not count. The tally is applied once, after battles, and does **not** carry over to later turns.
- **Surprise-attack penalty (on top, also declaration turn only):** If you attack the target in a battle **on the same turn** you declare war on it, you also get a flat, one-time change: **{{ g.rep('surprise_honorable') }}** if the target is Honorable, **{{ g.rep('surprise_respected') }}** if Respected, **{{ g.rep('surprise_other') }}** otherwise (nothing if it is Pariah). It applies once per attacker and defender, however many battles they fight that turn.
- **Undeclared-war combat (a different mechanic):** Attacking a clan you have **not** declared war on costs a flat **{{ g.rep('undeclared_battle') }} Reputation per battle** (each province where you fight them counts separately), every turn it happens, for as long as no `at_war` relation exists between the two clans (see [Reputation Deltas](#reputation-deltas)). Once you formally declare war, the penalties above take over for that turn only.
{% endif %}
- **War opportunities (opt-in cascade):** Third parties are never forced into the war. Instead:
  - Any clan **directly (1st-order) allied** with the aggressor, any clan **directly allied** with the defender, and any clan holding a **defensive pact** with the defender (pact partners of the aggressor are excluded — pacts are defender-only) each receive a **war opportunity**: the right to declare war on the opposing principal {{ g.opportunity() }}, {% if g.has('reputation') %}at **no reputation cost** (the tiered penalty and the surprise-attack penalty are both waived) and {% endif %}with immediate freedom to move against them that same turn. The eligible clan's orders channel is notified when the opportunity is created.
  - The opportunity **expires** if it isn't used {{ g.opportunity() }}. On expiry, the clan's alliance or pact with the bonded ally is **automatically broken**{% if g.has('reputation') %} (**{{ g.rep('ignore_bond') }} Reputation** if the bond is {{ year }}+ turns old, 0 otherwise){% endif %}. This is announced publicly in #world-declarations.
  - Opportunities are 1st-order only — they do not chain to allies-of-allies, and exercising one does not itself create new opportunities.
  - A clan allied to **both** principals gets two independent opportunities. Exercising either one automatically discards the other with no extra penalty — declaring war on one principal already breaks the alliance with them through the normal "broke an alliance to declare war" path, so nothing is left for the other opportunity to protect.

Once at war, armies from both clans may freely enter each other's provinces (hostile entry is always permitted).

{% if g.has('supreme') %}
**Shogun aggression:** If the Shogun moves an army into, or fights in, territory held by a clan not cooperating with them, that clan receives a war opportunity against the Shogunate{% if g.has('reputation') %} at no reputation cost{% endif %}. Declaring war on the Shogunate has no other special gate.

{% endif %}

{% if g.allows('establish_relations') %}
### Establish Relations

The `/social establish-relations` order creates a private Discord text channel between your clan and the target clan.

**Resolution:**
- A new text channel is created under the diplomacy category, named **"Your Clan - Target Clan"**
- The channel is private: @everyone is denied access; both clan roles are granted view, send, and read access
- The channel has a **2-hour slowmode**
- Both clan roles are mentioned in the channel on creation
- Both clans' orders channels receive a notification that relations have been established

**If a channel for this pair already exists** (in either name order), no new channel is created. The mission still completes, with the same gains and costs.



{% endif %}
### Breaking an Alliance

Use `/diplo break-alliance [target_clan]`. This is unilateral — only one clan needs to submit, and it takes effect when the queue is processed at the start of the next resolution.

**Effects:**
- The alliance is dissolved. Both clans' armies may still share provinces until the next turn resolves.
{% if g.has('reputation') %}
- If the alliance had been in place for a full year (**{{ year }} or more turns**), the breaking clan gets **{{ g.rep('break_alliance') }} Reputation**.
{% endif %}

### Declare Peace

Use `/diplo declare-peace [target_clan]`. **Both clans must submit the command targeting each other in the same turn** for peace to be declared. One-sided proposals have no effect.

**Effects:**
- The `at_war` state is removed.
{% if g.has('reputation') %}
- Each clan gets **{{ g.rep('peace_of_honour') }} Reputation (Peace of Honour)** — but only if the war lasted **at least {{ count(diplomacy.peace_min_turns, 'turn') }}** and saw **at least {{ count(diplomacy.peace_min_battles, 'battle') }}** between the two clans. Wars that fall short of either grant no Reputation bonus.
- **Defender's Honour:** The clan that did **not** start the war gets an extra **{{ g.rep('defenders_honour') }} Reputation**, under the same conditions.
{% endif %}

### Defensive Pact

Use `/diplo propose-defensive-pact [target_clan]`. **Both clans must submit the command targeting each other in the same turn** for the pact to form.

A defensive pact works like an alliance for movement and battles (pact partners share provinces and fight on the same side), but it is defensive: when a clan is declared war upon, its pact partner receives a **war opportunity** (see above) rather than being drawn in automatically. If the opportunity lapses the pact is broken.

### Province Transfer

Use `/diplo transfer-province [province] [target_clan]`. Transfers control of a province that one clan currently **controls but does not own** to the other clan. **Both clans must submit the command targeting each other with the same province in the same turn** for the transfer to resolve. A one-sided submission has no effect.

The province must be an occupied/captured territory — provinces owned outright by the controlling clan cannot be transferred. The transfer resolves at end-of-turn: the controlling clan's control is removed and the receiving clan gains control.

### Cancel a Diplo Action

Use `/diplo cancel [action_type] [target_clan]` to cancel a diplomacy action you submitted this turn before it resolves.

---

## Section 11: Reputation

{% if g.has('reputation') %}
Every clan has a **Reputation Score**, a number from −100 to +100, starting at 0. It tracks how honourable or infamous the clan is perceived to be.

### Reputation Score and Tiers

{{ g.tier_table() }}

Use `/clan reputation` to see your clan's current score and tier.

### Reputation Deltas

| Action | Reputation Change |
|---|---|
{% if g.reputation_rows() %}
{{ g.reputation_rows() }}
{% endif %}
{% if g.built('construction_reputation') %}
| Oversee Construction | {{ g.buildings('construction_reputation') }} |
{% endif %}
{% if g.pack.trade_partners %}
| Lead Trade Mission with a partner off the map | See [Economic Missions](#economic-missions) |
{% endif %}
{% if g.reputation_changes() %}
{{ g.reputation_changes() }}
{% endif %}

### Passive Reputation Changes

At the end of each turn resolution, passive reputation adjustments are applied.{% if g.rep_or_not('peace') %} **A clan doing nothing gets {{ g.rep('peace') }} Reputation per turn** (the base peace bonus), provided it is not at war.{% endif %}


| Condition | Effect |
|---|---|
{{ g.passive_changes() }}

> **Alliance adjacency requirement:** The long-standing alliance bonus and milestone only apply when the two allied clans share a border (at least one province from each clan is directly connected). Long-distance alliances do not qualify.

### Tier Effects

Reputation also changes combat strength (see [Combat Strength](#combat-strength-cs)). Beyond that:

{% if g.tech('recruit_character') %}
- **Honorable** clans pay {{ characters.recruit_cost_honorable or 'no' }} Mon for Recruit Character.
{% endif %}
- **Pariah** clans cannot hire Samurai{% if g.tech('free_elite_on_recruit') %} and get no free Samurai from levies{% endif %}.
{% if characters.slots_pariah_bonus and g.has('reputation') %}
- **Pariah** clans have {{ count(characters.slots_pariah_bonus, 'extra character slot') }}.
{% endif %}
{% if g.tech('bribe_army') %}
- **Pariah** clans can bribe a Fortress holder's armies.
{% endif %}
{% if g.allows('rally_peasants') and g.rally_tiers() %}
- {{ g.rally_tiers() }} clans can be targeted by Rally Peasants.
{% endif %}
{% else %}
This game doesn't use it.

{% endif %}

---

## Section 12: Execution{% if g.has('captivity') %} and Capture{% endif %}


{% if g.has('captivity') %}
The `/clan execute` and `/clan capture` commands are both **free actions** (do not use the character's turn order) available only to the Daimyo. Both commands share the same target eligibility rules and roll mechanics.

**Capture resolves immediately** when the command is issued — no waiting for end-of-turn resolution.
{% else %}
`/clan execute` is a **free action** (it does not use the character's turn order) available only to the Daimyo.
{% endif %}

**Execution is queued** and resolves before mission resolution each turn.

### Valid Targets

- Any member of your own clan, regardless of their location
- Any foreign character currently located at **your capital**
{% if g.has('captivity') %}
- Any prisoner your clan has (execute only)
{% endif %}

The order is refused if your clan does not control its capital, and a character leading an army that is besieging your capital cannot be targeted.

### Global Per-Target Limit

A character may only be the target of **one** {% if g.has('captivity') %}capture or execute{% else %}execution{% endif %} attempt per turn, across all executors. Once any attempt (successful or failed) has been made against a character this turn, no further orders may target them until the next turn's queue is cleared. This applies regardless of who made the previous attempt.

### Resolution

{% if g.has('captivity') %}Both commands use{% else %}It uses{% endif %} a **d20 roll**. Success if roll ≤ threshold.

**Base threshold: {{ captivity.base_threshold }}** (modified by the authority difference between executor and target, capped at ±{{ captivity.authority_swing }})

| Modifier | Effect on Threshold |
|---|---|
| Each point of authority executor has above target (max +{{ captivity.authority_swing }}) | +1 |
| Each point of authority target has above executor (max −{{ captivity.authority_swing }}) | −1 |
| Secret order | −{{ captivity.secret_penalty }} |
| Target is currently leading an army | −{{ captivity.leads_army_penalty }} |
| Target is a foreign character (not in your clan) | −{{ captivity.foreign_penalty }} |

Threshold is capped between 1 and 20.

Because Authority is secret, the {% if g.has('captivity') %}capture and execution panels show{% else %}execution panel shows{% endif %} a **minimum** chance: the odds if the target's Authority were {{ captivity.authority_swing }} or more above yours. The real roll uses both characters' actual Authority.

**On success (execute):** Target is marked dead. Their title, clan, and Discord roles are removed. A public announcement is posted to the graveyard channel and `#world-declarations` (unless secret). If the order was public, a notice is also posted to the **target's colocation channel**.

{% if g.has('captivity') %}
**On success (capture):** Target's status is set to `"captured"`. Title, Faction, Authority and Discord roles are **unchanged**. The target is held in your capital's jail with a jail thread and their pending orders are cleared. An announcement is posted to `#world-declarations` (unless secret). Captured characters cannot take actions until released.

{% endif %}
**Secret successes are fully silent** — no colocation notice, and the target's clan orders channel is never notified regardless of outcome.

**On failure (execute):** The executor's clan orders channel is notified of the failure — this notification is always sent, even if the order was secret. If the order was public (not secret), the target's clan orders channel also receives a notification. A notice is always posted to the **target's colocation channel** (if one exists), visible to all characters sharing that province — this happens on any failure, even secret ones. Additionally, the **target is moved to their clan capital** when a roll fails.

{% if g.has('captivity') %}
**On failure (capture):** The executor's clan orders channel is notified of the failure — this notification is always sent, even if the order was secret. If the order was public (not secret), the target's clan orders channel also receives a notification. Additionally, the **target is moved to their clan capital** when a roll fails.

{% endif %}
A Daimyo may execute as many valid targets as they wish per turn — each is processed independently, subject to the global per-target limit above.

{% if g.has('captivity') %}
### Prisoners and Jail Threads

Prisoners are held at their captor's capital. Each prisoner has one private thread in `#jail`. It holds the prisoner and the captor clan's active members at the place the prisoner is held, and the members are updated every resolve. If the captor's capital moves, the prisoner moves with it at the next resolve (unless the new capital is itself in enemy hands). The thread stays the same, so its history is kept.

### Releasing Captured Characters

A Daimyo can release a prisoner at any time from `/clan prisoners`. No roll is needed. The prisoner is freed immediately and may act normally next turn. Releasing a prisoner also cancels any execution you had queued for them.

### Transferring Prisoners

A Daimyo can hand a prisoner to another active clan from `/clan prisoners`. This happens immediately, and the receiving clan does not need to accept. The prisoner moves to the new captor's capital (unless that capital is in enemy hands) and keeps their jail thread, whose members switch to the new captors. Any execution the old captor had queued for them is cancelled. A prisoner can't be transferred to their own clan; release them instead.

### Escape

A prisoner may attempt to escape with `/player escape` (or from `/clan prisoners`), **once per game year**:

- **Chance:** for every resolve spent captured, the chance rises by **{{ captivity.escape_per_turn }}% + 1% per {{ captivity.escape_authority_step }} Authority** (rounded down), up to **{{ captivity.escape_max }}%**. The count of resolves carries over through transfers and resets when the prisoner is freed. Prisoners keep their Authority while captured, so high-Authority prisoners escape much sooner:

{{ g.escape_table() }}

- **Assist (+ up to {{ captivity.assist_max }}%) is a betrayal:** any free, non-Daimyo member of the **captor's** clan may secretly help one of their clan's prisoners escape, from `/clan prisoners`. It is a free action that stays on from turn to turn until withdrawn or the prisoner leaves the clan's hands (freed, escaped, died or transferred). Their Daimyo is not told. Each assister adds more the more Authority they have, up to **+{{ captivity.assist_max }}%** at {{ captivity.assist_full_authority }} Authority; all assists together add at most **+{{ captivity.assist_max }}%**. Assisters who are captured, die, leave the clan or become Daimyo stop counting.
- **Rescue (+ up to {{ captivity.rescue_max }}%):** if a member of the prisoner's **own** clan has a pending **Infiltrate Province** order on the province where the prisoner is held, the prisoner's escape attempts that turn get **+{{ captivity.rescue_base }}%, plus {{ captivity.rescue_per_authority }}% per point of the infiltrator's Authority**, up to **+{{ captivity.rescue_max }}%**. Only the best infiltrator's bonus counts, however many clan members infiltrate. If the escape succeeds, every such infiltrator returns home with the prisoner (to the same destination) and their Infiltrate Province order ends. If the prisoner doesn't escape, the infiltration resolves as normal at end of turn.
- **Guards:** the captor's Daimyo may pay **{{ captivity.guard_cost }} Mon per turn for every −{{ captivity.guard_effect }}%** on a prisoner, up to {{ captivity.guard_max_cost }} Mon. The chance can fall to **0%**. Setting or raising a guard pays this turn's cost immediately; lowering it gives no refund. Each resolve charges the next turn; a clan that can't pay for every guard keeps what it can afford (prisoners in name order) and is told. Guards (and assists) end when the prisoner is freed or changes hands.
- **Final chance** = base + assist + rescue − guards, between 0% and 100%. The prisoner sees the full breakdown.
- The roll happens immediately. A failed attempt still uses up that year's attempt, and the captor is told.
- **Exposing traitors:** after a **successful** escape, each assister is exposed in their own (the captor) clan's orders channel with a **({{ captivity.exposure }} − Authority)%** chance, rolled separately. A failed escape never exposes anyone.
- **On success:** the prisoner is freed and goes to their clan capital. If the captor controls that capital, they go to the nearest province the captor doesn't control, preferring one their own clan controls. Both clans are told, and the escape is announced in `#world-declarations`.

Prisoners are also freed when their own clan takes the province they are held in. If another clan takes it, that clan becomes their captor.

{% endif %}
---

## Section 13: Letters

Characters can write letters to other clans — or issue public world declarations — via `/letter write`. Letters are **not delivered immediately** — they are staged as "Pending" and dispatched during turn resolution.

### Recipients

- **Clan letters:** Select any clan as the recipient. At dispatch, the letter appears in that clan's private thread in the letters channel, showing the sender's character name, title, and faction.
- **World declarations:** Select **"World"** as the recipient. At dispatch, the letter is posted publicly to the main letters channel, visible to all players. Use this for proclamations, ultimatums, or any announcement intended for the entire server.

### Dispatch Rules

Every clan can send **one letter per turn**: the Daimyo's most recent letter, or the clan's most recent if the Daimyo wrote none.{% if g.tech('unlimited_letters') %} With {{ g.req('unlimited_letters') }}, **all pending letters** are sent.{% endif %}


The limit covers clan letters and world declarations together.

### Ronin Letters

Ronin characters may also write letters. A personal private thread in the letters channel serves as their mailbox. They can send **one letter per turn**, their most recent, whatever anyone's tech.

### Player-to-Player Letters

Characters may also send private letters directly to a named character. The letter is delivered to that character's personal thread, visible only to the recipient.

**Dispatch limit:** Player-to-player letters have their own limit for each sender, separate from the clan's. The same rules apply. A clan member can send one clan letter and one personal letter in the same turn.

---

## Section 14: Faction Elimination

A clan that ends a turn with **no armies and no controlled provinces** is automatically **eliminated** at resolution.

When elimination is triggered:
- The clan is dissolved and its Discord role is removed.
- Its orders channel and team-chat channel are deleted.
- Its private diplomatic channels (created via Establish Relations) are archived, not deleted: renamed with an `archived-` prefix, locked to read-only for other clans, and hidden from everyone else.
- All non-dead characters in the clan are converted to **Ronin** status — they retain their character name and Authority but have no clan affiliation.{% if g.has('captivity') %} This includes characters who were captured at the time of elimination (they remain captured but lose their faction). Prisoners held by the eliminated clan are freed.{% endif %}


Ronin survivors may {% if g.allows('rally_peasants') %}subsequently attempt `/social rally-peasants` if they meet the Authority requirement, or may {% endif %}join another clan if one has an open character slot.

> **Eliminated dead:** Characters who were dead at the time of elimination are not converted — they have already been removed from play.

> **Siege timing:** A clan whose last army is destroyed and whose last province is captured in the same resolution pass will be eliminated that turn. Do not allow your only remaining army to be besieged with no reinforcements incoming.

---

## Section 15: Summary of Derived Stats

The bot recalculates province stats before and after each resolution. This is what goes into them.

### Province Stats Formula Reference

**Tax and manpower regen:** the province type's base{% if g.tech('urban_regen') %}, urban provinces with {{ g.sources('urban_regen') }}{% endif %}{% if g.tech('capital_regen') %}, the capital with {{ g.sources('capital_regen') }}{% endif %}{% if g.built('regen') %}, {{ g.buildings('regen') }}{% endif %}.

**Tax stockpile cap:** the province type's base{% if g.tech('stockpile_cap') %}, {{ g.sources('stockpile_cap') }}{% endif %}{% if g.tech('capital_stockpile_cap') %}, the capital with {{ g.sources('capital_stockpile_cap') }}{% endif %}{% if g.built('tax_cap') %}, {{ g.buildings('tax_cap') }}{% endif %}.

**Manpower stockpile cap:** the province type's base{% if g.tech('stockpile_cap') %}, {{ g.sources('stockpile_cap') }}{% endif %}{% if g.tech('capital_stockpile_cap') %}, the capital with {{ g.sources('capital_stockpile_cap') }}{% endif %}{% if g.built('manpower_cap') %}, {{ g.buildings('manpower_cap') }}{% endif %}.

{% if g.bonuses('tax_yield') %}
**Mon bonus when taxing:** {{ g.bonuses('tax_yield') }}.

{% endif %}
{% if g.bonuses('levy_bonus') %}
**Extra units when recruiting levies:** {{ g.bonuses('levy_bonus') }}.

{% endif %}
{% if g.bonuses('elite_discount') %}
**Samurai discount:** {{ g.bonuses('elite_discount', -1) }}.

{% endif %}
{% if g.built('seat') %}
**Passive Mon income:** a Court pays {{ g.seat_income() }}, every turn.

{% endif %}
Building discounts are in [Section 6](#building-discounts).
