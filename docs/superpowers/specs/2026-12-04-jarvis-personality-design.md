# Jarvis's personality (short design)

Date: 2026-12-04. Size: small change. Status: draft for Ethan's approval.

## Why

Ethan wants Jarvis to sound like the Jarvis from the films, and to stop sounding robotic: "as if he's an actual secretary", greeting him by time of day ("Good (time of day) sir…"), and never saying the same sentence every day. Today Jarvis is bland in chat ("warm, concise, practical"), uses canned lines ("Hey Ethan. I'm listening."), and reads the daily brief as a list joined with semicolons. The idea came partly from Concept Bytes' Jarvis (vault: `Ideas/Jarvis personality and time awareness`).

## Approaches (Ethan picked B)

- **A. Rephrase every reply through the AI.** The most varied, but every quick command waits on the AI, and the AI might reword facts.
- **B (chosen). AI where it matters, hand-written lines elsewhere.** Chat and the daily brief are phrased by the AI in Jarvis's voice, with the current time. Quick actions stay instant, with hand-written lines in his voice and a few variations each.
- **C. Only change the chat instructions.** The brief and actions stay robotic.

Left out on purpose: "keep listening after he asks a question". Conversation mode already listens for up to 8 follow-ups after "hey Jarvis".

## The voice

He's formal, calm and dry-witted, like a very competent butler-secretary. He calls Ethan "sir", and is helpful first and funny second. Replies are short enough to speak, about 20 words in chat unless Ethan asks for more.

**Time awareness:** he knows the day and the time, and uses them for greetings and remarks ("Good evening, sir", "You're up late, sir"). He never reads the clock time out unless asked.

**Anti-goals:**
- making up tasks, due dates or emails;
- claiming he did something no action did;
- reading out empty sections ("Courses: nothing configured yet");
- cheesy film quotes, or calling Ethan "Tony";
- making quick commands slower.

## What changes

1. **New `core/persona.py`**, the one home for his voice:
   - `PERSONA`: the system instructions above.
   - `time_context(now) -> str`: for example "Thursday 4 December 2026, 11:42 PM: late night", with parts of the day for morning, afternoon, evening, late night and early morning.
   - `line(key, **fields) -> str`: picks a random variation of a hand-written line from a small phrasebook.
2. **Chat (`core/chat.py`).**
   - Uses `PERSONA` plus `time_context`.
   - The canned local replies are rewritten in his voice, with variations ("Hey Ethan. I'm listening." becomes, for example, "At your service, sir.").
3. **Daily brief (`skills/daily_brief.py`).**
   - Gathering the facts is split from saying them. The AI gets the facts as "system information", plus `PERSONA`, `time_context` and brief rules:
     - greet by time of day;
     - only mention what has something in it;
     - lead with what's overdue or due soon;
     - end with one recommendation;
     - about 60–90 words;
     - invent nothing.
   - If the AI can't be reached, he says the current plain brief, minus its empty sections.
4. **Quick action confirmations** move to `persona.line()` with 2–4 variations each:
   - opened an app, site, folder or file;
   - added or completed a task or reminder;
   - "did not catch that", "ready when you are" and "I'll stand by".

   Facts stay the same (names, titles, due dates). Error messages stay plain and precise, because those need to be clear more than charming.
5. **`profile.address`** in `config/user.yaml` sets the form of address, default `sir`.

## Left to the builder

- The exact wording of the persona and the phrasebook, within the voice above.
- The AI settings:
  - same model as now (`JARVIS_CHAT_MODEL`, `gpt-4.1-mini`);
  - a slightly higher temperature for the brief so it varies more.
- Whether the internal ID number stays in confirmations ("Added task 3"). Drop it from spoken confirmations, and keep it in lists where Ethan uses it to say "complete task 3".
- `_router_missed_command` in `core/assistant.py` matches the router's "I am not sure how to handle that yet" text. Any rewording there must keep that detection working.

## Done when

- **Tests:**
  - time-of-day buckets;
  - the phrasebook picks varied lines and fills in the facts;
  - the brief's AI prompt contains every fact and none of the empty sections;
  - the brief falls back to the plain version when the AI fails;
  - the router-missed detection still works.
- Ethan hears a spoken "daily brief" and a chat reply that sound like Jarvis.
