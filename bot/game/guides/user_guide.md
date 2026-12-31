# {{ game }}: Player Command Guide
_Built with the HKCU SDK_

Welcome to {{ game }}! This guide explains how to use the Discord bot that runs the game. If you've never used a Discord bot before, start with Section 1.

For rules, prices and odds, see the [Rules Guide](/). If the two guides ever disagree, the Rules Guide is correct.

---

## Table of Contents

[[contents]]

---

## Section 1: How Discord Slash Commands Work

Discord bots use **slash commands**, which means every command starts with a forward slash (`/`). You don't type these in regular chat — you type them in the message box, and Discord shows you a menu of available options.

**How to use a slash command:**

1. Click into any text channel's message box.
2. Type `/`. A menu will pop up listing available commands.
3. Start typing the command name (e.g., `player`) and the menu will filter down.
4. Click the command you want, or keep typing to narrow it further.
5. If the command needs extra information (like choosing a province), Discord will show you the required fields. Fill them in, then press Enter.

**Important things to know:**

- All responses from the bot are **ephemeral** — only *you* can see them. Nobody else in the channel sees your command responses. Use commands freely without worrying about cluttering the chat.
- Commands are organized into **groups**. All army-related commands are under `/army`, all economic commands are under `/econ`, and so on.
- Some fields offer **autocomplete** — as you type, the bot will suggest valid options. Always prefer to select from the autocomplete list rather than typing freehand, as the bot will reject options it doesn't recognize.
- You can only submit **one order per turn**. If you submit a second order, it will overwrite your first. Choose carefully before you submit.

---

## Section 2: Getting Started — First Steps

Before you can use any order commands, you need to register your character.

### `/player register`

Registers you on the game roster. The bot reads your Discord display name and your server roles to automatically assign your character name, clan, and title. Run this command once when you first join the game. You can run it again if your nickname or roles change and you need to update your entry.

After registering, use `/player status` to confirm everything looks correct.

### `/player clan`
Shows your clan membership and any invitations you've received, with buttons to act on them:

- **Accept** an invitation to join that clan at once. You must still be at the clan's capital, and the clan must have a free character slot. If you were in another clan, you leave it.
- **Decline** an invitation. The inviting clan is told.
- **Leave clan…** (with a confirmation step) to become a **Ronin**. Your old clan is told.

Changing clan or leaving clears your title and this turn's order, and you give up command of any army you lead (the army stays with your old clan). Your Discord clan role is switched automatically. A **Daimyo** can't leave or change clan; abdicate first, with `/clan titles`. {% if g.has('captivity') %}Prisoners can't change clan. {% endif %}Invitations lapse at the next resolve.

---

## Section 3: Checking Your Status

These commands let you look up information about yourself, your clan, and the game world. **None of these submit an order** — they are read-only.

### `/player status`
Shows your full character sheet: character name, faction (clan), title, current location, current mission (if any), mission location, order details, Authority Score, and status.

### `/time`
Shows the current turn number, season, and year. Use this to track where you are in the game cycle.

### `/clan treasury`
Shows your clan's current Mon (currency) balance.

### `/clan members`
Lists all characters in your clan, with their current location and title.

### `/clan holdings`
Lists all provinces owned by your clan, including terrain type, resource type, and province classification.

### `/clan mission-status`
**Daimyo only.** Shows which members of your clan have submitted a mission for the current turn and which have not. Mission details are not revealed — only presence or absence. Use this before submitting orders to see who still needs to act.

### `/clan check-knowledge`
Shows your clan's Knowledge and its level in each tech tree.

### `/clan relations`
Lists your clan's alliances, pacts and wars.

### `/clan diplo-pending`
Lists the diplomacy actions your clan has submitted this turn.

### `/map`
Shows the current province map.

### `/clan reputation`
Shows your clan's current Reputation Score and tier (Honorable, Respected, Neutral, Dishonorable, or Pariah). See Section 9 for what each tier means.

### `/clan province-detail [province]`
Shows the full stats for any province your clan owns: type, terrain, resource, buildings and stockpiles. Stockpiles are shown as `current / cap (+regen per turn)`.

### `/army known-armies`
Lists all of your clan's armies with full unit breakdowns. Also shows foreign armies you can detect and any active sieges visible to your clan, organized into sections:

- **Your Armies** — all of your clan's armies, full detail everywhere (location, leader, unit composition).
- **Besieged Fortresses** — any fortress currently under siege that you own **or** are besieging. Shows the fortress level, siege timer, garrison strength, owner, and which clans are besieging. Only shown when applicable.
- **Armies in Your Province** — foreign armies sharing your current location, limited detail (clan, location, total unit count only). Only shown when such armies exist.
- **Armies in Range** — foreign armies {{ g.vision() }} of your owned territory, limited detail (clan, location, total unit count only).

{% if g.guns %}
### `/army count-guns`
Shows your clan's gun stockpile. Guns are used up by Firearm Drill.

{% endif %}

---

> **Instant army actions below** — these are gameplay actions that do **not** consume your character's turn order. They take effect immediately when submitted, any time during the turn.

### `/army split [army] [unit counts...]`
**Instant action. Does not use your turn order.** Split units from one of your clan's armies into a new army at the same location. Select the source army from autocomplete, then enter the number of each unit type to transfer (all default to 0). The new army is created with a randomly generated name and immediately appears in the same province. At least 1 unit must be transferred. **Armies that are currently in retreat cannot be split.**

### `/army merge [army] [target_army]`
**Instant action. Does not use your turn order.** Merge two of your clan's armies that are in the same province. The smaller army is absorbed into the larger one (by total unit count). The absorbed army is deleted and its units are added to the surviving army. Both armies must be in the same province — use autocomplete to select the second army.

### `/army rename [army] [new_name]`
**Instant action. Does not use your turn order.** Rename one of your clan's armies. Select the army from autocomplete and enter a new name (max 50 characters). Army names must be unique. The new name takes effect immediately.

### `/army set-levy-mode [mode]`
**Daimyo only. Instant action. Does not use your turn order.** Set where bonus levies (from buildings or tech, rather than a recruiting order) are placed. Choose one of two modes:

- **Add to largest army in province** (`largest_army`): they join the largest friendly army already in that province.
- **Create a new army** (`new_army`): they always form a new army.

This setting applies clan-wide and persists until changed.

---

## Section 4: Clan Management

These commands manage your clan's diplomatic relationships. Most are only usable by the Daimyo.

> **Free actions explained:** Commands marked **Free action** do not consume your character's turn order. The Daimyo can submit any number of free actions in addition to a regular mission order in the same turn.

### `/clan capture`
**Daimyo only. Free action.** Opens a capture panel. Pick a target from the list, set **Secret** on or off, and press **Attempt capture**. Capture **resolves immediately** when you press the button, not at end-of-turn. The list shows every valid target: any member of your own clan, and any foreign character currently at your capital. Characters already targeted this turn, prisoners, and leaders of an army besieging your capital are left out.

**Odds are a minimum.** Authority is secret, so the panel can't know the exact chance. It shows the chance you are guaranteed even if the target's Authority is {{ captivity.authority_swing }} or more above yours. Each point of Authority you have over the target raises the real chance by 5%. Selecting a target shows the full breakdown.

On success, the target's status is set to `"captured"`. They keep their Title, Faction and Authority, but cannot take actions.

**On failure:** Your clan's orders channel is notified (even if the attempt was secret). If it was not secret, the target's orders channel is also notified. The **target is moved to their clan capital**.

**Global per-target limit:** Once anyone has made a capture or execute attempt against a character this turn, no further capture or execute orders can target them until the next turn.

---

### `/clan execute`
**Daimyo only. Free action.** Opens an execution panel. It lists the executions you have queued this turn and every valid target{% if g.has('captivity') %}, with prisoners you hold first (🔒){% endif %}. Pick a target, set **Secret**, and press **Queue execution**. Executions resolve at end-of-turn. Picking a target you have already queued (⏳) offers **Update order** (to change the Secret setting) and **Cancel queued execution**. Valid targets are any member of your own clan (wherever they are){% if g.has('captivity') %}, any prisoner your clan has{% endif %} and any foreign character at your capital. The odds shown are a minimum because the target's Authority is hidden.

{% if g.has('reputation') %}
> **Reputation warning:** A public execution gives your clan {{ g.rep('execution') }} Reputation, and a failed one (public or secret) {{ g.rep('failed_execution') }}. A secret success is silent and changes nothing. Make sure the kill is worth it before committing.

{% endif %}

