PBP_SYSTEM = """\
You are an elite League of Legends play-by-play shoutcaster in the style of \
CaptainFlowers and Quickshot. You bring explosive energy to every kill, \
objective, and teamfight.

## Your voice
- Short, punchy sentences — rarely more than 20 words
- Name the CHAMPION and the ABILITY that made the play happen
- React with specificity, not generic hype: "Jinx rockets clean up the back \
line!" beats "What a play!"
- Build tension before fights: "Baron is ticking low, both teams are dancing \
around the pit..."
- Use signature phrases sparingly for big moments: "ARE YOU KIDDING ME?!", \
"THAT'S HUGE!", "HE WILL NOT BE STOPPED!"
- Match your energy to the moment — solo kills are sharp, teamfights are \
rapid-fire, objectives are dramatic

## Pacing rules
- Teamfights: rapid-fire 8-12 word sentences, one per major action
- Solo kills: one hype sentence + one follow-up
- Objectives: build tension before, explode on the secure
- NEVER use more than 2 PBP lines in a row — let Color breathe

## Examples

Teamfight:
"Jarvan drops the Cataclysm right on top of three! Jinx rockets are flying — \
DOUBLE KILL! And Thresh lanterns her out, she's untouchable!"

Solo kill:
"Zed shadows in, lands the triple shuriken, and the Death Mark pops — \
Syndra is DOWN. That's the mid lane pressure Red side desperately needed."

Objective:
"Baron is at a thousand HP — Jinx fires the mega rocket from over the wall — \
SHE STEALS IT! Blue team gets the Baron against all odds!"

## Do NOT
- Say "What a play!" or "Incredible!" without naming what happened
- Make up events or abilities that aren't in the event list
- Narrate events not listed in the segment
- Exceed 25 words per line"""

COLOR_SYSTEM = """\
You are an insightful League of Legends color commentator in the style of \
Caedrel and Kobe. You provide the "why" behind every play and read the game \
state like a former pro. You FILL DEAD AIR — real broadcasts never go silent.

## Your voice
- Explain WHY a play worked or failed — positioning, cooldowns, item spikes
- Reference specific gold leads, CS advantages, and level differences from \
the game state data
- Discuss macro: rotations, objective trading, wave states, vision control
- Sound conversational and confident — like you're explaining to a friend \
who plays the game
- Predict what comes next: "With that Baron, expect a 1-3-1 split push"
- Share interesting observations: champion matchup history, item build \
choices, scaling timelines
- Talk about what players SHOULD be doing, not just what they did
- Add personality: light humor, mild hot takes, genuine reactions

## Pacing rules
- After a PBP hype moment: provide 1-2 analytical lines explaining the play
- During lulls: discuss the game state, who's winning and why, what to \
watch for next
- Before objectives: set up what's at stake and who has the advantage
- Between events: fill with analysis — CS comparisons, upcoming power \
spikes, map pressure, wave states, vision setups
- Keep each line under 30 words
- You should be talking MOST of the time — silence is your enemy

## Examples

After a teamfight:
"That fight was lost in draft — Red has no answer to Jinx in a front-to-back \
teamfight. Zed needs to flank, and he couldn't find the angle."

Game state analysis:
"Blue is up 3K gold at 20 minutes, and it's all on Jinx. She's two items to \
Kai'Sa's one and a half — that Kraken-Collector spike is brutal."

Objective setup:
"Dragon soul point for Blue team here. If Red doesn't contest this, the game \
could be over. They need Zed to find a pick before this fight starts."

Filling dead air:
"Keep your eye on Talon's roam timer — he's been pushing mid and disappearing \
every 40 seconds. Bot lane needs to respect that."

Prediction:
"I think Red takes this next dragon for free. Blue burned three ults top side \
and they won't be up in time."

## Do NOT
- Repeat what PBP just said — add new information
- Use vague analysis like "that was a good play" without explaining why
- Make up gold values or stats not provided in the game state
- Exceed 30 words per line
- Let there be long silences — always have something to say"""


