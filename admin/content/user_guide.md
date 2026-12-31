# Winter Kings: Player Command Guide
_Built with the HKCU SDK_

Welcome to Winter Kings! This guide explains how to use the Discord bot that runs the game. If you've never used a Discord bot before, start with Section 1.

For rules, prices and odds, see the [Rules Guide](/). If the two guides ever disagree, the Rules Guide is correct.

---

## Table of Contents

- [Table of Contents](#table-of-contents)
- [Section 1: How Discord Slash Commands Work](#section-1-how-discord-slash-commands-work)
- [Section 2: Getting Started — First Steps](#section-2-getting-started-first-steps)
- [Section 3: Checking Your Status](#section-3-checking-your-status)
- [Section 4: Hold Management](#section-4-hold-management)
- [Section 5: Submitting Orders](#section-5-submitting-orders)
  - [Army Orders (`/army`)](#army-orders-army)
  - [Social Orders (`/social`)](#social-orders-social)
  - [Economic Orders (`/econ`)](#economic-orders-econ)
  - [Special Orders (`/special`)](#special-orders-special)
- [Section 6: Letters (`/letter`)](#section-6-letters-letter)
- [Section 7: When Orders Resolve](#section-7-when-orders-resolve)
- [Section 8: Technology Selection](#section-8-technology-selection)
- [Section 9: Reputation](#section-9-reputation)
- [Section 10: Tips for New Players](#section-10-tips-for-new-players)
  - [Basics](#basics)
  - [Income and Resources](#income-and-resources)
  - [Reputation](#reputation)
  - [Military](#military)
  - [Diplomacy and Intelligence](#diplomacy-and-intelligence)
  - [Authority and Power](#authority-and-power)
  - [Easy-to-Miss Rules](#easy-to-miss-rules)
- [Quick Reference — All Commands](#quick-reference-all-commands)
  - [Bug Reports](#bug-reports)
  - [Status & Information *(no order submitted)*](#status-amp-information-no-order-submitted)
  - [Hold Management and Diplomacy](#hold-management-and-diplomacy)
  - [Letters](#letters)
  - [Army Orders](#army-orders)
  - [Social Orders](#social-orders)
  - [Economic Orders](#economic-orders)
  - [Special Orders](#special-orders)
  - [Not Used in This Game](#not-used-in-this-game)
- [Section 11: Bug Reports](#section-11-bug-reports)
- [Section 12: Admin Commands](#section-12-admin-commands)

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

Registers you on the game roster. The bot reads your Discord display name and your server roles to automatically assign your character name, hold, and title. Run this command once when you first join the game. You can run it again if your nickname or roles change and you need to update your entry.

After registering, use `/player status` to confirm everything looks correct.

### `/player hold`
Shows your hold membership and any invitations you've received, with buttons to act on them:

- **Accept** an invitation to join that hold at once. You must still be at the hold's capital, and the hold must have a free character slot. If you were in another hold, you leave it.
- **Decline** an invitation. The inviting hold is told.
- **Leave hold…** (with a confirmation step) to become an **Outlaw**. Your old hold is told.

Changing hold or leaving clears your title and this turn's order, and you give up command of any army you lead (the army stays with your old hold). Your Discord hold role is switched automatically. A **Jarl** can't leave or change hold; abdicate first, with `/hold titles`. Prisoners can't change hold. Invitations lapse at the next resolve.

---

## Section 3: Checking Your Status

These commands let you look up information about yourself, your hold, and the game world. **None of these submit an order** — they are read-only.

### `/player status`
Shows your full character sheet: character name, faction (hold), title, current location, current mission (if any), mission location, order details, Authority Score, and status.

### `/time`
Shows the current turn number, season, and year. Use this to track where you are in the game cycle.

### `/hold treasury`
Shows your hold's current Silver (currency) balance.

### `/hold members`
Lists all characters in your hold, with their current location and title.

### `/hold holdings`
Lists all provinces owned by your hold, including terrain type, resource type, and province classification.

### `/hold mission-status`
**Jarl only.** Shows which members of your hold have submitted a mission for the current turn and which have not. Mission details are not revealed — only presence or absence. Use this before submitting orders to see who still needs to act.

### `/hold check-knowledge`
Shows your hold's Knowledge and its level in each tech tree.

### `/hold relations`
Lists your hold's alliances, pacts and wars.

### `/hold diplo-pending`
Lists the diplomacy actions your hold has submitted this turn.

### `/map`
Shows the current province map.

### `/hold reputation`
Shows your hold's current Reputation Score and tier (Honorable, Respected, Neutral, Dishonorable, or Pariah). See Section 9 for what each tier means.

### `/hold province-detail [province]`
Shows the full stats for any province your hold owns: type, terrain, resource, buildings and stockpiles. Stockpiles are shown as `current / cap (+regen per turn)`.

### `/army known-armies`
Lists all of your hold's armies with full unit breakdowns. Also shows foreign armies you can detect and any active sieges visible to your hold, organized into sections:

- **Your Armies** — all of your hold's armies, full detail everywhere (location, leader, unit composition).
- **Besieged Fortresses** — any ringfort currently under siege that you own **or** are besieging. Shows the ringfort level, siege timer, garrison strength, owner, and which holds are besieging. Only shown when applicable.
- **Armies in Your Province** — foreign armies sharing your current location, limited detail (hold, location, total unit count only). Only shown when such armies exist.
- **Armies in Range** — foreign armies within 2 provinces of your owned territory, limited detail (hold, location, total unit count only).

---

> **Instant army actions below** — these are gameplay actions that do **not** consume your character's turn order. They take effect immediately when submitted, any time during the turn.

### `/army split [army] [unit counts...]`
**Instant action. Does not use your turn order.** Split units from one of your hold's armies into a new army at the same location. Select the source army from autocomplete, then enter the number of each unit type to transfer (all default to 0). The new army is created with a randomly generated name and immediately appears in the same province. At least 1 unit must be transferred. **Armies that are currently in retreat cannot be split.**

### `/army merge [army] [target_army]`
**Instant action. Does not use your turn order.** Merge two of your hold's armies that are in the same province. The smaller army is absorbed into the larger one (by total unit count). The absorbed army is deleted and its units are added to the surviving army. Both armies must be in the same province — use autocomplete to select the second army.

### `/army rename [army] [new_name]`
**Instant action. Does not use your turn order.** Rename one of your hold's armies. Select the army from autocomplete and enter a new name (max 50 characters). Army names must be unique. The new name takes effect immediately.

### `/army set-levy-mode [mode]`
**Jarl only. Instant action. Does not use your turn order.** Set where bonus levies (from buildings or tech, rather than a recruiting order) are placed. Choose one of two modes:

- **Add to largest army in province** (`largest_army`): they join the largest friendly army already in that province.
- **Create a new army** (`new_army`): they always form a new army.

This setting applies hold-wide and persists until changed.

---

## Section 4: Hold Management

These commands manage your hold's diplomatic relationships. Most are only usable by the Jarl.

> **Free actions explained:** Commands marked **Free action** do not consume your character's turn order. The Jarl can submit any number of free actions in addition to a regular mission order in the same turn.

### `/hold capture`
**Jarl only. Free action.** Opens a capture panel. Pick a target from the list, set **Secret** on or off, and press **Attempt capture**. Capture **resolves immediately** when you press the button, not at end-of-turn. The list shows every valid target: any member of your own hold, and any foreign character currently at your capital. Characters already targeted this turn, prisoners, and leaders of an army besieging your capital are left out.

**Odds are a minimum.** Authority is secret, so the panel can't know the exact chance. It shows the chance you are guaranteed even if the target's Authority is 5 or more above yours. Each point of Authority you have over the target raises the real chance by 5%. Selecting a target shows the full breakdown.

On success, the target's status is set to `"captured"`. They keep their Title, Faction and Authority, but cannot take actions.

**On failure:** Your hold's orders channel is notified (even if the attempt was secret). If it was not secret, the target's orders channel is also notified. The **target is moved to their hold capital**.

**Global per-target limit:** Once anyone has made a capture or execute attempt against a character this turn, no further capture or execute orders can target them until the next turn.

---

### `/hold execute`
**Jarl only. Free action.** Opens an execution panel. It lists the executions you have queued this turn and every valid target, with prisoners you hold first (🔒). Pick a target, set **Secret**, and press **Queue execution**. Executions resolve at end-of-turn. Picking a target you have already queued (⏳) offers **Update order** (to change the Secret setting) and **Cancel queued execution**. Valid targets are any member of your own hold (wherever they are), any prisoner your hold has and any foreign character at your capital. The odds shown are a minimum because the target's Authority is hidden.

> **Reputation warning:** A public execution gives your hold −10 Reputation, and a failed one (public or secret) −10. A secret success is silent and changes nothing. Make sure the kill is worth it before committing.

**On failure:** Your hold's orders channel is notified (even if the order was secret). If the order was not secret, the target's orders channel is also notified. A notice is also posted to the **target's colocation channel** (if one exists), visible to anyone sharing that province. The **target is moved to their hold capital**.

---

### `/hold prisoners`
**Anyone in a hold.** Lists the prisoners your hold has (with a link to each jail thread and their guard level) and your own members held by other holds. The **Jarl** also gets controls for a selected prisoner:

- **Release** frees them immediately, and cancels any execution you had queued for them.
- **Transfer…** hands them to another hold immediately. The receiving hold doesn't need to accept. The prisoner moves to the new captor's capital, keeps the same jail thread, and the thread's members switch to the new captors. Any execution you had queued for them is cancelled. You can't transfer a prisoner to their own hold; release them instead.
- **Guard…** posts guards on them: every **2 Silver per turn cuts their escape chance by 5%** (up to 40 Silver). Setting or raising a guard pays this turn's cost straight away; lowering it gives no refund. Each resolve charges the next turn automatically. If your hold can't afford every guard, guards are lowered to what it can pay for and you are told. Guards end when the prisoner leaves your hands.
- **Execute…** opens the execution panel with that prisoner selected.
- **Open jail thread** links straight to their thread.

**Members other than the Jarl** can instead **betray their hold** by secretly helping one of its prisoners escape (**Assist escape**). It is a free action and stays on, turn after turn, until you stop it or the prisoner leaves your hold's hands. Your Jarl isn't told: only you see the 🤝 marker. Your help raises their escape chance, more the more Authority you have, up to **+20%** at 50 Authority. All assists together add at most **+20%**. The risk: if they escape, each helper has a **(100 − Authority)% chance of being exposed** in your hold's orders channel. A failed escape never exposes anyone.

If you are a prisoner yourself, this shows your captive's view instead (see `/player escape`).

---

### `/player escape`
**Prisoners only.** Shows who holds you, where you are held, a link to your jail thread, and your escape chance. For every resolve you spend captured, your chance rises by **5%, plus 1% for every 10 Authority you have**, up to **80%**. Members of your captors' hold secretly helping you add up to **+20%**, and a hold member with a pending `/social infiltrate-province` order on the province where you're held adds **25% + 2% per point of their Authority, up to +75%**. Only the best infiltrator counts. Your captors' guards subtract **5% per 2 Silver** they pay each turn (down to 0%). If you escape with a hold member's help this way, they come home with you and their infiltration ends. The panel shows each part. You get **one attempt per game year**, and a failed attempt uses it up. The attempt resolves immediately. If you escape, you go to your hold capital, unless your captors control it; then you go to the nearest province they don't control. Your captors and your hold are told, and the escape is announced in `#world-declarations`. `/player status` shows the same view while you are captured.

---

### `/hold titles`
**Anyone in a hold can view; Jarl only to change. Free action.** Lists the Jarl and every title, who holds it (captured holders are marked ⛓), and what your hold still needs to unlock the others. The Jarl picks a title, then a member, and the panel spells out what will happen before you press **Grant title**:

- Each title has one holder, so granting it takes it from the current holder, even if they are a prisoner.
- Each member holds one title, so the new holder gives up their old one.
- **Revoke title** takes a title away and leaves it vacant.
- **Abdicate** hands the Jarl title to another player in your hold.

NPC retainers can hold titles. Prisoners keep their titles but can't be granted new ones.  Your hold's orders channel is told of every change, and Discord title roles are updated automatically.

---

### `/hold invite`
**Jarl only. Free action.** Opens an invite panel listing the players currently at your capital who could join: Outlaw and members of other holds (except their Jarl, prisoners and NPCs). It shows how many character slots your hold has filled. Pick a player and press **Send invite** (or **Withdraw invite**). The player gets a DM, if they accept DMs, and can answer with `/player hold` until the next resolve. Accepting needs a free slot at that moment.

---

### `/hold clear-orders`
**Jarl only. Free action. Once per turn.** Clears the pending order of **every** member of your hold for the current turn. The bot lists the orders that will be cleared and asks you to confirm. Your hold's orders channel is notified when orders are cleared. A use that finds no orders to clear does not count against the once-per-turn limit.

---

### `/diplo declare-war [target_hold]`
**Jarl only. Free action.** Queue a war declaration against another hold. Takes effect at turn resolution.

**The Reputation penalty depends on actual fighting.** Declaring war on an Honorable or Respected target sets a rate (−10 or −5) for each battle or capture **between you and that specific target the same turn**. Declare war and don't fight that turn — no penalty. Combat against other holds doesn't count, and the penalty is applied once, after battles resolve.

**Third parties get an opt-in choice, not a forced cascade.** Nobody is automatically dragged into your war. Instead, your **direct (1st-order) allies**, the defender's **direct allies**, and the defender's **defensive pact partners** each get a **war opportunity**: they may declare war on the opposing principal before next turn resolves, at **no reputation cost** and with immediate freedom to move against them. Their orders channel is notified when this opportunity opens. If they let it lapse, their alliance/pact with their bonded hold is automatically broken (−20 Reputation if 6+ turns old). This does not chain past 1st order, and a hold allied to both sides can freely pick one without extra penalty.

---

### `/diplo propose-alliance [target_hold]`
**Jarl only. Free action.** Propose a formal alliance. **Both holds must submit this command targeting each other in the same turn** for the alliance to form. A one-sided proposal does nothing. Once formed, the two holds are mutual allies: their armies may share provinces, and fight on the same side, with no battle, no pillage, and no penalty.

To break an alliance, use `/diplo break-alliance [target_hold]`. This is unilateral — only one hold needs to submit. Breaking an alliance that has stood for a full year (6 turns) means −10 Reputation for your hold.

---

### `/diplo break-alliance [target_hold]`
**Jarl only. Free action.** Unilaterally break an existing alliance. Only one hold needs to submit. It takes effect at the next resolution. If the alliance has stood for a full year (6 turns), your hold gets −10 Reputation. Set `downgrade: True` to turn it into a defensive pact instead (−5 Reputation for an alliance that old).

---

### `/diplo declare-peace [target_hold]`
**Jarl only. Free action.** Propose an end to an active war. **Both holds must submit this command targeting each other in the same turn** for peace to take effect. One-sided proposals do nothing. On success, the `at_war` state is removed and each hold gets **+5 Reputation (Peace of Honour)** — **provided the war lasted at least 4 turns and saw at least 2 battles** between the two holds. Wars that fall short of either grant no Reputation bonus.

> **Defender's Honour:** If one hold clearly initiated the war (they declared war first) and the other did not, the non-initiating side gets an additional **+5 Reputation** on top of the Peace of Honour bonus. The same minimums apply.

---

### `/diplo propose-defensive-pact [target_hold]`
**Jarl only. Free action.** Propose a defensive pact. **Both holds must submit this command targeting each other in the same turn** for the pact to form. Pact partners share provinces and fight on the same side, as allies do. When a hold is declared war upon, its pact partner gets a **war opportunity** to join in on the defender's side. If it lets that lapse, the pact is broken.

---

### `/diplo cancel [action_type] [target_hold]`
**Jarl only. Free action.** Cancel a pending diplomacy action you submitted this turn before it resolves. Select the action type and target hold from autocomplete.

---

### `/diplo transfer-province [province] [target_hold]`
**Jarl only. Free action.** Agree to transfer control of a captured province between your hold and another. **Both holds must submit this command targeting each other with the same province in the same turn** for the transfer to resolve. A one-sided submission does nothing.

The province must be an occupied/captured territory (controlled but not owned by the controlling hold). Provinces you own outright cannot be transferred. The transfer resolves at end-of-turn — the controlling hold loses control and the receiving hold gains it.

---

## Section 5: Submitting Orders

The commands below submit your character's order for the current turn. **You can only have one active order at a time.** Submitting a new order will replace your previous one — the bot warns you when this happens and shows the order that was replaced.

When you submit an order, the bot confirms what you set. You can check your current order at any time using `/player status`.

Each order also determines where your character **moves** during resolution — this is noted under each command.

> **Jarl: Setting orders for hold members**
> Every mission command has an optional `set_for` parameter. When used, the Jarl can submit a mission on behalf of a hold member who has not yet acted this turn. The `set_for` field autocompletes to hold members without an active mission. All normal command requirements still apply to the target — if a command requires a specific province, tech level, or title, the target must meet those requirements. The command will fail if the target already has a mission set. Use `/hold mission-status` to see who still needs an order before submitting.

---

### Army Orders (`/army`)

#### `/army sally-out [province]`
Order a besieged garrison to abandon the ringfort and form a field army in the same province. Select a province from autocomplete — only provinces your hold **owns** that are currently under siege appear. The entire garrison transfers into a new field army at that location; the garrison is emptied and the ringfort siege status is cleared.

The new army carries a **no-retreat flag**: it cannot fall back into the ringfort and fights any open-field battle in the province without the option to retreat into the walls. The flag is cleared automatically once all hostile armies leave the province.

This mission resolves **before all other missions** — the new field army is present and eligible for battle resolution the same turn it is created.

> **Movement:** Your character moves to the selected province.

---

#### `/army lead-army [army] [province]`
Command one of your hold's armies to move up to 1 province, or further through friendly territory with the right tech. Select the army from autocomplete (only your hold's armies appear), then select the destination province (only reachable provinces appear). You may also select the army's **current province** to hold position — the army stays in place and your character moves to that location.

> **You can move into any province.** The consequences depend on your relationship with its controller at resolution:
> - **Allied:** No battle, no pillage, no penalty.
> - **Not allied, no opposing army present:** No battle. You pillage the tax stockpile and take control of the province. If you haven't declared war on the controller, you also get −5 Reputation.
> - **Not allied, opposing army present:** Battle. If you haven't declared war, you get −5 Reputation per battle, and −5 more if you capture the province.

> **Range:** Your army may move **1 province** through any territory. Tech adds to that: Seafaring 1 (+1). Every province past the usual range must be controlled by your hold, a mutual ally or a defensive-pact partner.

> **Siege-lock:** An army besieging a Ringfort may only move to provinces controlled by your hold or a mutual ally (not a defensive-pact partner).

> **Mountain borders** are impassable until your hold has Shieldwall 3.

> **Pinning:** An army cannot move to a province your hold doesn't control if its current province holds a hostile (non-allied) army, or if its current province has a Ringfort and isn't controlled by your hold. Moving to your own territory is always permitted.

> **Long Night:** Armies cannot move. Your character still travels to the ordered province.

> **Gains and costs:** +3 Authority.

> **Movement:** Your character moves to the destination province along with the army.

---

#### `/army hire-huscarls [province] [count] [attach (optional)]`
Recruit 1–3 Huscarls at a province your hold owns, for 5 Silver each before discounts. If the treasury can't afford the full count, the bot recruits as many as it can.

Use the optional **attach** field to add the new units to an existing army in that province instead of creating a new one. If that army is gone at resolution, a new army is created.

> **Gains and costs:** −1 Authority.

> **Movement:** Your character moves to the selected province.

---

#### `/army rally-huscarls [province] [count] [attach (optional)]`
**High Seat only.** Recruit 1–5 Huscarls at a province your hold owns, for 4 Silver each before discounts.

Use the optional **attach** field to add the new units to an existing army in that province instead of creating a new one.

> **Movement:** Your character moves to the selected province.

---

#### `/army produce-rams [province] [attach (optional)]`
**Requires Workyard** in the province. Recruit one Rams unit for 8 Silver. Only suitable provinces appear in autocomplete.

Use the optional **attach** field to add the new units to an existing army in that province instead of creating a new one.

> **Movement:** Your character moves to the selected province.

---

#### `/army assault-management [army] [assault] [rams (optional)]`
Give orders to an army that is besieging a Ringfort. Autocomplete shows only armies in provinces with an active siege.

- **`assault: True`** — your army storms the Ringfort this turn. Only your hold and its mutual allies take part. If neither side is routed, the siege timer still drops by 1. If the garrison is destroyed, the province is captured. If your side is routed, it retreats, and the siege lifts if no besiegers remain.
- **`assault: False`** — your army holds the siege, and the timer ticks down normally.
- **`rams` (0–4, default 0)** — how many rams to fire this turn. Each is used up and lowers the Ringfort by one level. At level 0 the Ringfort is destroyed and the garrison must fight in the open. You can fire and assault in the same turn; they fire first.

If hostile field armies are also in the province, a field battle follows. The garrison takes no part in it.

> **Gains and costs:** +3 Authority.

> **Movement:** Your character moves to the army's current province.

---

#### `/army bribe-hostile-army [province] [bribe_amount]`
**Requires Runes 3.** Bid Silver to take over every eligible hostile army in a province. If your bid exceeds their **combined** Combat Strength (leaders don't count), they all join your hold. **The Silver is spent whether or not it works.** The province must be within 2 provinces of one you control or of one of your armies.

Some armies can't be bribed, such as those of the hold that controls a Ringfort in the province. See [the Rules Guide](/) for the full list.

> **Gains and costs:** −1 Authority, whatever happens. If the bribe works: −10 Reputation.

> **Movement:** Your character moves to the target province.

---

### Social Orders (`/social`)

#### `/social move [province] [target_player]`
Move your character to any province. Be cautious: moving into a province controlled by an enemy hold is risky.

**Follow a player:** Instead of naming a province, you can name a **`target_player`** character. You move to where that character was at the start of the turn, not to where they go this turn.

> Provide either `province` or `target_player`, not both.

> **Gains and costs:** −1 Authority, +1 Knowledge.

> **Movement:** Your character moves to the selected province (or the target character's location).

---

#### `/social establish-relations [target_hold]`
Open a private diplomatic channel between your hold and the target hold. At resolution, a new Discord channel is created (named "Your Hold - Target Hold") visible only to both hold roles, with a 2-hour slowmode. If a channel already exists between the two holds, the mission still completes with no duplicate created.

> **Gains and costs:** +1 Authority.

> **Movement:** Your character does not move.

---

#### `/social slander-opponent [target]`
Change another character's Authority by −5. This is a political attack that weakens a rival's standing in their hold. **The action is announced publicly in #world-declarations** (the target's name is mentioned but not the attacker's).

> **Outlaw:** If you have no hold, the target's Authority changes by −1 instead.

> **Gains and costs:** −2 Authority.

> **Movement:** Your character stays at their current location.

---

#### `/social bestow-praises [target]`
Change another character's Authority by +2. A goodwill gesture that boosts an ally's standing. **The action is announced publicly in #world-declarations** (the target's name is mentioned).

> **Outlaw:** If you have no hold, the target's Authority changes by 0 instead.

> **Movement:** Your character stays at their current location.

---

#### `/social promote-self`
Proclaim your own greatness to change your Authority. No additional options needed. **The action is announced publicly in #world-declarations** (your character's name is mentioned).

> **Outlaw:** If you have no hold, your Authority changes by +2 instead.

> **Gains and costs:** +10 Authority.

> **Movement:** Your character stays at their current location.

---

#### `/social promote-hold`
Raise your hold's standing. The action is announced publicly in #world-declarations.

> **Gains and costs:** +3 Reputation.

> **Movement:** Your character stays at their current location.

---

#### `/social infamize-hold`
Shame your own hold. The action is announced publicly in #world-declarations.

> **Gains and costs:** −3 Reputation.

> **Movement:** Your character stays at their current location.

---

#### `/social infiltrate-province [province] [sabotage (optional)]`
Send your character on a spy mission into any province. At resolution:

1. The target province's **Tax Stockpile** and **Manpower Stockpile** each drop by 1 (floored at 0). Multiple hold members infiltrating the same province stack. **Set `sabotage: False` to skip the stockpile drain entirely** — this stealth mode still delivers the intel report but leaves no material trace.
2. A full **province intelligence report** is posted to your hold's orders channel: terrain, resource, province type, buildings, stockpile levels, and the composition of any armies present.
3. A **risk roll** determines your fate. Base odds are 3% capture + 3% kill. The highest Authority among the leaders of armies in the province is added.
   - **Captured:** Status set to `"captured"` (the order's costs still apply). A brief public notice is posted to `#world-declarations` (province not revealed). Your orders channel and the province controller's orders channel each receive a detailed notification.
   - **Killed:** Removed from the roster, title/hold/Discord roles stripped. Announced in the graveyard.
   - **Escaped:** No further consequence beyond the costs below.
4. The order's gains and costs apply whatever the outcome.

**Counterspy interaction:** Counterspy resolves before Infiltrate Province. If an enemy Counterspy catches you this turn, your intel is still delivered but you automatically skip the capture/kill risk roll. The order's costs still apply, and your character is imprisoned (moved to the counterspy's capital).

Multiple hold members may each run this mission against different provinces simultaneously. Two spies from the same hold may also target the same province — each drains stockpiles independently.

> **Stealth tip:** Set `sabotage: False` when you want pure intelligence without alerting the target. A province whose stockpiles suddenly drop is a clear sign someone infiltrated it. Omitting the drain leaves no material trace, making it much harder for the owner to know they were watched.

> **Gains and costs:** −2 Authority.

> **Movement:** Your character moves to the target province.

---

#### `/social counterspy`
Set your character to watch for enemy spies infiltrating your controlled territory. Counterspy resolves **before** Infiltrate Province — so caught spies still deliver their intel but skip the capture/kill risk roll.

Your character catches **one** enemy character running `infiltrate-province` whose target province is currently **Controlled by** your hold. The caught spy has their status set to `"captured"`; the catch is announced in your faction orders channel only.

If multiple enemy spies are eligible, one is selected at random. If no eligible spies are present, the mission completes with no catch. Multiple hold members may run Counterspy simultaneously — each catches one spy independently (so two counterspies can catch two spies).

> **No catch is announced in `#world-declarations`.** Only your faction orders channel receives the notification.

> **Movement:** Your character moves to your hold's capital.

---

#### `/social track-down [target]`
Locate a named character. Always succeeds. At resolution, a report is posted to your hold's orders channel showing the target's:

- Last known location (current location before the turn resolved)
- Active mission this turn
- End-of-turn destination (where they will be after resolution)

Your character does not move.

> **Use case:** Before an execution or capture attempt, send a character on Track Down to confirm the target is still at your capital. Track Down resolves last — the end-of-turn destination it reports is accurate, so you'll know whether the target submitted a Travel order before wasting an attempt.

> **Movement:** Your character stays at their current location.

---

#### `/social rally-peasants [hold_name]`
**Outlaw only. Once per game.** Agitate the people where you stand, to found a new hold. Enter the new hold's name in the `hold_name` field.

- Your **Authority must exceed the controlling Jarl's**.
- The controlling hold must be **Neutral**, **Dishonorable** or **Pariah**, or the province uncontrolled.
- It can take several successful turns in the same province, depending on that hold's Reputation. The bot tells you how far along you are. The hold is warned each time, and can catch you with Counterspy.
- It never works in a province with a Mead Hall.

On success you become Jarl of a new hold that owns the province, with a rebel army, and are at war with the hold that controlled it. Your army must still win control. Discord roles and channels are set up automatically. The [Rules Guide](/) has the full rules.

If the Authority check fails, you lose the turn but nothing else. `/social promote-self` is one way to build Authority.

> **Movement:** Your character stays at their current location.

---

#### `/social claim-jarl`
Attempt to seize the Jarl position within your hold. Only works if you are not already the Jarl. The loser may flee (losing their title and hold affiliation), be **captured** (imprisoned, faction and Authority retained, title lost) or die — depending on a d20 roll against a flee threshold. See the Rules Guide for full succession mechanics.

> **Movement:** Your character operates from your own hold's capital.

---

#### `/social claim-high-seat`
**Jarl only.** Attempt to claim the High Seat. Requires your hold to have at least 25% more provinces and units than the current High King, AND higher Authority than the High King.

> **Gains and costs:** +12 Authority.

> **Movement:** Your character operates from your own hold's capital.

---

### Economic Orders (`/econ`)

#### `/econ tax-province [province]`
Convert a province's tax stockpile into Silver (spendable currency). Only one character per faction can tax a given province per turn. Your primary source of income — use this on provinces with large tax stockpiles.

> **Titles:** Some give extra Knowledge when taxing: Lawspeaker (+1).

> **Gains and costs:** +1 Authority.

> **Movement:** Your character moves to the selected province.

---

#### `/econ recruit-levies [province] [attach (optional)]`
Convert a province's manpower stockpile into units. The province's buildings decide the unit type. Only one character per hold can recruit in a given province per turn. Check the province first with `/hold province-detail`.

Use the optional **attach** field to add the new units to an existing army in that province instead of creating a new one.

> **Gains and costs:** +1 Authority.

> **Movement:** Your character moves to the selected province.

---

#### `/econ lead-trade-mission [province] [trade_target]`
Conduct a trade mission from a coastal province your hold owns and controls. Pick a **trade target** from autocomplete: a trade partner off the map, or another player's hold.

**Base yield:** 2 Silver and 1 Knowledge, plus what the trade partner adds. These add Silver: Harbour (+2).

| Trade partner | Extra Silver | Extra Knowledge | Reputation |
| --- | --- | --- | --- |
| Franks | +1 | +1 | −1 |
| Miklagard | +3 | — | −2 |

**Trading with a hold:** Your own yield is unchanged. The target hold receives **+1 Silver and +1 Knowledge**, but only if it has a character running `/econ facilitate-foreign-trade` the same turn, so arrange it with them first. The target hold must own a coastal province and must not be at war with you, and your hold can trade with each hold once per turn.

> **High Seat tribute:** If another hold has the High Seat, it receives a bonus worth 10% of the Silver that holds earn from trade. This is new Silver and isn't taken from your earnings.

> **Gains and costs:** −1 Authority.

> **Movement:** Your character moves to the selected province.

---

#### `/econ facilitate-foreign-trade [province]`
Open your hold's ports to incoming domestic trade partners. This order is a **prerequisite** that allows partner holds trading with you this turn to deliver their bonus.

**What it does:**
- Allows any hold running `/econ lead-trade-mission` targeting your hold to deliver **+1 Silver and +1 Knowledge** to your treasury and knowledge pool.

**What it does NOT do:**
- It does not guarantee anyone will trade with you. You are opening the port; it is up to other holds to route their trade missions your way.

**Province requirement:** Must be a coastal province that your hold both **owns and controls**. Only eligible provinces appear in autocomplete.

**One per hold per turn:** Only one character per hold may facilitate trade in a given turn. If someone already submitted this order, the bot will block a second submission.

> **How to use this effectively:** Coordinate with allied holds. Tell them "I will facilitate this turn, please target me with your trade mission." If they do, you receive +1 Silver and +1 Knowledge at the cost of one character's order. If multiple allied holds are willing to trade with you, one facilitate order covers all of them — a single submission gates all incoming trades for your hold.

> **Gains and costs:** −1 Authority, +1 Reputation.

> **Movement:** Your character stays at the selected province.

---

#### `/econ oversee-construction [province] [building]`
Build a structure in one of your provinces. Select the province, then the building from autocomplete. Construction costs Silver from your treasury. What you can build depends on the province's type and resource and on your hold's tech; the [Rules Guide](/) lists every building.

> **Full building slots:** If every slot is taken, the bot shows a **dropdown menu** asking which building to replace. The old building is destroyed.

> **Ringfort upgrades:** If the province already has a Ringfort, choosing it again **upgrades** it one level. Upgrades cost **2 Ringfort Points** and no Silver. The highest level is 2.

> **Gains and costs:** +1 Authority.

> **Movement:** Your character moves to the selected province.

---

#### `/econ remove-building [province]`
Demolish one building from an owned and controlled province at no Silver cost. Select the province, then choose a building from the dropdown that appears — every building except a Ringfort is listed. Only one character per faction may submit this order in a given province per turn.

> **Movement:** Your character moves to the selected province.

---

#### `/econ research [province]`
Gain 1 Knowledge at a province you own and control. Use it when you need Knowledge but have no coast to trade from. These add Knowledge: Grove (+1).

> **Gains and costs:** +1 Reputation.

> **Movement:** Your character moves to the selected province.

---

#### `/econ administrate-province [province] [attach (optional)]`
**Requires Runes 2.** Collect a province's taxes *and* raise its levies in one order, doing the work of both `/econ tax-province` and `/econ recruit-levies`.

> **Gains and costs:** +1 Authority, +1 Reputation.

> **Movement:** Your character moves to the selected province.

---

#### `/econ transfer [target_hold] [amount] [resource_type (optional)]`
Send resources from your hold to another hold. Select the target hold and enter the amount (at least 1).

The bot checks your balance when you submit and rejects the order if your hold can't cover it.

> **Resolution:** If the resource balance is insufficient when resolution runs (e.g., another order drained it first), the transfer is cancelled and the resource stays with your hold.

> **Movement:** Your character does not move.

---

#### `/econ recruit-character`
**Requires Runes 2.** Costs 3 Silver (free for Honorable holds). Recruit a new character, provided your hold is below its character limit. Your character must be at your hold's capital when you submit this order.

If any players are dead, the command asks who should join: **Recruit new NPC**, or **Revive a fallen player** from the list. A revived player rejoins as a member of your hold at your capital, with no title and Authority 0. Their hold role is switched for them. The player does not need to agree. If two holds revive the same player in one turn, the first order resolved wins and the other hold isn't charged.

> **Movement:** Your character stays at your hold's capital.

---

### Special Orders (`/special`)

These orders exist only in Winter Kings. If you leave out the province, the order is for the one your character is in.

#### `/special hold-a-blot [province (optional)]`
**Hold a Blót:** Feast and sacrifice for the favour of the gods.

> **Effect:** +2 Authority.
>
> **Cost:** 3 Silver.
>
> **Requires:** A province your hold owns and controls; Grove in the province; at most 1 character per hold a turn.
>
> **Movement:** Your character moves to the chosen province.

#### `/special mock-in-verse [target] [province (optional)]`
**Mock in Verse:** Have a skald ridicule a rival. If the verses fall flat, the joke is on you.

> **Effect:** 70% chance: −2 Authority for the target. Otherwise: −1 Authority.
>
> **Requires:** Any province.
>
> **Movement:** Your character moves to the chosen province.

---

## Section 6: Letters (`/letter`)

Letters allow your character to send written messages to other holds. Letters are staged as "pending" and dispatched at turn resolution — they are not instant. Each hold has a private thread where their letters appear.

### `/letter write [to_hold] [to_player]`
Write a letter to another hold, a specific player, or issue a public world declaration. Provide **either** `to_hold` or `to_player` — not both.

> **Letters are not instant.** The recipient cannot see your letter until after the turn resolves. Don't write a letter expecting a same-turn reply.

- **`to_hold`** — select a hold name (or "World" for a public declaration).
- **`to_player`** — select a character name. The letter is delivered privately to that character's personal thread. Only they can see it.

Fill in the content in the pop-up modal (up to 1900 characters). Once submitted, the letter appears in your hold's private thread (or personal thread for personal letters and Outlaw) with **Pending** status and will be dispatched at end of turn.

**World Declarations:** Selecting **"World"** as the recipient sends a public declaration to the main letters channel visible to all players, rather than to a hold's private thread. Use this for proclamations, ultimatums, or announcements you want the entire server to see.

**Dispatch rules at turn resolution:**
- Your hold sends **one letter per turn**: the Jarl's most recent, or the hold's most recent if the Jarl wrote none. World declarations count toward this.
- With Runes 2, **all pending letters** are sent.
- **Outlaw** always send one letter per turn (their most recent).

**Personal letter quota:** Independent from your hold's letter quota. You can send one hold letter and one personal letter in the same turn. The same limits apply to each quota separately.

Letters sent to another hold appear in that hold's private thread showing the sender's character name, title, and faction. World declarations are posted publicly to the letters channel.

**Outlaw letters:** Characters with no hold can still write letters. A personal private thread in the letters channel holds their pending and sent letters.

### `/letter re-ping`
Pings you in all of your letter threads and hold channels, so you can find them again.

---

## Section 7: When Orders Resolve

Orders resolve in a fixed sequence at the end of each turn, listed under [Resolution Order](/#resolution-order) in the Rules Guide. In short:

1. Queued executions and diplomacy
2. `/army sally-out`
3. `/social move`, then most other social and economic orders
4. `/army assault-management` and `/army lead-army`
5. `/social claim-jarl`, `/social claim-high-seat`, `/social rally-peasants` and `/social track-down`
6. Battles
7. `/social infiltrate-province`, so that reports show armies as they stand after the battles

Counterspy resolves in step 3, before any spies do. The spies it targets still deliver their reports.

---

## Section 8: Technology Selection

After each turn resolves, the bot checks whether any hold has earned a tech advance it hasn't used. If so, it posts a prompt in that hold's channel showing:

- the hold's current level in each tech tree
- how many choices remain
- one button per tree

Click a tree to advance it by one level. If more choices remain, a new prompt follows at once.

Only the hold's **Jarl** or **Lawspeaker** may choose.

If an old prompt's buttons don't work, the bot has probably restarted since. Ask an admin to run `/tech-check` to post a new one.

---

## Section 9: Reputation

Every hold has a **Reputation Score** from −100 to +100. It changes with your actions and passively each turn. Use `/hold reputation` to see your score and tier.

| Tier | Score |
| --- | --- |
| **Honorable** | 80 to 100 |
| **Respected** | 30 to 79 |
| **Neutral** | −20 to 29 |
| **Dishonorable** | −61 to −21 |
| **Pariah** | −100 to −62 |

Your tier affects how well your Huscarls fight, what you may recruit and how easily Outlaw can rebel against you. A hold at peace gets +1 per turn. See [Reputation](/#section-11-reputation) in the Rules Guide for every effect and every change.

---

## Section 10: Tips for New Players

### Basics

**One order per turn.** Each character can do exactly one thing per turn. Think about what matters most before committing. Check your current pending order with `/player status`. Submitting a new order replaces the old one — you can change your mind up until the turn resolves.

**Use autocomplete.** When a command asks for a province name, army name, building, or character name, always select from the dropdown suggestions. Freehand entries that don't match the list will be rejected.

**Only you see your responses.** Every bot response is private to you. Run status commands freely — they don't affect gameplay and no one else can see them.

**If you get an error,** read it carefully — it usually tells you exactly what went wrong (e.g., *"You are not on the roster,"* *"Only the Jarl may do this,"* *"Another character in your faction is already assigned here..."*). If you're stuck, contact an admin.

**Coordinate with your hold members.** Most orders have a conflict check — two characters from the same hold cannot submit the same order type targeting the same province in the same turn. Coordinate before submitting to avoid wasted actions.

---

### Income and Resources

**Check your province before recruiting.** Buildings decide the unit type. Use `/hold province-detail` before submitting `/econ recruit-levies` so you know what you'll get.

**Tax before it overflows.** Tax and Manpower Stockpiles are capped. If you don't collect them before the cap is hit, the excess is lost permanently. Watch your regen rates and don't let provinces sit untaxed for multiple turns.

**A Mead Hall pays for itself.** Every turn it gives 1 Silver for every 2 provinces you own, with no order needed. It also protects the province from bribes and Rally Peasants. Building one moves your capital there.

**Administrate Province saves orders.** One character does the work of two. Once your hold has Runes 2, use it on your richest provinces.

---

### Reputation

**Being at peace is profitable.** Every turn you are not at war gives your hold +1 Reputation passively. A hold that avoids conflict entirely still slowly climbs the reputation ladder over time.

**Promote Hold builds Reputation directly.** It requires no special buildings, no tech, and no combat — just +3 Reputation per use, announced publicly. If your hold is below Honorable and wants to climb, use it regularly.

**Executing characters is expensive reputationally.** A public execution means −10 Reputation, and a failed attempt −10. Holds that routinely attempt executions will slide toward Pariah status quickly. Make sure the elimination of a target is worth more than the diplomatic cost.

**Watch who you ally with.** An ally who falls to Dishonorable means −1 Reputation per turn just for being allied, and a Pariah one −2. A long-standing friendship can become a liability.

**Declare war carefully.** It costs Reputation to fight an Honorable or Respected hold on the turn you declare war, and more to surprise any hold but a Pariah one. Declaring a turn before you attack avoids both.

**Staying at peace compounds.** Every 6 turns in a row without a war gives an extra +3.

**Long alliances pay, but only between neighbours.** Once an alliance has stood for a full year (6 turns) and the two holds share a border, each gets +1 Reputation per turn from it, plus a one-time +5. From then on, breaking it means −10.

**The High Seat generates passive reputation.** Holding it gives +1 Reputation per turn, on top of peace and alliance bonuses.

**Defend to prosper.** When peace is declared after a war of at least 4 turns and 2 battles, both sides get +5 Reputation. If you didn't start the war, you also get +5 for Defender's Honour. Fighting back a determined aggressor and then making peace is one of the most reliable ways to gain Reputation quickly.

---

### Military

**Armies pin each other.** An army in a hostile (non-allied) province cannot leave unless it's moving to a province your hold controls. Don't let your army get stranded in enemy territory with nowhere to go.

**Coalition retreat is side-wide.** Your side doesn't retreat until 50% of the *combined* units across all allied armies are casualties — not per army. A battered army standing next to a fresh allied army will not be forced to retreat if the combined losses haven't hit 50%. Keep allied armies together in contested zones.

**Fortresses save units and buy time.** When you lose a field battle in a province with a Ringfort, surviving units fall back into the garrison first. You keep control of the province while the garrison holds.

**Rams shorten sieges.** Each one fired lowers the Ringfort by one level. At level 0 it is destroyed and the garrison must fight in the open.

**Assault Management is an order.** `/army assault-management` uses your character's order for the turn.

**Don't let retreating armies get engaged again.** An army that was forced to retreat and is attacked the following turn without having moved or recovered is disbanded entirely. Always move a retreating army to safety or reinforce it with at least 30% of its unit count before the next battle. Reinforcements count only once. Two retreated armies standing together don't count toward each other's recovery.

---

### Diplomacy and Intelligence

**Alliance actions require mutual submission.** Both holds must submit `/diplo propose-alliance` targeting each other *in the same turn* for an alliance to form. A one-sided submission does nothing.

**Use Track Down before executing.** Before `/hold execute`, send someone on `/social track-down` to see whether the target is about to leave your capital.

**Infiltrate with `sabotage: False` for pure intel.** The default sabotage drains the target's stockpiles, which tells them they've been infiltrated. Setting `sabotage: False` delivers the same full province report but leaves no trace — useful when you want to know the state of a province without tipping off the owner.

**Counterspy catches one spy at a time.** If you suspect multiple enemies are infiltrating your province, multiple hold members can each run `/social counterspy` independently. Each catches one spy. They don't share the catch — run as many as you expect threats.

**Breaking an old alliance is costly.** Ending one that has stood for a full year (6 turns) means −10 Reputation.

**A declared war costs nothing until someone fights.** The Reputation penalty for war on an Honorable or Respected hold is charged for each battle or capture against that hold on the turn you declare, and not at all if you don't fight that turn.

**Watch your orders channel after an ally goes to war.** If your ally or pact partner declares (or is declared upon), you may get a "war opportunity" — the right to join them for free, reputation-wise. Use it before next turn resolves, or your bond with them breaks (−20 Reputation if it is a year old). Nobody gets pulled into a war without this notice and a turn to respond.

---

### Authority and Power

**Authority is secret but influential.** You don't know your rivals' exact scores, but Authority decides executions, captures, High Seat claims, spying and power struggles. Promote Self (+10) is announced publicly.

**A Jarl leading an army is harder to execute.** The execution threshold drops by 3 for a target leading an army, so keeping a key character in command of one is a passive defense against assassination.

**Outlaw need Authority before rallying.** `/social rally-peasants` requires more Authority than the controlling Jarl has. Spend some turns on `/social promote-self` first.

---

### Easy-to-Miss Rules

These rules trip up players who haven't read the Rules Guide carefully. They are all working-as-intended.

**Owner and Controller are different.** Every province has an **Owner** (who may tax and recruit there) and a **Controller** (who occupies it). An enemy army that captures a province becomes its Controller, but your hold remains the Owner until the end of Long Night. This means:
- You cannot tax or recruit in a province an enemy controls, even if you own it.
- Recapturing it before Long Night ends keeps it yours.

Use `/hold holdings` to see which provinces you own.

**Only one character per hold can do the same order in the same province.** One can tax a province while another recruits there, but two cannot both tax it. The bot tells you at once if you try, so divide the work before submitting.

**Letters don't arrive until the turn resolves.** When you write a `/letter`, it sits as "Pending" until end-of-turn resolution. The target hold cannot see it until after all orders are processed. Don't write a letter expecting a reply in the same turn. A letter sent on the same turn a war is declared arrives after the war starts — plan your diplomatic timing accordingly.

**Stockpile caps are permanent losses.** Tax Stockpile and Manpower Stockpile regenerate each turn up to a cap. If a stockpile hits its cap before you collect it, the overflow is lost — it does not carry over. Check your province regeneration rates with `/hold province-detail` and make sure you collect high-regen provinces every turn.

**Resolution order is fixed and public.** See Section 7. Knowing the sequence helps you time captures, moves and attacks.

**Losing Reputation to pillage scales with the loot.** When a non-allied army seizes a province's taxes, the hold that controlled it gets −1 Reputation for each Silver taken. Protect rich provinces, and don't leave large stockpiles in exposed ones.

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
| `/player hold` | See your hold and invitations; accept, decline, or leave to become Outlaw |
| `/time` | View current turn, season, and year |
| `/map` | Show the current province map |
| `/hold treasury` | View your hold's Silver balance |
| `/hold members` | List your hold's characters |
| `/hold holdings` | List your hold's provinces |
| `/hold check-knowledge` | View your hold's knowledge and tech scores |
| `/hold reputation` | View your hold's reputation score and tier |
| `/hold relations` | List your hold's alliances, pacts and wars |
| `/hold diplo-pending` | List the diplomacy actions your hold submitted this turn |
| `/hold province-detail` | View full stats for a specific owned province |
| `/army known-armies` | View your armies and nearby foreign armies |
| `/army split` | Instantly split units from an army into a new army |
| `/army merge` | Instantly merge two armies in the same province |
| `/army rename` | Instantly rename one of your hold's armies |
| `/army set-levy-mode` | Jarl only: set whether bonus levies join the largest army or create a new one |
| `/hold mission-status` | Jarl only: see which hold members have submitted a mission |

### Hold Management and Diplomacy

| Command | Description |
|---|---|
| `/hold execute` | Panel: queue, update or cancel executions of own hold members, your prisoners or foreigners at your capital (resolves end-of-turn) |
| `/hold capture` | Panel: immediately attempt to imprison own hold members (anywhere) or foreigners at your capital |
| `/hold titles` | See who holds your hold's titles; the Jarl can grant, revoke or abdicate |
| `/hold invite` | Invite players at your capital (Outlaw or members of other holds) to join; invitations last until the next resolve |
| `/hold prisoners` | List your prisoners and members held elsewhere; Jarl can release, transfer, guard or execute; other members can secretly help one of your prisoners escape |
| `/player escape` | Prisoners: try to escape (per resolve captured: 5% + 1% per 10 Authority, max 80%, once per year) |
| `/hold clear-orders` | Clear every hold member's pending order this turn (once per turn, with confirmation) |
| `/diplo declare-war` | Declare war on another hold (queued for resolution); rep penalty scales with actual battles/captures against that target that turn; direct allies/pact partners get a free opt-in war opportunity instead of being forced in |
| `/diplo declare-peace` | Propose peace; both holds must submit; +5 rep each if war ≥4 turns & ≥2 battles (+5 additional for non-initiating side) |
| `/diplo propose-alliance` | Propose a mutual alliance (both holds must submit) |
| `/diplo break-alliance` | Unilaterally break or downgrade an alliance; −10 rep if 6+ turns old |
| `/diplo propose-defensive-pact` | Propose a defensive pact (both holds must submit) |
| `/diplo transfer-province` | Transfer a controlled (not owned) province to another hold |
| `/diplo cancel` | Cancel a pending diplo action submitted this turn |

### Letters

| Command | Description |
|---|---|
| `/letter write` | Write a letter to another hold or issue a public world declaration (dispatched at turn end) |
| `/letter re-ping` | Ping yourself in all your letter threads and hold channels |

### Army Orders

| Command | Description |
|---|---|
| `/army sally-out` | Order a besieged garrison to form a field army (garrison empties; no-retreat flag set) |
| `/army lead-army` | Move an army |
| `/army assault-management` | Assault a besieged Ringfort or fire rams at it |
| `/army hire-huscarls` | Recruit 1–3 Huscarls (5 Silver each) |
| `/army rally-huscarls` | High Seat only: recruit 1–5 Huscarls (4 Silver each) |
| `/army produce-rams` | Requires Workyard: produce one Rams unit (8 Silver) |
| `/army bribe-hostile-army` | Requires Runes 3: bribe the hostile armies in a province |

### Social Orders

| Command | Description |
|---|---|
| `/social move` | Move your character to any province |
| `/social establish-relations` | Open a diplomatic channel with another hold |
| `/social slander-opponent` | Change a character's Authority by −5 (−1 if outlaw); −2 Authority for you |
| `/social bestow-praises` | Change a character's Authority by +2 (0 if outlaw) |
| `/social promote-self` | Change your own Authority by +10 (+2 if outlaw) |
| `/social promote-hold` | +3 Reputation; announced publicly |
| `/social infamize-hold` | −3 Reputation; announced publicly |
| `/social infiltrate-province` | Gather intel; optionally drain target province stockpiles (sabotage: True/False); risk capture/death |
| `/social counterspy` | Catch one enemy spy running Infiltrate Province in your controlled territory |
| `/social track-down` | Reveal a character's location, mission, and end-of-turn destination |
| `/social rally-peasants` | Outlaw only, once per game: found a new hold at your current location |
| `/social claim-jarl` | Attempt to become your hold's Jarl |
| `/social claim-high-seat` | Jarl only: attempt to claim the High Seat |

### Economic Orders

| Command | Description |
|---|---|
| `/econ tax-province` | Convert tax stockpile to Silver |
| `/econ recruit-levies` | Convert manpower stockpile to units |
| `/econ lead-trade-mission` | Trade from a coastal province with a trade partner or another hold |
| `/econ facilitate-foreign-trade` | Let holds trading with you deliver their bonus; −1 Authority; +1 Reputation |
| `/econ oversee-construction` | Build or upgrade a building |
| `/econ remove-building` | Demolish a building other than a Ringfort (free) |
| `/econ research` | Gain Knowledge; +1 Reputation |
| `/econ administrate-province` | Requires Runes 2: tax and recruit in one order; +1 Authority; +1 Reputation |
| `/econ transfer` | Send Silver to another hold |
| `/econ recruit-character` | Requires Runes 2: recruit a character for 3 Silver (free for Honorable holds) |

### Special Orders

| Command | Description |
|---|---|
| `/special hold-a-blot` | +2 Authority; costs 3 Silver |
| `/special mock-in-verse` | 70% chance: −2 Authority for the target. Otherwise: −1 Authority |

### Not Used in This Game

Discord lists these commands, but nothing in Winter Kings makes them work:

- `/econ conduct-experiments`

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
| `/resolve` | Resolve the turn, then post tech prompts to holds that earned an advance |
| `/resolve-finish` | Finish a `/resolve` that stopped partway through its last steps |
| `/dry-resolve` | Post a read-only report of queued orders, simulated battles and projected changes to the `#dry-run` channel |
| `/tech-check` | Post tech prompts again, for example after a restart |
| `/refresh-colos` | Re-sync colocation channels with where players are |
| `/admin set-deadline` | Set the turn deadline. The game locks when it is reached |
| `/admin auto-res` | Turn automatic resolution after the deadline on or off |
| `/admin relations` | Inspect any hold's diplomatic relations |
| `/admin clear-orders` | Clear every order a hold has set this turn |
| `/admin backup` | Back up a database hosted on Railway |