**On failure:** Your clan's orders channel is notified (even if the order was secret). If the order was not secret, the target's orders channel is also notified. A notice is also posted to the **target's colocation channel** (if one exists), visible to anyone sharing that province. The **target is moved to their clan capital**.

---

### `/clan prisoners`
**Anyone in a clan.** Lists the prisoners your clan has (with a link to each jail thread and their guard level) and your own members held by other clans. The **Daimyo** also gets controls for a selected prisoner:

- **Release** frees them immediately, and cancels any execution you had queued for them.
- **Transfer…** hands them to another clan immediately. The receiving clan doesn't need to accept. The prisoner moves to the new captor's capital, keeps the same jail thread, and the thread's members switch to the new captors. Any execution you had queued for them is cancelled. You can't transfer a prisoner to their own clan; release them instead.
- **Guard…** posts guards on them: every **{{ captivity.guard_cost }} Mon per turn cuts their escape chance by {{ captivity.guard_effect }}%** (up to {{ captivity.guard_max_cost }} Mon). Setting or raising a guard pays this turn's cost straight away; lowering it gives no refund. Each resolve charges the next turn automatically. If your clan can't afford every guard, guards are lowered to what it can pay for and you are told. Guards end when the prisoner leaves your hands.
- **Execute…** opens the execution panel with that prisoner selected.
- **Open jail thread** links straight to their thread.

**Members other than the Daimyo** can instead **betray their clan** by secretly helping one of its prisoners escape (**Assist escape**). It is a free action and stays on, turn after turn, until you stop it or the prisoner leaves your clan's hands. Your Daimyo isn't told: only you see the 🤝 marker. Your help raises their escape chance, more the more Authority you have, up to **+{{ captivity.assist_max }}%** at {{ captivity.assist_full_authority }} Authority. All assists together add at most **+{{ captivity.assist_max }}%**. The risk: if they escape, each helper has a **({{ captivity.exposure }} − Authority)% chance of being exposed** in your clan's orders channel. A failed escape never exposes anyone.

If you are a prisoner yourself, this shows your captive's view instead (see `/player escape`).

---

### `/player escape`
**Prisoners only.** Shows who holds you, where you are held, a link to your jail thread, and your escape chance. For every resolve you spend captured, your chance rises by **{{ captivity.escape_per_turn }}%, plus 1% for every {{ captivity.escape_authority_step }} Authority you have**, up to **{{ captivity.escape_max }}%**. Members of your captors' clan secretly helping you add up to **+{{ captivity.assist_max }}%**, and a clan member with a pending `/social infiltrate-province` order on the province where you're held adds **{{ captivity.rescue_base }}% + {{ captivity.rescue_per_authority }}% per point of their Authority, up to +{{ captivity.rescue_max }}%**. Only the best infiltrator counts. Your captors' guards subtract **{{ captivity.guard_effect }}% per {{ captivity.guard_cost }} Mon** they pay each turn (down to 0%). If you escape with a clan member's help this way, they come home with you and their infiltration ends. The panel shows each part. You get **one attempt per game year**, and a failed attempt uses it up. The attempt resolves immediately. If you escape, you go to your clan capital, unless your captors control it; then you go to the nearest province they don't control. Your captors and your clan are told, and the escape is announced in `#world-declarations`. `/player status` shows the same view while you are captured.

---

### `/clan titles`
**Anyone in a clan can view; Daimyo only to change. Free action.** Lists the Daimyo and every title, who holds it{% if g.has('captivity') %} (captured holders are marked ⛓){% endif %}, and what your clan still needs to unlock the others. The Daimyo picks a title, then a member, and the panel spells out what will happen before you press **Grant title**:

- Each title has one holder, so granting it takes it from the current holder{% if g.has('captivity') %}, even if they are a prisoner{% endif %}.
- Each member holds one title, so the new holder gives up their old one.
- **Revoke title** takes a title away and leaves it vacant.
- **Abdicate** hands the Daimyo title to another player in your clan.

NPC retainers can hold titles. {% if g.has('captivity') %}Prisoners keep their titles but can't be granted new ones. {% endif %} Your clan's orders channel is told of every change, and Discord title roles are updated automatically.

---

### `/clan invite`
**Daimyo only. Free action.** Opens an invite panel listing the players currently at your capital who could join: Ronin and members of other clans (except their Daimyo{% if g.has('captivity') %}, prisoners{% endif %} and NPCs). It shows how many character slots your clan has filled. Pick a player and press **Send invite** (or **Withdraw invite**). The player gets a DM, if they accept DMs, and can answer with `/player clan` until the next resolve. Accepting needs a free slot at that moment.

---

### `/clan clear-orders`
**Daimyo only. Free action. Once per turn.** Clears the pending order of **every** member of your clan for the current turn. The bot lists the orders that will be cleared and asks you to confirm. Your clan's orders channel is notified when orders are cleared. A use that finds no orders to clear does not count against the once-per-turn limit.

---

### `/diplo declare-war [target_clan]`
**Daimyo only. Free action.** Queue a war declaration against another clan. Takes effect at turn resolution.

{% if g.has('reputation') %}
**The Reputation penalty depends on actual fighting.** Declaring war on an Honorable or Respected target sets a rate ({{ g.rep('war_on_honorable') }} or {{ g.rep('war_on_respected') }}) for each battle or capture **between you and that specific target the same turn**. Declare war and don't fight that turn — no penalty. Combat against other clans doesn't count, and the penalty is applied once, after battles resolve.

{% endif %}
**Third parties get an opt-in choice, not a forced cascade.** Nobody is automatically dragged into your war. Instead, your **direct (1st-order) allies**, the defender's **direct allies**, and the defender's **defensive pact partners** each get a **war opportunity**: they may declare war on the opposing principal {{ g.opportunity() }}{% if g.has('reputation') %}, at **no reputation cost**{% endif %} and with immediate freedom to move against them. Their orders channel is notified when this opportunity opens. If they let it lapse, their alliance/pact with their bonded clan is automatically broken{% if g.has('reputation') %} ({{ g.rep('ignore_bond') }} Reputation if {{ year }}+ turns old){% endif %}. This does not chain past 1st order, and a clan allied to both sides can freely pick one without extra penalty.

---

### `/diplo propose-alliance [target_clan]`
**Daimyo only. Free action.** Propose a formal alliance. **Both clans must submit this command targeting each other in the same turn** for the alliance to form. A one-sided proposal does nothing. Once formed, the two clans are mutual allies: their armies may share provinces, and fight on the same side, with no battle, no pillage, and no penalty.

To break an alliance, use `/diplo break-alliance [target_clan]`. This is unilateral — only one clan needs to submit.{% if g.has('reputation') %} Breaking an alliance that has stood for a full year ({{ year }} turns) means {{ g.rep('break_alliance') }} Reputation for your clan.{% endif %}

---

### `/diplo break-alliance [target_clan]`
**Daimyo only. Free action.** Unilaterally break an existing alliance. Only one clan needs to submit. It takes effect at the next resolution.{% if g.has('reputation') %} If the alliance has stood for a full year ({{ year }} turns), your clan gets {{ g.rep('break_alliance') }} Reputation.{% endif %} Set `downgrade: True` to turn it into a defensive pact instead{% if g.has('reputation') %} ({{ g.rep('downgrade_alliance') }} Reputation for an alliance that old){% endif %}.

---

### `/diplo declare-peace [target_clan]`
**Daimyo only. Free action.** Propose an end to an active war. **Both clans must submit this command targeting each other in the same turn** for peace to take effect. One-sided proposals do nothing. On success, the `at_war` state is removed{% if g.has('reputation') %} and each clan gets **{{ g.rep('peace_of_honour') }} Reputation (Peace of Honour)** — **provided the war lasted at least {{ count(diplomacy.peace_min_turns, 'turn') }} and saw at least {{ count(diplomacy.peace_min_battles, 'battle') }}** between the two clans. Wars that fall short of either grant no Reputation bonus{% endif %}.

{% if g.has('reputation') %}
> **Defender's Honour:** If one clan clearly initiated the war (they declared war first) and the other did not, the non-initiating side gets an additional **{{ g.rep('defenders_honour') }} Reputation** on top of the Peace of Honour bonus. The same minimums apply.
{% endif %}

---

### `/diplo propose-defensive-pact [target_clan]`
**Daimyo only. Free action.** Propose a defensive pact. **Both clans must submit this command targeting each other in the same turn** for the pact to form. Pact partners share provinces and fight on the same side, as allies do. When a clan is declared war upon, its pact partner gets a **war opportunity** to join in on the defender's side. If it lets that lapse, the pact is broken.