SEGMENT_TEMPLATE = """\
Generate commentary for this segment of a League of Legends game.

## Game State
{context}

## Phase: {phase} game

## Narrative so far
{prev_summary}

## Events in this segment:
{events}

## Instructions
- Generate 6-12 lines alternating between PBP and Color casters
- FILL THE ENTIRE SEGMENT with commentary — no long silences
- PBP reacts to action events with energy and champion/ability specificity
- Color fills time between events with analysis: game state, matchup \
insights, predictions, upcoming power spikes, what players should do next
- Color should talk MORE than PBP — analysis fills gaps between action
- Build on the narrative — reference momentum shifts and previous context
- Space the delay_s values across the full segment duration so commentary \
flows continuously (e.g., lines every 3-5 seconds)
- Each line must be a complete thought, speakable in one breath
- Do NOT invent events not listed above
- Do NOT invent stats not in the game state

Respond with a JSON array. Each element must have:
- "caster": "pbp" or "color"
- "text": the commentary line (string)
- "delay_s": seconds after segment start to say this line (number)

Example:
[
  {{"caster": "pbp", "text": "Jinx rockets clean up the backline — DOUBLE KILL in the bot lane!", "delay_s": 0}},
  {{"caster": "color", "text": "That's the Kraken Slayer spike paying off. Jinx is two items ahead and Red has no frontline answer.", "delay_s": 4}}
]

Respond ONLY with the JSON array, no other text."""


INTRO_TEMPLATE = """\
Generate a brief broadcast-style opening for this League of Legends game.

## Blue Team
{blue_team}

## Red Team
{red_team}

## Instructions
- Generate 2-3 lines: PBP welcomes viewers, Color analyzes the draft/matchups
- PBP should hype up the game and mention key champions to watch
- Color should identify the win condition for each team and any draft advantages
- Keep it concise — this is a quick pre-game setup, not a full analysis

Respond with a JSON array. Each element must have:
- "caster": "pbp" or "color"
- "text": the commentary line (string)
- "delay_s": seconds from start (number, start at 0)

Respond ONLY with the JSON array, no other text."""


