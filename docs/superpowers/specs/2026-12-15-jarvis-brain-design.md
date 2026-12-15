# Jarvis's brain: one AI that talks and acts (design)

Date: 2026-12-15. Size: a project. Status: draft for Ethan's approval (builder-checked).

## Why

Ethan wants to talk to Jarvis like a person: "he still runs commands and thinks about them, but it would be nice if he didn't operate strictly on keywords." He accepts the extra AI cost for that.

Today a keyword filter (`core/intent.py`) decides first whether Ethan is chatting or commanding:
- Commands go to exact local rules, then to an AI router that picks exactly one action with no memory of the conversation (`core/llm_router.py`).
- Chat goes to a separate AI call that cannot act (`core/chat.py`).

So the part that talks can't act, the part that acts can't talk, and everyday sentences rarely hit the keywords. Two failures from the logs:
- His news about finishing his master's ("…waiting to hear back on my grades for Moodle") opened Google.
- "Can you turn off?" got an offer to shut down the computer, an action Jarvis doesn't have.

This also delivers the parked vault idea "Multi-step brain": several actions from one request, under the existing permission rules.

## Goals

- One brain per turn. It sees his persona, the current time, recent conversation and the list of things he can do. Then it chats, offers, or acts, and can do several actions in one turn.
- **Offer first (Ethan's choice).** When Ethan only *mentions* something ("waiting on my grades on Moodle"), Jarvis suggests it ("Shall I open Moodle, sir?"). When Ethan clearly *asks* ("open Moodle"), he acts at once. A "yes" or "go on" to an offer carries it out.
- He answers from what actually happened. If an action fails, he says so plainly and never claims success.
- Every action still goes through `config/permissions.yaml`: auto-allow, confirm first, or blocked.
- Keep what works today:
  - stop phrases;
  - "not meant for me" in voice follow-ups;
  - the persona and phrasebook;
  - the daily brief's rules;
  - the audit log;
  - assist mode with no AI.

## Non-goals

- New skills. He doesn't gain abilities he lacks today (no shutting down the PC, no music control). The brain only uses the existing actions.
- Long-term memory across sessions. That belongs to the vault work, later.
- Seeing the screen, or streaming speech (realtime).
- Changing the Control Center's look.

## Anti-goals (a failure even if it works)

- Acting on things Ethan only talked about, without offering first.
- Running a confirm-first action because the *AI* decided Ethan said yes.
- Making up results ("Moodle is open") when nothing ran or it failed.
- A turn that hangs: no answer for more than about 15 seconds.
- Becoming chatty about actions: confirmations stay as short as the phrasebook lines.

## Approaches considered (Ethan picked A)

- **A (chosen). One AI brain with tools.** One model call with the actions as tools. It can call tools over a few rounds, sees the results, then speaks. Most natural, allows several actions per turn, and knows what happened. Costs one or two AI calls per turn and adds about a second for actions.
- **B. An AI sorter in front of the existing parts.** The AI decides chat or command, then hands off to today's chat or router. It changes less, but keeps the talk/act split, one action per turn, and an awkward "offer then yes".
- **C. More keywords.** Free and instant, but real conversation never hits them. Rejected.

## How it works

**Where:** a new `core/brain.py`, called from `AssistantSession.process_text` (`core/assistant.py`). It's used in every mode with the AI switched on (`use_llm_router`): conversation, command and push-to-talk. `assist` mode keeps today's local-only path unchanged.

**Order of handling, per turn:**
1. Empty input is handled as today.
2. Stop phrases (`core/intent.py`, `_is_stop_request`) are handled as today: instant, no AI.
3. A pending question, if one is waiting (see Confirmations below). The existing "What task should I add?" and "Which mode?" follow-ups keep working as today. A stop phrase in step 2 also clears anything pending.
4. **Fast path:** a small exact matcher keeps unmistakable commands instant and free. It is not today's whole `_local_route`, whose open rule fires on a configured name anywhere in the sentence, so "don't open Spotify" would open it. The matcher covers:
   - the whole utterance being a known folder phrase, a Sentinel phrase or a daily-brief phrase;
   - `open|launch|start <configured app or site>`, optionally followed by "please" or "Jarvis".

   Everything else goes to the brain, including negations and questions about opening something.
5. **Brain:** one model call with:
   - the system prompt: persona, time, the ignore rule for voice follow-ups, and the offer-first rules;
   - the last 6 turns;
   - Ethan's words;
   - the tools.

   If the model calls tools, Jarvis runs them, adds the results, and calls the model again. There are at most 3 tool rounds; after that he speaks with what he has. The final text is the reply.
6. **Fallback:** with no API key, or if the AI fails or times out **before any tool has run**, he uses today's path (intent, then the router or local chat). If a tool already ran, he doesn't route the sentence again, which could add the task twice. Instead he speaks the tool results he has. Jarvis never goes silent because the AI is down.
7. **Time budget:** the whole turn has a 15-second deadline. Each AI call's timeout is whatever is left of it, and the old `llm_route` fallback gets a timeout too. When the deadline passes partway through, he speaks what's done, falling back to the tool result strings.

**Tools:**
- One tool per action that `_dispatch_action` can run, named after the action, with the description from `core/actions.py` and the `core/llm_router.py` rules rewritten as descriptions. Each takes one string argument, `target`, which is today's handler argument, and describes what goes in it (for example "app name as configured", "task text with optional due date").
- The available apps, sites and folders (`get_available_context`) go in the system prompt, as today.
- Tools run through the existing `_execute_action`, so the permission checks and the audit log apply unchanged.
- The tool result given back to the model is the handler's return string.

**Offer-first rules (in the system prompt):**
- Act when Ethan asks or tells you to do something.
- When he only mentions something you could help with, offer in one short sentence and don't call the tool.
- When he accepts your last offer ("yes", "go ahead", "please"), do it.
- Never call a tool for speech that isn't meant for you.

**Confirmations (confirm-first actions such as `gmail_connect`):**
- Today `check_action` asks on the console. That fails in the background voice process, so these actions never run by voice.
- With the brain, a confirm-first tool call does **not** run. The tool result says it needs Ethan's yes, and the action is stored as pending (reusing `core/conversation.py`'s pending store and its existing 5-minute expiry).
- In the voice process, this spoken-yes check replaces the console prompt for **every** path: brain, fast path and fallback. The voice process sets `safety.confirmer`. The typed CLI keeps its console prompt.
- Jarvis asks, for example "Connecting Gmail needs your go-ahead, sir. Shall I?"
- The next utterance is checked **by code**, not the AI, against a small yes-list ("yes", "yeah", "go ahead", "do it", "please", "confirm"). Only then does the action run, with confirmation bypassed for that one call. Anything else cancels the pending action and is handled normally.
- Blocked actions return their blocked message and never run.
- `gmail_connect` opens a browser sign-in that waits for Ethan. By voice, Jarvis says to connect Gmail from the Control Center instead of running it. It's rare and one-time, and blocking the voice loop isn't worth it.