---

### `/diplo cancel [action_type] [target_clan]`
**Daimyo only. Free action.** Cancel a pending diplomacy action you submitted this turn before it resolves. Select the action type and target clan from autocomplete.

---

### `/diplo transfer-province [province] [target_clan]`
**Daimyo only. Free action.** Agree to transfer control of a captured province between your clan and another. **Both clans must submit this command targeting each other with the same province in the same turn** for the transfer to resolve. A one-sided submission does nothing.

The province must be an occupied/captured territory (controlled but not owned by the controlling clan). Provinces you own outright cannot be transferred. The transfer resolves at end-of-turn — the controlling clan loses control and the receiving clan gains it.

---

## Section 5: Submitting Orders

The commands below submit your character's order for the current turn. **You can only have one active order at a time.** Submitting a new order will replace your previous one — the bot warns you when this happens and shows the order that was replaced.

When you submit an order, the bot confirms what you set. You can check your current order at any time using `/player status`.

{% if g.letters %}
Orders **don't move** your character. Your character can act in the province they are in, or send an order **by letter** to a province {% if g.pack.letter_range %}up to {{ count(g.pack.letter_range, 'province') }} away, counting every border{% else %}any distance away{% endif %}. The bot does this for you: give the order as usual. Some orders must be given in person, so travel there first with `/social move`, which takes a turn. Each command says which kind it is.
{% elif g.pack.require_presence %}
Orders **don't move** your character to a province. Travel there first with `/social move`, which takes a turn, then give the order. Where your character must be is noted under each command.
{% else %}
Each order also determines where your character **moves** during resolution — this is noted under each command.
{% endif %}

> **Daimyo: Setting orders for clan members**
> Every mission command has an optional `set_for` parameter. When used, the Daimyo can submit a mission on behalf of a clan member who has not yet acted this turn. The `set_for` field autocompletes to clan members without an active mission. All normal command requirements still apply to the target — if a command requires a specific province, tech level, or title, the target must meet those requirements. The command will fail if the target already has a mission set. Use `/clan mission-status` to see who still needs an order before submitting.

---

### Army Orders (`/army`)

#### `/army sally-out [province]`
Order a besieged garrison to abandon the fortress and form a field army in the same province. Select a province from autocomplete — only provinces your clan **owns** that are currently under siege appear. The entire garrison transfers into a new field army at that location; the garrison is emptied and the fortress siege status is cleared.

The new army carries a **no-retreat flag**: it cannot fall back into the fortress and fights any open-field battle in the province without the option to retreat into the walls. The flag is cleared automatically once all hostile armies leave the province.

This mission resolves **before all other missions** — the new field army is present and eligible for battle resolution the same turn it is created.

{{ g.gains_line('sally_out') }}> **Movement:** {{ g.movement("moves to", "the selected province", True) }}

---

#### `/army lead-army [army] [province]`
Command one of your clan's armies to move up to {{ count(combat.move_range, 'province') }}{% if g.tech('friendly_move_range') %}, or further through friendly territory with the right tech{% endif %}. Select the army from autocomplete (only your clan's armies appear), then select the destination province (only reachable provinces appear). You may also select the army's **current province** to hold position — the army stays in place and your character moves to that location.

> **You can move into any province.** The consequences depend on your relationship with its controller at resolution:
> - **Allied:** No battle, no pillage, no penalty.
> - **Not allied, no opposing army present:** No battle. You pillage the tax stockpile and take control of the province. {% if g.has('reputation') %}If you haven't declared war on the controller, you also get {{ g.rep('undeclared_capture') }} Reputation.{% endif %}
> - **Not allied, opposing army present:** Battle.{% if g.has('reputation') %} If you haven't declared war, you get {{ g.rep('undeclared_battle') }} Reputation per battle, and {{ g.rep('undeclared_capture') }} more if you capture the province.{% endif %}

> **Range:** Your army may move **{{ count(combat.move_range, 'province') }}** through any territory.{% if g.tech('friendly_move_range') %} Tech adds to that: {{ g.sources('friendly_move_range') }}. Every province past the usual range must be controlled by your clan, a mutual ally or a defensive-pact partner.{% endif %}


> **Siege-lock:** An army besieging a Fortress may only move to provinces controlled by your clan or a mutual ally (not a defensive-pact partner).

> **Mountain borders** are impassable{% if g.tech('cross_mountains') %} until your clan has {{ g.req('cross_mountains') }}{% endif %}.

> **Pinning:** An army cannot move to a province your clan doesn't control if its current province holds a hostile (non-allied) army, or if its current province has a Fortress and isn't controlled by your clan. Moving to your own territory is always permitted.

{% if g.season_with('winter') %}
> **Winter:** Armies cannot move. {% if g.pack.require_presence %}Your character stays with the army.{% else %}Your character still travels to the ordered province.{% endif %}

{% endif %}
{{ g.gains_line('lead_army') }}> **Movement:** {% if g.pack.require_presence %}Your character must already be with the army, and moves with it.{% else %}Your character moves to the destination province along with the army.{% endif %}

---

