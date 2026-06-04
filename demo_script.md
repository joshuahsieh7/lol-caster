# ReplayCaster — Demo Recording Script

**Recording style:** one continuous screen recording. Talk while you switch tabs. No post-editing needed.

---

## Prep before you hit record

Open these in tabs/windows so you can `Cmd+Tab` between them. Numbered in the order you'll show them.

1. **Slide 1 — Title.** "ReplayCaster — AI commentary for League replays. Joshua Hsieh, CS 153."
2. **Clip A — silent League replay** (15s of a teamfight, no audio). Pre-cued.
3. **Clip B — same clip with ReplayCaster audio overlaid** (same 15s). Pre-cued.
4. **Slide 2 — Problem.** One line: "Amateur League games have no casters. Commentary is what makes esports legible."
5. **Slide 3 — Pipeline diagram** (the ASCII one from the README, or a clean version).
6. **VS Code window** with these files open as tabs, in this order:
   - `replaycaster/analysis/events.py`
   - `replaycaster/pipeline.py` (scrolled to `run_windowed_pipeline`)
   - `replaycaster/narration/prompts.py` (scrolled to the anti-hallucination section)
7. **Clip C — full ReplayCaster demo output** (30–60s of `demo.mp4` with audio on).
8. **Slide 4 — Use cases.** Three bullets: "College esports / Scrim review / Accessibility."
9. **Slide 5 — What's next.** Three bullets: "Vision data / Voice cloning / Real-time mode."
10. **Slide 6 — End card.** GitHub URL.

**Audio:** keep system audio ON for clips B and C. Mute it before clip A (the silent one) so you don't get tempted.

---

## The script

Read straight through. The `→` lines tell you which tab to switch to. Switch *before* you start the line so there's no dead air.

---

**→ Tab 1 (Title slide)**

> Hi, I'm Joshua. This is ReplayCaster — AI commentary for League of Legends replays. About four minutes.

**→ Tab 2 (silent clip)**

> Quick demo before I explain anything. This is a League of Legends game. There's a baron steal happening right now.

*(let the clip play to the end — about 15 seconds — say nothing)*

> If you don't already play this game, you have no idea what just happened.

**→ Tab 3 (same clip with ReplayCaster audio)**

> Same clip, with ReplayCaster.

*(let it play — the commentary speaks for itself)*

---

**→ Tab 4 (Problem slide)**

> So — why build this. Pro League broadcasts are watchable because casters like CaptainFlowers and Caedrel tell you where to look and why it matters. Without them, the same fight is illegible. And there is no scalable way today for amateur leagues, college esports, or random ranked games to ever get that kind of narration. You either pay human casters or you go without.

> The bet I wanted to test was whether LLMs are now good enough to fill that gap — not "summarize the game," but actually call the action in sync, in two voices, in something close to a real broadcast.

---

**→ Tab 5 (Pipeline diagram)**

> Here's how it works. You give it a Riot match ID, you get a narrated MP4. Five stages.

**→ Tab 6, first file: `events.py`**

> **One.** Pull the timeline from the Riot API and score every event from zero to a hundred. Pentakill is a hundred, baron is eighty-five, turret plate is ten. This is how the system decides what's worth narrating.

**→ Tab 6, scroll/switch to `pipeline.py`**

> **Two.** Events get clustered. A teamfight is one beat, not five. Each cluster gets a word budget computed from how long the camera will be on it. This is the single most important design decision — it's what stops the audio from running past the cut.

**→ Tab 6, switch to `prompts.py`**

> **Three.** An LLM — LLaMA 3.3 70B through OpenRouter — generates the script. Two personas: an energetic play-by-play caster, an analytical color caster. The prompt carries a running tally of dragons, barons, and inhibitors so the model can't hallucinate game state. After generation, every play-by-play line gets snapped to the actual event timestamp.

**→ Stay on `prompts.py` or switch back to pipeline diagram**

> **Four.** Microsoft's edge-tts renders both voices on CPU. Free, no GPU. An anchor-preserving mixer resolves overlaps — event-locked lines never move; surrounding analysis can shift or get dropped.

> **Five.** FFmpeg composites the audio over either an animated minimap or a captured replay window. The replay-capture path drives the League client's local API to launch the replay and record it.

**→ Tab 7 (demo clip — full output)**

> And this is what comes out.

*(let it play for 30–60 seconds. Don't talk over it.)*

---

**→ Tab 8 (Use cases slide)**

> Three use cases. A college esports league with no broadcast budget could cast every match. A coach doing scrim review could feed every game through this and watch them back like real VODs. And the less obvious one — accessibility. Commentary is the audio description of esports. Right now, watching a League game without commentary is like watching a movie with no dialogue. A tool that adds narration to any match makes the game legible to a much wider audience than just experienced players.

> The broader framing: when narration becomes free, the floor of "watchable esports content" drops to zero.

---

**→ Tab 9 (What's next slide)**

> Three things I'd add next. **Vision data** — the Riot timeline doesn't expose wards or fog of war, so the color caster can't talk about vision the way a real caster would. **Voice cloning** — let users pick a caster style or clone a friend instead of generic Microsoft voices. And **real-time mode** — everything in this pipeline is offline; the harder version is casting a live game as it happens.

---

**→ Tab 10 (End card)**

> That's ReplayCaster. Code's on GitHub. Thanks.

*(2 seconds of silence, then stop recording)*

---

## Recording tips

- **Talk first, switch second.** No — actually switch first, then talk. Dead air during a switch looks worse than a half-second pause before you start speaking on the new tab.
- **Don't restart on small mistakes.** If you flub a word, pause one second and re-say the sentence. Viewers don't notice; restarts cost you 20 minutes each.
- **One take.** Aim to do the whole thing in one shot. Total length should land around 4 minutes.
- **Pre-cue your clips.** Have clips A, B, and C scrubbed to the start frame before you hit record on the main capture, so a single click plays them.
- **Mute notifications.** Slack, Messages, Mail, calendar pings. Do Not Disturb on.