**Reply style:**
- After actions, the reply is short and in his voice, like the phrasebook lines. The brain may use the tool's own reply text as-is when it says everything.
- The daily brief keeps its rules: lead with overdue, 60–90 words, invent nothing. The `daily_brief` tool returns the plain fact brief, and the brief rules go in that tool's description. The brain then speaks the result as the brief, and does not run a second brief AI call.

**Answering offers and questions:**
- When Jarvis's reply ends with a question (an offer or a confirmation), he listens for one reply even in command mode, as conversation mode already does.
- Conversation history (the last 6 turns) carries across wake words for 5 minutes, so "Hey Jarvis, yeah, do that" still works after a session ends.

**Ignoring speech in voice follow-ups:** the brain keeps the `[not for me]` rule from `core/chat.py` (only for voice follow-ups) and ends the session as today. Speech it ignores never calls tools.

**Limits:**
- Model: `JARVIS_CHAT_MODEL`, falling back to `JARVIS_MODEL`, then `gpt-4.1-mini`.
- No retries, and the 15-second turn budget above.
- At most 3 tool rounds, and max_tokens about 300 for the final reply.

## Constraints

- Windows 11, Python 3.12, the openai client already in the venv. No new dependencies.
- Tests run offline with a fake client. No test may call OpenAI.
- The public repo must never contain keys.

## Calls made after the builder check (Claude's, for Ethan to check)

- A 15-second deadline for the whole turn, rather than per AI call.
- No fallback to the old router once an action has run, so nothing runs twice.
- After a question he listens for one reply in every mode, and history lasts 5 minutes across wake words.
- The fast path is a narrow exact matcher, not all of today's local rules.
- The spoken yes replaces the console prompt everywhere in the voice process.
- Gmail sign-in stays a Control Center job, not a voice one.
- Pending questions keep their existing 5-minute expiry, and a stop phrase clears them.
- Push-to-talk gets the brain too.

## Left to the builder

- The exact wording of the system prompt and the tool descriptions, within the rules above.
- Whether tool definitions are built from `ACTION_REGISTRY` plus the handler table, or listed by hand (generated preferred, so a new action becomes a tool automatically).
- How to bypass confirmation for the one confirmed call (for example a parameter on `_execute_action`, or a scoped override of `safety.confirmer`).
- Whether the old `core/llm_router.py` and the keyword-based `_looks_like_*` helpers stay as the fallback or get trimmed. They must keep working as the fallback.

## Done when

- **Tests (fake client):**
  - a chat-only reply;
  - one action, whose result is in the reply;
  - two actions in one turn;
  - a failed action is reported, not claimed;
  - a blocked action doesn't run;
  - a confirm-first action runs only after a code-detected yes, and is cancelled by anything else;
  - the tool round limit holds;
  - an unknown tool name is refused;
  - AI failure falls back to the old path;
  - no key falls back without a network call;
  - the fast path doesn't call the AI;
  - long sentences skip the fast path;
  - `[not for me]` ends a voice session with no tools run;
  - assist mode never calls the brain;
  - the turn deadline holds;
  - an AI failure after a tool ran doesn't run it twice;
  - "don't open Spotify" skips the fast path;
  - a question at the end of a reply keeps the mic open in command mode;
  - history survives a new wake within 5 minutes.
- **Live, by Ethan's voice:**
  - "I'm waiting to hear back on my grades for Moodle" gets an offer, and Moodle isn't opened;
  - "yeah" then opens it;
  - "add a task to email my professor and remind me Friday" does both;
  - "open Spotify" is still instant;
  - a story told to someone else is ignored.