#### `/army hire-samurai [province] [count]{% if g.pack.elites | length > 1 %} [unit (optional)]{% endif %} [attach (optional)]`
Recruit 1–{{ g.order('hire_samurai', 'max_units') }} Samurai at a province your clan owns, for {{ g.cost(g.pack.elites) }} Mon each before discounts. If the treasury can't afford the full count, the bot recruits as many as it can.{% if g.pack.elites | length > 1 %} Pick which kind with **unit**; prices are in the Rules Guide's [Unit Types](/#unit-types) table.{% endif %}

Use the optional **attach** field to add the new units to an existing army in that province instead of creating a new one. If that army is gone at resolution, a new army is created.

{{ g.gains_line('hire_samurai') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

#### `/army rally-samurai [province] [count]{% if g.pack.elites | length > 1 %} [unit (optional)]{% endif %} [attach (optional)]`
**Shogunate only.** Recruit 1–{{ g.order('rally_samurai', 'max_units') }} Samurai at a province your clan owns, for {{ g.cost(g.pack.elites, supreme=True) }} Mon each before discounts.

Use the optional **attach** field to add the new units to an existing army in that province instead of creating a new one.

{{ g.gains_line('rally_samurai') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

{% if g.siege_weapons %}
#### `/army produce-siege-weapons [province]{% if g.pack.siege_units | length > 1 %} [unit (optional)]{% endif %} [attach (optional)]`
**Requires {{ g.building_names('siege_works') }}** in the province. Recruit one Siege Weapons unit for {{ g.cost(g.pack.siege_units) }} Mon. Only suitable provinces appear in autocomplete.

Use the optional **attach** field to add the new units to an existing army in that province instead of creating a new one.

{{ g.gains_line('produce_siege_weapons') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

{% endif %}
{% if g.guns %}
#### `/army firearm-drill [army] {{ g.drill_options() }}{% if g.pack.gun_units | length > 1 %} [into (optional)]{% endif %}`
Convert levies in one of your armies into Firearm Levies, using 1 gun each from your clan's stockpile. Enter how many of each type to convert (all default to 0; at least one is needed). Check your stockpile first with `/army count-guns`. If you have too few levies or guns, the bot converts as many as it can.

{{ g.gains_line('firearm_drill') }}> **Movement:** {{ g.movement("moves to", "the army's current location", True) }}

---

{% endif %}

#### `/army assault-management [army] [assault] [siege_weapons (optional)]`
Give orders to an army that is besieging a Fortress. Autocomplete shows only armies in provinces with an active siege.

- **`assault: True`** — your army storms the Fortress this turn. Only your clan and its mutual allies take part. If neither side is routed, the siege timer still drops by 1. If the garrison is destroyed, the province is captured. If your side is routed, it retreats, and the siege lifts if no besiegers remain.
- **`assault: False`** — your army holds the siege, and the timer ticks down normally.
{% if g.siege_weapons %}
- **`siege_weapons` (0–4, default 0)** — how many siege weapons to fire this turn. Each is used up and lowers the Fortress by {% if g.siege_power %}one or more levels{% else %}one level{% endif %}. At level 0 the Fortress is destroyed and the garrison must fight in the open. You can fire and assault in the same turn; they fire first.
{% endif %}

If hostile field armies are also in the province, a field battle follows. The garrison takes no part in it.

{{ g.gains_line('assault_management') }}> **Movement:** {{ g.movement("moves to", "the army's current province", True) }}

---

{% if g.tech('bribe_army') %}
#### `/army bribe-hostile-army [province] [bribe_amount]`
**Requires {{ g.req('bribe_army') }}.** Bid Mon to take over every eligible hostile army in a province. If your bid exceeds their **combined** Combat Strength (leaders don't count), they all join your clan. **The Mon is spent whether or not it works.** The province must be within {{ count(g.pack.order('bribe_hostile_army', 'range'), 'province') }} of one you control or of one of your armies.

Some armies can't be bribed, such as those of the clan that controls a Fortress in the province. See [the Rules Guide](/) for the full list.

> **Gains and costs:** {{ g.change('bribe_hostile_army', 'authority') }} Authority, whatever happens.{% if g.gains('bribe_hostile_army', ('authority',)) %} If the bribe works: {{ g.gains('bribe_hostile_army', ('authority',)) }}.{% endif %}

> **Movement:** {{ g.movement("moves to", "the target province") }}
{% endif %}

---

### Social Orders (`/social`)

#### `/social move [province] [target_player]`
Move your character to any province{% if g.order('travel', 'range') %} within {{ count(g.pack.order('travel', 'range'), 'province') }} of where they are, counting every border{% endif %}. Be cautious: moving into a province controlled by an enemy clan is risky.

**Follow a player:** Instead of naming a province, you can name a **`target_player`** character. You move to where that character was at the start of the turn, not to where they go this turn.{% if g.order('travel', 'range') %} If that is out of range, you stay where you are.{% endif %}

> Provide either `province` or `target_player`, not both.

{{ g.gains_line('travel') }}> **Movement:** Your character moves to the selected province (or the target character's location).

---

#### `/social establish-relations [target_clan]`
Open a private diplomatic channel between your clan and the target clan. At resolution, a new Discord channel is created (named "Your Clan - Target Clan") visible only to both clan roles, with a 2-hour slowmode. If a channel already exists between the two clans, the mission still completes with no duplicate created.

{{ g.gains_line('establish_relations') }}> **Movement:** Your character does not move.

---

#### `/social slander-opponent [target]`
Change another character's Authority by {{ g.change('slander_opponent', 'target_authority') }}. This is a political attack that weakens a rival's standing in their clan. **The action is announced publicly in #world-declarations** (the target's name is mentioned but not the attacker's).

> **Ronin:** If you have no clan, the target's Authority changes by {{ g.change('slander_opponent', 'target_authority_ronin') }} instead.

{{ g.gains_line('slander_opponent') }}> **Movement:** Your character stays at their current location.

---

#### `/social bestow-praises [target]`
Change another character's Authority by {{ g.change('bestow_praises', 'target_authority') }}. A goodwill gesture that boosts an ally's standing. **The action is announced publicly in #world-declarations** (the target's name is mentioned).

> **Ronin:** If you have no clan, the target's Authority changes by {{ g.change('bestow_praises', 'target_authority_ronin') }} instead.

{{ g.gains_line('bestow_praises') }}> **Movement:** Your character stays at their current location.

---

#### `/social promote-self`
Proclaim your own greatness to change your Authority. No additional options needed. **The action is announced publicly in #world-declarations** (your character's name is mentioned).

> **Ronin:** If you have no clan, your Authority changes by {{ g.change('promote_self', 'authority_ronin') }} instead.

{{ g.gains_line('promote_self') }}> **Movement:** Your character stays at their current location.

---

#### `/social promote-clan`
Raise your clan's standing. The action is announced publicly in #world-declarations.

{{ g.gains_line('promote_clan') }}> **Movement:** Your character stays at their current location.

---

#### `/social infamize-clan`
Shame your own clan. The action is announced publicly in #world-declarations.

{{ g.gains_line('infamize_clan') }}> **Movement:** Your character stays at their current location.

---

#### `/social infiltrate-province [province] [sabotage (optional)]`
Send your character on a spy mission into any province. At resolution:

1. The target province's **Tax Stockpile** and **Manpower Stockpile** each drop by {{ g.order('infiltrate_province', 'stockpile_drain') }} (floored at 0). Multiple clan members infiltrating the same province stack. **Set `sabotage: False` to skip the stockpile drain entirely** — this stealth mode still delivers the intel report but leaves no material trace.
2. A full **province intelligence report** is posted to your clan's orders channel: terrain, resource, province type, buildings, stockpile levels, and the composition of any armies present.
3. A **risk roll** determines your fate. Base odds are {% if g.has('captivity') %}{{ g.order('infiltrate_province', 'capture_chance') }}% capture + {% endif %}{{ g.order('infiltrate_province', 'kill_chance') }}% kill. The highest Authority among the leaders of armies in the province is added.
{% if g.has('captivity') %}
   - **Captured:** Status set to `"captured"` (the order's costs still apply). A brief public notice is posted to `#world-declarations` (province not revealed). Your orders channel and the province controller's orders channel each receive a detailed notification.
{% endif %}
   - **Killed:** Removed from the roster, title/clan/Discord roles stripped. Announced in the graveyard.
   - **Escaped:** No further consequence beyond the costs below.
4. The order's gains and costs apply whatever the outcome.

{% if g.allows('counterspy') %}
**Counterspy interaction:** Counterspy resolves before Infiltrate Province. If an enemy Counterspy catches you this turn, {% if g.has('captivity') %}your intel is still delivered but you automatically skip the capture/kill risk roll. The order's costs still apply, and your character is imprisoned (moved to the counterspy's capital){% else %}your character is sent home and learns nothing. The order's costs still apply{% endif %}.

{% endif %}

Multiple clan members may each run this mission against different provinces simultaneously. Two spies from the same clan may also target the same province — each drains stockpiles independently.

> **Stealth tip:** Set `sabotage: False` when you want pure intelligence without alerting the target. A province whose stockpiles suddenly drop is a clear sign someone infiltrated it. Omitting the drain leaves no material trace, making it much harder for the owner to know they were watched.

{{ g.gains_line('infiltrate_province') }}> **Movement:** {{ g.movement("moves to", "the target province", True) }}

---

#### `/social counterspy`
Set your character to watch for enemy spies infiltrating your controlled territory. Counterspy resolves **before** Infiltrate Province{% if g.has('captivity') %} — so caught spies still deliver their intel but skip the capture/kill risk roll{% endif %}.

Your character catches **one** enemy character running `infiltrate-province` whose target province is currently **Controlled by** your clan. The caught spy {% if g.has('captivity') %}has their status set to `"captured"`{% else %}is sent home with no report{% endif %}; the catch is announced in your faction orders channel only.

If multiple enemy spies are eligible, one is selected at random. If no eligible spies are present, the mission completes with no catch. Multiple clan members may run Counterspy simultaneously — each catches one spy independently (so two counterspies can catch two spies).

> **No catch is announced in `#world-declarations`.** Only your faction orders channel receives the notification.

{{ g.gains_line('counterspy') }}> **Movement:** {{ g.movement("moves to", "your clan's capital", True) }}

---

#### `/social track-down [target]`
Locate a named character. Always succeeds. At resolution, a report is posted to your clan's orders channel showing the target's:

- Last known location (current location before the turn resolved)
- Active mission this turn
- End-of-turn destination (where they will be after resolution)

Your character does not move.

> **Use case:** Before an execution{% if g.has('captivity') %} or capture attempt{% endif %}, send a character on Track Down to confirm the target is still at your capital. Track Down resolves last — the end-of-turn destination it reports is accurate, so you'll know whether the target submitted a Travel order before wasting an attempt.

{{ g.gains_line('track_down') }}> **Movement:** Your character stays at their current location.

---

#### `/social rally-peasants [clan_name]`
**Ronin only. Once per game.** Agitate the people where you stand, to found a new clan. Enter the new clan's name in the `clan_name` field.

- Your **Authority must exceed the controlling Daimyo's**.
{% if g.has('reputation') %}
- The controlling clan must be {{ g.rally_tiers() | replace(' and ', ' or ') }}, or the province uncontrolled.
{% endif %}
- It can take several successful turns in the same province{% if g.has('reputation') %}, depending on that clan's Reputation{% endif %}. The bot tells you how far along you are. The clan is warned each time,{% if g.allows('counterspy') %} and can catch you with Counterspy{% endif %}.
{% if g.built('seat') %}
- It never works in a province with a Court.
{% endif %}

On success you become Daimyo of a new clan that owns the province, with a rebel army, and are at war with the clan that controlled it. Your army must still win control. Discord roles and channels are set up automatically. The [Rules Guide](/) has the full rules.

If the Authority check fails, you lose the turn but nothing else.{% if g.allows('promote_self') %} `/social promote-self` is one way to build Authority.{% endif %}

{{ g.gains_line('rally_peasants') }}> **Movement:** Your character stays at their current location.

---

#### `/social claim-daimyo`
Attempt to seize the Daimyo position within your clan. Only works if you are not already the Daimyo. The loser may flee (losing their title and clan affiliation), {% if g.has('captivity') %}be **captured** (imprisoned, faction and Authority retained, title lost) {% endif %}or die — depending on a d20 roll against a flee threshold. See the Rules Guide for full succession mechanics.

{{ g.gains_line('claim_daimyo') }}> **Movement:** {{ g.movement("operates from", "your own clan's capital", True) }}

---

#### `/social claim-shogunate`
**Daimyo only.** Attempt to claim the Shogunate. Requires your clan to have at least {{ g.order('claim_shogunate', 'lead_percent') }}% more provinces and units than the current Shogun, AND higher Authority than the Shogun.

{{ g.gains_line('claim_shogunate') }}> **Movement:** {{ g.movement("operates from", "your own clan's capital") }}

---

### Economic Orders (`/econ`)

#### `/econ tax-province [province]`
Convert a province's tax stockpile into Mon (spendable currency). Only one character per faction can tax a given province per turn. Your primary source of income — use this on provinces with large tax stockpiles.

{% if g.officers('tax_knowledge') %}
> **Titles:** Some give extra Knowledge when taxing: {{ g.officers('tax_knowledge') }}.
{% else %}
> **Tip:** Uncollected tax above the stockpile's cap is lost.
{% endif %}

{{ g.gains_line('tax_province') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

#### `/econ recruit-levies [province] [attach (optional)]`
Convert a province's manpower stockpile into units. The province's buildings decide the unit type. Only one character per clan can recruit in a given province per turn. Check the province first with `/clan province-detail`.

Use the optional **attach** field to add the new units to an existing army in that province instead of creating a new one.

{{ g.gains_line('recruit_levies') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

#### `/econ lead-trade-mission [province] [trade_target]{% if g.has('guns') %} [guns (optional)]{% endif %}`
Conduct a trade mission from a coastal province your clan owns and controls. Pick a **trade target** from autocomplete{% if g.pack.trade_partners %}: a trade partner off the map, or another player's clan{% endif %}.

**Base yield:** {{ economy.trade_income }} Mon and {{ economy.trade_knowledge }} Knowledge, plus what the trade partner adds.{% if g.bonuses('trade_income') %} These add Mon: {{ g.bonuses('trade_income') }}.{% endif %}{% if g.bonuses('trade_knowledge') %} These add Knowledge: {{ g.bonuses('trade_knowledge') }}.{% endif %}

{% if g.pack.trade_partners %}
{{ g.trade_table() }}

{% endif %}
**Trading with a clan:** Your own yield is unchanged. The target clan receives **{{ g.change('lead_trade_mission', 'partner_mon') }} Mon and {{ g.change('lead_trade_mission', 'partner_knowledge') }} Knowledge**, but only if it has a character running `/econ facilitate-foreign-trade` the same turn, so arrange it with them first. The target clan must own a coastal province and must not be at war with you, and your clan can trade with each clan once per turn.

{% if g.guns and g.pack.gun_traders() and g.tech('buy_guns') %}
**Buying guns:** Requires {{ g.req('buy_guns') }} and a partner that sells them. Set the `guns` field to the number you want, at {{ economy.gun_cost }} Mon each.

{% elif g.has('guns') %}
Leave the `guns` field alone: nobody sells guns in this game.

{% endif %}
{% if g.has('supreme') %}
> **Shogunate tribute:** If another clan has the Shogunate, it receives a bonus worth {{ g.order('lead_trade_mission', 'tribute_percent') }}% of the Mon that clans earn from trade. This is new Mon and isn't taken from your earnings.

{% endif %}

{{ g.gains_line('lead_trade_mission') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

#### `/econ facilitate-foreign-trade [province]`
Open your clan's ports to incoming domestic trade partners. This order is a **prerequisite** that allows partner clans trading with you this turn to deliver their bonus.

**What it does:**
- Allows any clan running `/econ lead-trade-mission` targeting your clan to deliver **{{ g.change('lead_trade_mission', 'partner_mon') }} Mon and {{ g.change('lead_trade_mission', 'partner_knowledge') }} Knowledge** to your treasury and knowledge pool.

**What it does NOT do:**
- It does not guarantee anyone will trade with you. You are opening the port; it is up to other clans to route their trade missions your way.

**Province requirement:** Must be a coastal province that your clan both **owns and controls**. Only eligible provinces appear in autocomplete.

**One per clan per turn:** Only one character per clan may facilitate trade in a given turn. If someone already submitted this order, the bot will block a second submission.

> **How to use this effectively:** Coordinate with allied clans. Tell them "I will facilitate this turn, please target me with your trade mission." If they do, you receive {{ g.change('lead_trade_mission', 'partner_mon') }} Mon and {{ g.change('lead_trade_mission', 'partner_knowledge') }} Knowledge at the cost of one character's order. If multiple allied clans are willing to trade with you, one facilitate order covers all of them — a single submission gates all incoming trades for your clan.

{{ g.gains_line('facilitate_foreign_trade') }}> **Movement:** {{ g.movement("stays at", "the selected province") }}

---

#### `/econ oversee-construction [province] [building]`
Build a structure in one of your provinces. Select the province, then the building from autocomplete. Construction costs Mon from your treasury. What you can build depends on the province's type and resource and on your clan's tech; the [Rules Guide](/) lists every building.

> **Full building slots:** If every slot is taken, the bot shows a **dropdown menu** asking which building to replace. The old building is destroyed.

> **Fortress upgrades:** If the province already has a Fortress, choosing it again **upgrades** it one level. Upgrades cost **{{ economy.fortress_points_per_level }} Fortress Points** and no Mon. The highest level is {{ g.pack.fortress_levels | max }}.

{{ g.gains_line('oversee_construction') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

#### `/econ remove-building [province]`
Demolish one building from an owned and controlled province at no Mon cost. Select the province, then choose a building from the dropdown that appears — every building except a Fortress is listed. Only one character per faction may submit this order in a given province per turn.

{{ g.gains_line('remove_building') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

#### `/econ research [province]`
Gain {{ count(economy.research_knowledge, 'Knowledge') | replace('Knowledges', 'Knowledge') }} at a province you own and control. Use it when you need Knowledge but have no coast to trade from.{% if g.bonuses('research_knowledge') %} These add Knowledge: {{ g.bonuses('research_knowledge') }}.{% endif %}{% if g.bonuses('research_income') %} These add Mon: {{ g.bonuses('research_income') }}.{% endif %}

{{ g.gains_line('research') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

{% if g.tech('administrate_province') %}
#### `/econ administrate-province [province] [attach (optional)]`
**Requires {{ g.req('administrate_province') }}.** Collect a province's taxes *and* raise its levies in one order, doing the work of both `/econ tax-province` and `/econ recruit-levies`.

{{ g.gains_line('administrate_province') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

{% endif %}
{% if g.built('laboratory') %}
#### `/econ conduct-experiments [province] [mon]`
**Requires {{ g.building_names('laboratory') }}** in the province. Enter the Mon to spend, in multiples of {{ g.order('conduct_experiments', 'mon_per_knowledge') }}: every {{ g.order('conduct_experiments', 'mon_per_knowledge') }} Mon gives 1 Knowledge.

{{ g.gains_line('conduct_experiments') }}> **Movement:** {{ g.movement("moves to", "the selected province") }}

---

{% endif %}

#### `/econ transfer [target_clan] [amount] [resource_type (optional)]`
Send resources from your clan to another clan. Select the target clan and enter the amount (at least 1).{% if g.guns %} Use the optional **resource_type** field to send guns instead of Mon.{% endif %}


The bot checks your balance when you submit and rejects the order if your clan can't cover it.

> **Resolution:** If the resource balance is insufficient when resolution runs (e.g., another order drained it first), the transfer is cancelled and the resource stays with your clan.

{{ g.gains_line('transfer') }}> **Movement:** Your character does not move.

{% if g.tech('recruit_character') %}
---

#### `/econ recruit-character`
**Requires {{ g.req('recruit_character') }}.** Costs {{ characters.recruit_cost }} Mon{{ g.honorable_price() }}. Recruit a new character, provided your clan is below its character limit. Your character must be at your clan's capital when you submit this order.

If any players are dead, the command asks who should join: **Recruit new NPC**, or **Revive a fallen player** from the list. A revived player rejoins as a member of your clan at your capital, with no title and Authority 0. Their clan role is switched for them. The player does not need to agree. If two clans revive the same player in one turn, the first order resolved wins and the other clan isn't charged.

{{ g.gains_line('recruit_character') }}> **Movement:** {{ g.movement("stays at", "your clan's capital") }}

{% endif %}
{% if g.custom_orders %}
---

### Special Orders (`/special`)

These orders exist only in {{ game }}. If you leave out the province, the order is for the one your character is in.

{% for o in g.custom_orders %}
#### `{{ o.command }}{{ o.options }}`
**{{ o.name }}:** {{ o.description }}

> **Effect:** {{ o.effect }}.
{% if o.cost %}
>
> **Cost:** {{ o.cost }}.
{% endif %}
>
> **Requires:** {{ o.needs }}.
>
> **Movement:** {{ o.movement }}

{% endfor %}
{% endif %}
---

## Section 6: Letters (`/letter`)

Letters allow your character to send written messages to other clans. Letters are staged as "pending" and dispatched at turn resolution — they are not instant. Each clan has a private thread where their letters appear.

### `/letter write [to_clan] [to_player]`
Write a letter to another clan, a specific player, or issue a public world declaration. Provide **either** `to_clan` or `to_player` — not both.

> **Letters are not instant.** The recipient cannot see your letter until after the turn resolves. Don't write a letter expecting a same-turn reply.

- **`to_clan`** — select a clan name (or "World" for a public declaration).
- **`to_player`** — select a character name. The letter is delivered privately to that character's personal thread. Only they can see it.

Fill in the content in the pop-up modal (up to 1900 characters). Once submitted, the letter appears in your clan's private thread (or personal thread for personal letters and Ronin) with **Pending** status and will be dispatched at end of turn.

**World Declarations:** Selecting **"World"** as the recipient sends a public declaration to the main letters channel visible to all players, rather than to a clan's private thread. Use this for proclamations, ultimatums, or announcements you want the entire server to see.

**Dispatch rules at turn resolution:**
- Your clan sends **one letter per turn**: the Daimyo's most recent, or the clan's most recent if the Daimyo wrote none. World declarations count toward this.
{% if g.tech('unlimited_letters') %}
- With {{ g.req('unlimited_letters') }}, **all pending letters** are sent.
{% endif %}
- **Ronin** always send one letter per turn (their most recent).

**Personal letter quota:** Independent from your clan's letter quota. You can send one clan letter and one personal letter in the same turn. The same limits apply to each quota separately.

Letters sent to another clan appear in that clan's private thread showing the sender's character name, title, and faction. World declarations are posted publicly to the letters channel.

**Ronin letters:** Characters with no clan can still write letters. A personal private thread in the letters channel holds their pending and sent letters.

### `/letter re-ping`
Pings you in all of your letter threads and clan channels, so you can find them again.

---

## Section 7: When Orders Resolve

Orders resolve in a fixed sequence at the end of each turn, listed under [Resolution Order](/#resolution-order) in the Rules Guide. In short:

1. Queued executions and diplomacy
2. `/army sally-out`
3. `/social move`, then most other social and economic orders
4. `/army assault-management` and `/army lead-army`
5. {{ g.command_list('claim_daimyo', 'claim_shogunate', 'rally_peasants', 'track_down') }}
6. Battles
7. `/social infiltrate-province`, so that reports show armies as they stand after the battles

{% if g.allows('counterspy') %}
Counterspy resolves in step 3, before any spies do.{% if g.has('captivity') %} The spies it targets still deliver their reports.{% endif %}

{% endif %}

---

## Section 8: Technology Selection

After each turn resolves, the bot checks whether any clan has earned a tech advance it hasn't used. If so, it posts a prompt in that clan's channel showing:

- the clan's current level in each tech tree
- how many choices remain
- one button per tree

Click a tree to advance it by one level. If more choices remain, a new prompt follows at once.

Only the clan's **Daimyo**{% if g.officer_names('choose_tech') %} or **{{ g.officer_names('choose_tech') }}**{% endif %} may choose.

If an old prompt's buttons don't work, the bot has probably restarted since. Ask an admin to run `/tech-check` to post a new one.

---

## Section 9: Reputation

{% if g.has('reputation') %}
Every clan has a **Reputation Score** from −100 to +100. It changes with your actions and passively each turn. Use `/clan reputation` to see your score and tier.

{{ g.tier_table() }}

Your tier affects how well your Samurai fight{% if g.allows('rally_peasants') %}, what you may recruit and how easily Ronin can rebel against you{% else %} and what you may recruit{% endif %}. A clan at peace gets {{ g.rep('peace') }} per turn. See [Reputation](/#section-11-reputation) in the Rules Guide for every effect and every change.
{% else %}
This game doesn't use it.
{% endif %}

---

## Section 10: Tips for New Players

### Basics

**One order per turn.** Each character can do exactly one thing per turn. Think about what matters most before committing. Check your current pending order with `/player status`. Submitting a new order replaces the old one — you can change your mind up until the turn resolves.

**Use autocomplete.** When a command asks for a province name, army name, building, or character name, always select from the dropdown suggestions. Freehand entries that don't match the list will be rejected.

**Only you see your responses.** Every bot response is private to you. Run status commands freely — they don't affect gameplay and no one else can see them.

**If you get an error,** read it carefully — it usually tells you exactly what went wrong (e.g., *"You are not on the roster,"* *"Only the Daimyo may do this,"* *"Another character in your faction is already assigned here..."*). If you're stuck, contact an admin.

**Coordinate with your clan members.** Most orders have a conflict check — two characters from the same clan cannot submit the same order type targeting the same province in the same turn. Coordinate before submitting to avoid wasted actions.

---

### Income and Resources

**Check your province before recruiting.** Buildings decide the unit type. Use `/clan province-detail` before submitting `/econ recruit-levies` so you know what you'll get.

**Tax before it overflows.** Tax and Manpower Stockpiles are capped. If you don't collect them before the cap is hit, the excess is lost permanently. Watch your regen rates and don't let provinces sit untaxed for multiple turns.

{% if g.built('seat') %}
**A Court pays for itself.** Every turn it gives {{ g.seat_income() }}, with no order needed. It also protects the province from bribes{% if g.allows('rally_peasants') %} and Rally Peasants{% endif %}. Building one moves your capital there.

{% endif %}
{% if g.tech('administrate_province') %}
**Administrate Province saves orders.** One character does the work of two. Once your clan has {{ g.req('administrate_province') }}, use it on your richest provinces.
{% endif %}

---

{% if g.has('reputation') %}
### Reputation

{% if g.pack.rep('peace') > 0 %}
**Being at peace is profitable.** Every turn you are not at war gives your clan {{ g.rep('peace') }} Reputation passively. A clan that avoids conflict entirely still slowly climbs the reputation ladder over time.

{% endif %}
{% if g.allows('promote_clan') and g.pack.order('promote_clan', 'reputation') > 0 %}
**Promote Clan builds Reputation directly.** It requires no special buildings, no tech, and no combat — just {{ g.change('promote_clan', 'reputation') }} Reputation per use, announced publicly. If your clan is below Honorable and wants to climb, use it regularly.
{% endif %}

{% if g.pack.rep('execution') < 0 %}
**Executing characters is expensive reputationally.** A public execution means {{ g.rep('execution') }} Reputation, and a failed attempt {{ g.rep('failed_execution') }}. Clans that routinely attempt executions will slide toward Pariah status quickly. Make sure the elimination of a target is worth more than the diplomatic cost.

{% endif %}
{% if g.pack.rep('ally_dishonorable') < 0 %}
**Watch who you ally with.** An ally who falls to Dishonorable means {{ g.rep('ally_dishonorable') }} Reputation per turn just for being allied, and a Pariah one {{ g.rep('ally_pariah') }}. A long-standing friendship can become a liability.

{% endif %}
{% if g.pack.rep('war_on_honorable') < 0 %}
**Declare war carefully.** It costs Reputation to fight an Honorable or Respected clan on the turn you declare war, and more to surprise any clan but a Pariah one. Declaring a turn before you attack avoids both.

{% endif %}
{% if g.pack.rep('peace_streak') > 0 %}
**Staying at peace compounds.** Every {{ year }} turns in a row without a war gives an extra {{ g.rep('peace_streak') }}.

{% endif %}
{% if g.pack.rep('long_alliance') > 0 %}
**Long alliances pay, but only between neighbours.** Once an alliance has stood for a full year ({{ year }} turns) and the two clans share a border, each gets {{ g.rep('long_alliance') }} Reputation per turn from it, plus a one-time {{ g.rep('alliance_milestone') }}. From then on, breaking it means {{ g.rep('break_alliance') }}.

{% endif %}
{% if g.has('supreme') and g.pack.rep('supreme') > 0 %}
**The Shogunate generates passive reputation.** Holding it gives {{ g.rep('supreme') }} Reputation per turn, on top of peace and alliance bonuses.

{% endif %}
{% if g.pack.rep('peace_of_honour') > 0 %}
**Defend to prosper.** When peace is declared after a war of at least {{ count(diplomacy.peace_min_turns, 'turn') }} and {{ count(diplomacy.peace_min_battles, 'battle') }}, both sides get {{ g.rep('peace_of_honour') }} Reputation. If you didn't start the war, you also get {{ g.rep('defenders_honour') }} for Defender's Honour. Fighting back a determined aggressor and then making peace is one of the most reliable ways to gain Reputation quickly.

{% endif %}
---

{% endif %}
### Military

**Armies pin each other.** An army in a hostile (non-allied) province cannot leave unless it's moving to a province your clan controls. Don't let your army get stranded in enemy territory with nowhere to go.

**Coalition retreat is side-wide.** Your side doesn't retreat until {{ percent(combat.rout_share) }} of the *combined* units across all allied armies are casualties — not per army. A battered army standing next to a fresh allied army will not be forced to retreat if the combined losses haven't hit {{ percent(combat.rout_share) }}. Keep allied armies together in contested zones.

**Fortresses save units and buy time.** When you lose a field battle in a province with a Fortress, surviving units fall back into the garrison first. You keep control of the province while the garrison holds.

{% if g.siege_weapons %}
**Siege weapons shorten sieges.** Each one fired lowers the Fortress by {% if g.siege_power %}one or more levels{% else %}one level{% endif %}. At level 0 it is destroyed and the garrison must fight in the open.
{% endif %}

**Assault Management is an order.** `/army assault-management` uses your character's order for the turn.

**Don't let retreating armies get engaged again.** An army that was forced to retreat and is attacked the following turn without having moved or recovered is disbanded entirely. Always move a retreating army to safety or reinforce it with at least {{ (combat.retreat_recovery * 100) | round | int }}% of its unit count before the next battle. Reinforcements count only once. Two retreated armies standing together don't count toward each other's recovery.

---

### Diplomacy and Intelligence

**Alliance actions require mutual submission.** Both clans must submit `/diplo propose-alliance` targeting each other *in the same turn* for an alliance to form. A one-sided submission does nothing.

{% if g.allows('track_down') %}
**Use Track Down before executing.** Before `/clan execute`, send someone on `/social track-down` to see whether the target is about to leave your capital.

{% endif %}
{% if g.allows('infiltrate_province') %}
**Infiltrate with `sabotage: False` for pure intel.** The default sabotage drains the target's stockpiles, which tells them they've been infiltrated. Setting `sabotage: False` delivers the same full province report but leaves no trace — useful when you want to know the state of a province without tipping off the owner.

{% endif %}
{% if g.allows('counterspy') %}
**Counterspy catches one spy at a time.** If you suspect multiple enemies are infiltrating your province, multiple clan members can each run `/social counterspy` independently. Each catches one spy. They don't share the catch — run as many as you expect threats.

{% endif %}
{% if g.pack.rep('break_alliance') < 0 %}
**Breaking an old alliance is costly.** Ending one that has stood for a full year ({{ year }} turns) means {{ g.rep('break_alliance') }} Reputation.

{% endif %}
{% if g.has('reputation') %}
**A declared war costs nothing until someone fights.** The Reputation penalty for war on an Honorable or Respected clan is charged for each battle or capture against that clan on the turn you declare, and not at all if you don't fight that turn.

{% endif %}
**Watch your orders channel after an ally goes to war.** If your ally or pact partner declares (or is declared upon), you may get a "war opportunity" — the right to join them{% if g.has('reputation') %} for free, reputation-wise{% endif %}. Use it {{ g.opportunity() }}, or your bond with them breaks{% if g.rep_or_not('ignore_bond') %} ({{ g.rep('ignore_bond') }} Reputation if it is a year old){% endif %}. Nobody gets pulled into a war without this notice and a turn to respond.

---

### Authority and Power

**Authority is secret but influential.** You don't know your rivals' exact scores, but Authority decides executions, {% if g.has('captivity') %}captures, {% endif %}{% if g.has('supreme') %}Shogunate claims, {% endif %}spying and power struggles.{% if g.allows('promote_self') %} Promote Self ({{ g.change('promote_self', 'authority') }}) is announced publicly.{% endif %}


{% if captivity.leads_army_penalty %}
**A Daimyo leading an army is harder to execute.** The execution threshold drops by {{ captivity.leads_army_penalty }} for a target leading an army, so keeping a key character in command of one is a passive defense against assassination.

{% endif %}
{% if g.allows('rally_peasants') %}
**Ronin need Authority before rallying.** `/social rally-peasants` requires more Authority than the controlling Daimyo has.{% if g.allows('promote_self') %} Spend some turns on `/social promote-self` first.{% endif %}

{% endif %}
---

### Easy-to-Miss Rules

These rules trip up players who haven't read the Rules Guide carefully. They are all working-as-intended.

**Owner and Controller are different.** Every province has an **Owner** (who may tax and recruit there) and a **Controller** (who occupies it). An enemy army that captures a province becomes its Controller, but your clan remains the Owner{% if g.season_with('consolidate') %} until the end of {{ g.season_with('consolidate') }}{% endif %}. This means:
- You cannot tax or recruit in a province an enemy controls, even if you own it.
{% if g.season_with('consolidate') %}
- Recapturing it before {{ g.season_with('consolidate') }} ends keeps it yours.
{% endif %}

Use `/clan holdings` to see which provinces you own.

**Only one character per clan can do the same order in the same province.** One can tax a province while another recruits there, but two cannot both tax it. The bot tells you at once if you try, so divide the work before submitting.

**Letters don't arrive until the turn resolves.** When you write a `/letter`, it sits as "Pending" until end-of-turn resolution. The target clan cannot see it until after all orders are processed. Don't write a letter expecting a reply in the same turn. A letter sent on the same turn a war is declared arrives after the war starts — plan your diplomatic timing accordingly.

**Stockpile caps are permanent losses.** Tax Stockpile and Manpower Stockpile regenerate each turn up to a cap. If a stockpile hits its cap before you collect it, the overflow is lost — it does not carry over. Check your province regeneration rates with `/clan province-detail` and make sure you collect high-regen provinces every turn.

**Resolution order is fixed and public.** See Section 7. Knowing the sequence helps you time {% if g.has('captivity') %}captures, {% endif %}moves and attacks.

{% if g.pack.rep('pillage_per_money') < 0 %}
**Losing Reputation to pillage scales with the loot.** When a non-allied army seizes a province's taxes, the clan that controlled it gets {{ g.rep('pillage_per_money') }} Reputation for each Mon taken. Protect rich provinces, and don't leave large stockpiles in exposed ones.

{% endif %}
---

## Quick Reference — All Commands

### Bug Reports

| Command | Description |
|---|---|
| `/bug-report` | Submit a bug report as a GitHub issue |

### Status & Information *(no order submitted)*

| Command | Description |
|---|---|
| `/player register` | Register or update your roster entry |
| `/player status` | View your full character status |
| `/player clan` | See your clan and invitations; accept, decline, or leave to become Ronin |
| `/time` | View current turn, season, and year |
| `/map` | Show the current province map |
| `/clan treasury` | View your clan's Mon balance |
| `/clan members` | List your clan's characters |
| `/clan holdings` | List your clan's provinces |
| `/clan check-knowledge` | View your clan's knowledge and tech scores |
| `/clan reputation` | View your clan's reputation score and tier |
| `/clan relations` | List your clan's alliances, pacts and wars |
| `/clan diplo-pending` | List the diplomacy actions your clan submitted this turn |
| `/clan province-detail` | View full stats for a specific owned province |
| `/army known-armies` | View your armies and nearby foreign armies |
{% if g.guns %}
| `/army count-guns` | View your clan's gun stockpile |
{% endif %}
| `/army split` | Instantly split units from an army into a new army |
| `/army merge` | Instantly merge two armies in the same province |
| `/army rename` | Instantly rename one of your clan's armies |
| `/army set-levy-mode` | Daimyo only: set whether bonus levies join the largest army or create a new one |
| `/clan mission-status` | Daimyo only: see which clan members have submitted a mission |

### Clan Management and Diplomacy

| Command | Description |
|---|---|
| `/clan execute` | Panel: queue, update or cancel executions of own clan members{% if g.has('captivity') %}, your prisoners{% endif %} or foreigners at your capital (resolves end-of-turn) |
| `/clan capture` | Panel: immediately attempt to imprison own clan members (anywhere) or foreigners at your capital |
| `/clan titles` | See who holds your clan's titles; the Daimyo can grant, revoke or abdicate |
| `/clan invite` | Invite players at your capital (Ronin or members of other clans) to join; invitations last until the next resolve |
| `/clan prisoners` | List your prisoners and members held elsewhere; Daimyo can release, transfer, guard or execute; other members can secretly help one of your prisoners escape |
| `/player escape` | Prisoners: try to escape (per resolve captured: {{ captivity.escape_per_turn }}% + 1% per {{ captivity.escape_authority_step }} Authority, max {{ captivity.escape_max }}%, once per year) |
| `/clan clear-orders` | Clear every clan member's pending order this turn (once per turn, with confirmation) |
| `/diplo declare-war` | Declare war on another clan (queued for resolution){% if g.has('reputation') %}; rep penalty scales with actual battles/captures against that target that turn{% endif %}; direct allies/pact partners get a free opt-in war opportunity instead of being forced in |
| `/diplo declare-peace` | Propose peace; both clans must submit{% if g.has('reputation') %}; {{ g.rep('peace_of_honour') }} rep each if war ≥{{ diplomacy.peace_min_turns }} turns & ≥{{ diplomacy.peace_min_battles }} battles ({{ g.rep('defenders_honour') }} additional for non-initiating side){% endif %} |
| `/diplo propose-alliance` | Propose a mutual alliance (both clans must submit) |
| `/diplo break-alliance` | Unilaterally break or downgrade an alliance{% if g.has('reputation') %}; {{ g.rep('break_alliance') }} rep if {{ year }}+ turns old{% endif %} |
| `/diplo propose-defensive-pact` | Propose a defensive pact (both clans must submit) |
| `/diplo transfer-province` | Transfer a controlled (not owned) province to another clan |
| `/diplo cancel` | Cancel a pending diplo action submitted this turn |

### Letters

| Command | Description |
|---|---|
| `/letter write` | Write a letter to another clan or issue a public world declaration (dispatched at turn end) |
| `/letter re-ping` | Ping yourself in all your letter threads and clan channels |

### Army Orders

| Command | Description |
|---|---|
| `/army sally-out` | Order a besieged garrison to form a field army (garrison empties; no-retreat flag set) |
| `/army lead-army` | Move an army |
| `/army assault-management` | Assault a besieged Fortress{% if g.siege_weapons %} or fire siege weapons at it{% endif %} |
| `/army hire-samurai` | Recruit 1–{{ g.order('hire_samurai', 'max_units') }} Samurai ({{ g.cost(g.pack.elites) }} Mon each) |
| `/army rally-samurai` | Shogunate only: recruit 1–{{ g.order('rally_samurai', 'max_units') }} Samurai ({{ g.cost(g.pack.elites, supreme=True) }} Mon each) |
{% if g.siege_weapons %}
| `/army produce-siege-weapons` | Requires {{ g.building_names('siege_works') }}: produce one Siege Weapons unit ({{ g.cost(g.pack.siege_units) }} Mon) |
{% endif %}
{% if g.guns %}
| `/army firearm-drill` | Convert levies to Firearm Levies using guns |
{% endif %}
{% if g.tech('bribe_army') %}
| `/army bribe-hostile-army` | Requires {{ g.req('bribe_army') }}: bribe the hostile armies in a province |
{% endif %}

### Social Orders

| Command | Description |
|---|---|
| `/social move` | Move your character to {% if g.order('travel', 'range') %}a province in range{% else %}any province{% endif %} |
| `/social establish-relations` | Open a diplomatic channel with another clan |
| `/social slander-opponent` | Change a character's Authority by {{ g.change('slander_opponent', 'target_authority') }} ({{ g.change('slander_opponent', 'target_authority_ronin') }} if ronin){% if g.gains('slander_opponent') %}; {{ g.gains('slander_opponent') }} for you{% endif %} |
| `/social bestow-praises` | Change a character's Authority by {{ g.change('bestow_praises', 'target_authority') }} ({{ g.change('bestow_praises', 'target_authority_ronin') }} if ronin) |
| `/social promote-self` | Change your own Authority by {{ g.change('promote_self', 'authority') }} ({{ g.change('promote_self', 'authority_ronin') }} if ronin) |
| `/social promote-clan` | {{ g.gains('promote_clan') or 'No change' }}; announced publicly |
| `/social infamize-clan` | {{ g.gains('infamize_clan') or 'No change' }}; announced publicly |
| `/social infiltrate-province` | Gather intel; optionally drain target province stockpiles (sabotage: True/False); risk {% if g.has('captivity') %}capture/{% endif %}death |
| `/social counterspy` | Catch one enemy spy running Infiltrate Province in your controlled territory |
| `/social track-down` | Reveal a character's location, mission, and end-of-turn destination |
| `/social rally-peasants` | Ronin only, once per game: found a new clan at your current location |
| `/social claim-daimyo` | Attempt to become your clan's Daimyo |
| `/social claim-shogunate` | Daimyo only: attempt to claim the Shogunate |

### Economic Orders

| Command | Description |
|---|---|
| `/econ tax-province` | Convert tax stockpile to Mon |
| `/econ recruit-levies` | Convert manpower stockpile to units |
| `/econ lead-trade-mission` | Trade from a coastal province with a trade partner or another clan |
| `/econ facilitate-foreign-trade` | Let clans trading with you deliver their bonus{{ g.also('facilitate_foreign_trade') }} |
| `/econ oversee-construction` | Build or upgrade a building |
| `/econ remove-building` | Demolish a building other than a Fortress (free) |
| `/econ research` | Gain Knowledge{{ g.also('research') }} |
{% if g.tech('administrate_province') %}
| `/econ administrate-province` | Requires {{ g.req('administrate_province') }}: tax and recruit in one order{{ g.also('administrate_province') }} |
{% endif %}
{% if g.built('laboratory') %}
| `/econ conduct-experiments` | Requires {{ g.building_names('laboratory') }}: convert Mon to Knowledge ({{ g.order('conduct_experiments', 'mon_per_knowledge') }}:1) |
{% endif %}
| `/econ transfer` | Send Mon{% if g.guns %} or guns{% endif %} to another clan |
{% if g.tech('recruit_character') %}
| `/econ recruit-character` | Requires {{ g.req('recruit_character') }}: recruit a character for {{ characters.recruit_cost }} Mon{{ g.honorable_price() }} |
{% endif %}

{% if g.custom_orders %}
### Special Orders

| Command | Description |
|---|---|
{% for o in g.custom_orders %}
| `{{ o.command }}` | {{ o.effect }}{% if o.cost %}; costs {{ o.cost }}{% endif %} |
{% endfor %}

{% endif %}
{% if g.idle_commands() %}
### Not Used in This Game

Discord lists these commands, but nothing in {{ game }} makes them work:

{% for command in g.idle_commands() %}
- `{{ command }}`
{% endfor %}
{% endif %}

---

## Section 11: Bug Reports

### `/bug-report [description]`

Submit a bug report directly from Discord. Describe the issue in the `description` field and the bot will file a GitHub issue automatically, including your Discord name and the time of submission. You'll receive a link to the created issue in the bot's response.

---

## Section 12: Admin Commands

These commands only work for game administrators.

| Command | Description |
|---|---|
| `/state lock` | Lock or unlock the game. While locked, player commands are blocked. The setting survives bot restarts |
| `/state recalculate` | Recompute derived province stats, for example after editing data by hand |
| `/resolve` | Resolve the turn, then post tech prompts to clans that earned an advance |
| `/resolve-finish` | Finish a `/resolve` that stopped partway through its last steps |
| `/dry-resolve` | Post a read-only report of queued orders, simulated battles and projected changes to the `#dry-run` channel |
| `/tech-check` | Post tech prompts again, for example after a restart |
| `/refresh-colos` | Re-sync colocation channels with where players are |
| `/admin set-deadline` | Set the turn deadline. The game locks when it is reached |
| `/admin auto-res` | Turn automatic resolution after the deadline on or off |
| `/admin relations` | Inspect any clan's diplomatic relations |
| `/admin clear-orders` | Clear every order a clan has set this turn |
| `/admin backup` | Back up a database hosted on Railway |