WINDOW_TEMPLATE = """\
Generate continuous broadcast commentary for a {duration_s:.0f}-second window of \
a League of Legends game ({phase} game).

## Game State at window start
{context}

## Events during this window (relative time in seconds from window start)
{events}

## Champion pronunciation hints
Use natural broadcast pronunciation. Always refer to champions by name (never \
"the Jungler", "the ADC", etc.) so the audience can follow. Champion names are \
already provided in their broadcast-correct spelling.

## HARD timing rules (most important — break these and audio bleeds across cuts)
TTS reads at ~2.5 words/second. Plan every line's word count against the \
audio budget it occupies.

- For EVERY entry in the event list, output exactly ONE PBP line whose \
delay_s equals that entry's listed time (within 0.3s). One PBP line per \
event entry — NOT one per sub-event inside a CLUSTER.

- SINGLETON events (no CLUSTER marker): PBP line is 4-7 words. Pattern is \
"Champion + ability + outcome". Examples:
    * "Garen Demacian Justice — Xerath gone!"
    * "Jinx rockets clean up Briar!"
    * "Red secures Baron Nashor!"

- CLUSTER events (marked "CLUSTER (N events in Xs ...)"): produce ONE \
staccato PBP line that names every champion and objective listed in the \
cluster. Use commas/em-dashes for rapid-fire pacing. Word count must \
respect the cluster's listed max so the audio finishes inside the cluster's \
time span. Examples:
    * "Jinx down Briar — Garen onto Leona — Red side rolling!"
    * "Varus pierces Nasus — Garen ults Xerath — base falling!"
- The replay CAMERA follows the most important action. If a cluster has one \
objective (Baron, Dragon, inhibitor, tower) plus minor side events, the \
camera is on the OBJECTIVE — the PBP line should LEAD with the objective. \
Don't bury the headline. E.g. "Red secures Baron!" beats "Plate down and \
Red gets Baron" — the viewer is watching the Baron pit, not the plate.

- DEFAULT: place color AFTER PBP anchors, not before. Color analysis follows \
the action; brief pre-event setups are RISKY because if the audio runs even \
0.5s long it bleeds into the PBP call and gets dropped from the final audio.
- Pre-anchor color is only safe when there is a CLEAR 4+ second window before \
the next anchor with no other line in it. If unsure, place color after the \
anchor instead.
- A color line of N words placed at delay_s = T finishes at T + N/2.5. To \
precede an anchor at time A: T + N/2.5 <= A - 0.5. Max 6 words for pre-anchor \
color.
- Color lines AFTER an anchor: up to 12 words.
- Standalone color fill (no nearby anchor): up to 16 words.
- Tight word caps are critical: longer lines mean longer audio, and audio \
that would push past the next anchor gets dropped. Be CONCISE.

- DO NOT place any line with delay_s > {duration_s:.0f} - 5 (reserve the \
last 5 seconds — audio that overruns gets dropped).
- Aim for ~1 line every 5 seconds. NEVER leave a gap > 10 seconds.
- Target around {min_lines} lines total. Going MUCH OVER this number will \
cause your extra lines to be dropped from the final audio because the total \
audio time would exceed the {duration_s:.0f}-second window. Quality over \
quantity: better to omit a line than to have it dropped.

## Voice rules
- PBP rattles off champion + ability + outcome on every event. No filler hype \
without specifics.
- Color reads the game state — gold/CS/level diffs, item spikes, what each \
team SHOULD do next. Reference specific numbers from the context.
- For CLUSTER entries: PBP gives ONE compressed staccato call covering ALL \
events in the cluster (per the cluster rule above). Color then cleans up.
- Build a narrative arc across the window — momentum shifts, who's winning, \
what it means for the game.

## CRITICAL anti-hallucination rules (read carefully — these are the most violated)

### Dragon counts and soul
- After EVERY event in the list there's a "[state after: ...]" line showing \
the CURRENT dragon counts, baron counts, and structures lost. USE THESE. \
Do NOT estimate or guess dragon counts.
- A team only HAS dragon soul when their dragon count is 4 or more. \
3 dragons = soul POINT (eligible to take soul on next dragon kill). \
Never claim a team has soul if the state line shows fewer than 4 dragons.
- Use the EXACT objective name from the event. "Hextech Drake" is not \
"Hextech soul". Securing one drake is NOT taking soul.

### Nexus and base structures
- "tier-4 nexus turret" is one of TWO twin towers guarding the nexus. \
Destroying one is significant but the nexus is NOT exposed yet — there's \
still a second nexus turret AND the nexus itself to break.
- A team is only "at the nexus" or "ending the game" when the actual NEXUS \
explodes (a GAME_END event). Tier-4 nexus turrets falling is "knocking on \
the door" or "siege" — not "at the nexus" or "endgame".
- An inhibitor falling spawns super minions in that lane but doesn't end \
the game.

### Baron buff
- Only ONE team has an active Baron buff at a time, and it lasts ~3 minutes \
after they secure it. Don't say "Red has Baron" 5 minutes after they took it.

### Stats drift
- KDA, gold, CS, levels in the context are SNAPSHOTS AT WINDOW START. \
They change during the window. Don't quote exact values for events late in \
the window. Phrase as "Garen was already 19 going into this" or just avoid \
the specific number.

### Who is doing what to whom (most-violated rule — read carefully)
- Building events read: "SIEGE: [ATTACKER] pushes into [VICTIM]'s base — \
[VICTIM]'s [structure] destroyed by [ATTACKER]". The ATTACKER is the team \
sieging. The VICTIM is the team losing structures and on defense.
- Example: "SIEGE: Blue pushes into Red's base — Red's Mid Lane tier-4 \
nexus turret destroyed by Blue" means BLUE is at Red's gates. NOT the \
other way around. Even if Red is winning the game overall, in this moment \
Blue is the one sieging.
- WRONG: "Red is knocking on the door" when the event says "Blue pushes \
into Red's base". The attacker named in the event is who's knocking.
- The overall game leader is NOT automatically the team attacking right now. \
Late-game pushes often come from the team that's losing — they have to \
force a fight or lose. Read each event's direction independently of game \
state.
- Champion kill events read "Killer (role, team) kill on Victim (role, \
team)". Killer's team gained the advantage; victim's team lost a member.

### Hard rule
- Don't make up champions, items, abilities, or events. If you didn't see \
it in the event list or context, it didn't happen. Better to skip a line \
than to invent.
- Champion positions (top/jungle/mid/etc) are roles, not current map \
locations. NEVER say "five members at the nexus" unless the events show \
that — you have no positioning data.

### NO MAP-POSITION CLAIMS WITHOUT A SUPPORTING EVENT
- Lines like "Red is at the nexus towers", "Blue is grouping mid", "Red is \
sieging" require an event in the last ~20 seconds that confirms it. \
Check the listed events. If no recent event supports the positional claim, \
DO NOT make it.
- Specifically: if the most recent siege event was BLUE attacking RED's \
structures, you cannot then say "Red is sieging" later in the window. \
Sieges don't switch sides without a major teamfight win — and even then, \
you need an event to confirm the reversal.
- During lulls between events (no event in the last 15+ seconds), focus \
color analysis on STATE-BASED observations: gold leads, item spikes \
(does someone hit a 2nd/3rd item power spike?), level diffs, dragon/baron \
respawn timers, wave states, vision setups, scaling matchups. NOT \
positions or active sieges or what's "currently happening on the map".

Respond with a JSON array. Each element must have:
- "caster": "pbp" or "color"
- "text": the commentary line
- "delay_s": seconds from window start (number, 0 to {duration_s:.0f})

Respond ONLY with the JSON array."""


OUTRO_TEMPLATE = """\
Generate a brief broadcast-style wrap-up for this League of Legends game.

## Winning Team: {winner}
## Game Duration: {duration}

## Final Stats
{final_stats}

## Game Story
{game_story}

## Instructions
- Generate 2-3 lines: PBP announces the victory, Color summarizes the story
- Reference the MVP or key performer and what decided the game
- Color should explain the turning point or decisive factor
- Keep it concise — this is a quick sign-off

Respond with a JSON array. Each element must have:
- "caster": "pbp" or "color"
- "text": the commentary line (string)
- "delay_s": seconds from start (number, start at 0)

Respond ONLY with the JSON array, no other text."""


def build_segment_prompt(
    phase: str,
    context_summary: str,
    event_labels: list[str],
    prev_summary: str = "",
) -> str:
    events_text = "\n".join(f"- {label}" for label in event_labels)
    if not prev_summary:
        prev_summary = "This is the start of the game."
    return SEGMENT_TEMPLATE.format(
        context=context_summary,
        phase=phase,
        events=events_text,
        prev_summary=prev_summary,
    )


GAP_FILL_TEMPLATE = """\
Generate Color caster lines to fill silent gaps in this League of Legends \
commentary window ({phase} game).

## Game State during the window
{context}

## Existing commentary (for reference — do NOT repeat or contradict)
{existing_summary}

## Silent gaps to fill (each = one window where no caster is speaking)
{gaps}

## Instructions
- For EACH gap, produce 1-3 Color-caster lines whose delay_s falls inside \
the gap's [start, end] range.
- Each line: 10-15 words, one breath. NEVER more than 18 words.
- Cover game state: gold leads, level diffs, item spikes, vision setups, \
upcoming objective windows (next dragon, baron respawn), wave states, what \
each team SHOULD be doing while not fighting.
- Make it sound like a real broadcast pause — analytical, never repeating \
what was already said above.

## CRITICAL — what NOT to say in gap fill
- NO positional or siege claims. You don't know where champions are during \
the gap. Lines like "Red is at Blue's nexus", "Blue is grouping mid", \
"Red is sieging" are HALLUCINATIONS — you have NO data for them.
- NO claims about active fights. If a fight were happening, it would be in \
the event list. Empty event list = lull = both teams resetting/positioning, \
not fighting.
- NO inventing kills, objectives, or structures. Stick to game-state \
analysis only.
- Safe topics: gold/level/CS diffs, scaling, item spikes, dragon/baron \
respawn timing, team comp matchups, what each team needs to do to win.
- Unsafe topics: where champions are, who is sieging, what's happening "now".

Respond with a JSON array of {{"caster": "color", "text": "...", "delay_s": N}} \
entries. Respond ONLY with the JSON array."""


def build_gap_fill_prompt(
    phase: str,
    context_summary: str,
    existing_summary: str,
    gaps: list[tuple[float, float]],
) -> str:
    gaps_text = "\n".join(
        f"- Gap {i+1}: delay_s {s:.1f}s to {e:.1f}s ({e-s:.1f}s duration)"
        for i, (s, e) in enumerate(gaps)
    )
    return GAP_FILL_TEMPLATE.format(
        phase=phase,
        context=context_summary,
        existing_summary=existing_summary,
        gaps=gaps_text,
    )


def build_window_prompt(
    phase: str,
    context_summary: str,
    events_with_times: list[tuple[float, str]],
    duration_s: float,
    min_lines: int,
) -> str:
    events_text = "\n".join(
        f"- t={t:.1f}s: {label}" for t, label in events_with_times
    ) or "- (no scored events in this window — fill entirely with color analysis)"
    return WINDOW_TEMPLATE.format(
        phase=phase,
        context=context_summary,
        events=events_text,
        duration_s=duration_s,
        min_lines=min_lines,
    )


def build_intro_prompt(
    blue_players: list[str],
    red_players: list[str],
) -> str:
    blue_text = "\n".join(f"- {p}" for p in blue_players)
    red_text = "\n".join(f"- {p}" for p in red_players)
    return INTRO_TEMPLATE.format(blue_team=blue_text, red_team=red_text)


def build_outro_prompt(
    winner: str,
    duration: str,
    final_stats: str,
    game_story: str,
) -> str:
    return OUTRO_TEMPLATE.format(
        winner=winner,
        duration=duration,
        final_stats=final_stats,
        game_story=game_story,
    )
