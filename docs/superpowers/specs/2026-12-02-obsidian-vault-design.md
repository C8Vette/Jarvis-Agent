# The Vault: shared memory for Ethan, Claude Code and Jarvis

Date: 2026-12-02. Status: draft for Ethan's approval.

## Why

Ethan's words: an Obsidian vault as "a bank of memory for Claude Code sessions", and a place to shelve ideas (like the Swarm orb) "so I wouldn't forget about him". Today, ideas, decisions and loose ends only live inside a single Claude conversation or a spec in one repo. When the conversation ends, they're hard to find again.

The vault fixes that. It's one folder of plain notes that Ethan reads in Obsidian and that every Claude Code session reads and adds to. Later, Jarvis reads it as well, for the morning brief and for asking Ethan about loose ends.

## Decisions Ethan made

- **One vault for everything:** Jarvis, the trading bot, school and loose ideas, with a folder for each.
- **It goes in a private GitHub repo of its own.** The Jarvis-Agent repo is public, so personal notes never go there.
- **Claude notes things on its own**, without being asked, and tells Ethan in one line each time.
- **Approach B:** a short pointer in Claude's global instructions, plus a "vault" skill that holds the detailed rules (see Approaches).

## Approaches considered

| | How Claude learns about the vault | Trade-off |
| --- | --- | --- |
| A | All the rules in the global `~/.claude/CLAUDE.md` | Simplest, but every session carries the whole rulebook, and note formats drift |
| **B (chosen)** | A few lines in the global `CLAUDE.md` plus a `vault` skill loaded only when reading or writing notes | Sessions stay light, and notes stay consistent. Two files instead of one |
| C | B plus a start-of-session hook and an end-of-turn reminder hook | Most reliable, but more moving parts, and the reminder risks clutter. Kept as a later add-on if Claude forgets to check the vault |

Ruled out: Obsidian plugins or MCP servers that talk to the Obsidian app. The notes are plain files Claude can already read, so these would only add the requirement that Obsidian be open.

## Goals

- Every Claude Code session, in any project on this PC, knows the vault exists. Before starting work, it reads the note for the project it's in.
- Claude files a short note on its own when:
  - an idea is shelved;
  - a decision is made, along with why;
  - a thread comes up but isn't followed (a loose end);
  - a stretch of real work ends (it updates the project's status).
- Ethan can open it in Obsidian and find anything within a click or two from the Home note.
- Notes have consistent fields, so Jarvis can later list open loose ends and upcoming items without guessing.
- Everything is backed up to a private GitHub repo.

## Non-goals (for now)

- Jarvis reading the vault. This comes later with the morning brief and the loose-ends loop. The note format is designed with it in mind.
- Obsidian community plugins, phone sync and Obsidian Sync.
- Moving Claude's existing per-project memory into the vault.
- Moodle, news and trading data. These are separate projects.

## Anti-goals (a failure even if it "works")

- **Clutter:** a note for every trivial thing, duplicate notes on the same topic, or notes that repeat what git history or a spec already records.
- **Chatter:** Claude interrupting the work to talk about notes. One short line per note is the limit.
- **A leak:** a secret, such as an API key, token or password, written into a note and pushed. Or the vault repo ending up public.
- **Notes Ethan can't read:** machine-style dumps instead of short notes a person would write.

## Constraints

- Windows 11. Obsidian is already installed at `%LOCALAPPDATA%\Programs\Obsidian`.
- Claude Code reads `~/.claude/CLAUDE.md` in every session and `~/.claude/skills/<name>/SKILL.md` as a user-level skill. Neither exists yet.
- GitHub account `C8Vette` with `gh` signed in. The name `C8Vette/Vault` is free.

## The design

### Location and name

`C:\Users\Admin\Desktop\Vault`, next to Ethan's projects. It's a git repo whose remote is a new **private** GitHub repo, `C8Vette/Vault`.

The existing "Trading Bot Development" vault is empty apart from Obsidian's welcome note. It's left untouched on disk, and Ethan removes it from Obsidian's vault list whenever he likes. (Builder's call: nothing gets deleted.)

### Layout

```
Vault/
  Home.md              map of the vault: what each folder is for, links to project hubs
  Inbox/               quick captures when it's unclear where something belongs
  Projects/
    Jarvis/
      Jarvis.md        project hub
    Trading Bot/
      Trading Bot.md   project hub
  School/
    School.md          hub; Moodle due dates arrive later
  Ideas/               shelved ideas worth coming back to
  Loose Ends/          threads that came up but weren't followed
  Templates/           Idea, Loose End, Decision, Project Hub
```

Notes about a project that aren't ideas or loose ends (decisions, status) go in that project's folder. Ideas and loose ends from any project go in the shared `Ideas/` and `Loose Ends/` folders, tagged with their project. That way Ethan and Jarvis can see every open loose end in one place.

### Note format

Every note is a short Markdown file named in plain words, for example `Loose Ends/ElevenLabs voice falls back to local.md`. It starts with these fields:

```yaml
---
type: idea | loose-end | decision | project | inbox
project: jarvis | trading-bot | school | general
status: open | parked | done        # decisions use "made"
created: 2026-12-02
source: Claude Code in jarvis-agent  # or "Ethan"
ask: "Do you want Jarvis to start when Windows starts?"   # loose ends only: the question to ask Ethan later
---
```

The body is a few sentences: what it is, why it matters, and a **Next** line when there's an obvious next step. Related notes are linked with `[[Note name]]`. A project hub also has `repo:` (the folder path, if there is one) and sections for **What it is**, **Status**, **Links** (specs, GitHub) and **Decisions**.

### How Claude uses it (approach B)

**Global `~/.claude/CLAUDE.md`** gets a short section, about 10 lines:

- The vault is at `C:\Users\Admin\Desktop\Vault`.
- At the start of work in a project, find the hub whose `repo:` matches the current folder and read it. If there's no match, carry on.
  - Matching also accepts the hub's `remote:` (the GitHub URL), so sessions running in a git worktree somewhere else still find it. (Builder's call.)
- File notes on its own (ideas shelved, decisions made, loose ends, status at the end of real work), and say "Noted in the vault: <note>" in one line.
- Before reading or writing notes, load the `vault` skill.
- Claude's own per-project memory keeps only how Ethan likes to work. Project knowledge goes in the vault.

**The `~/.claude/skills/vault/SKILL.md` skill** holds the detailed rules:

- Folders and the note format above.
- **Search before writing.** If a note on the same thing exists, update it instead of adding another.
- **What's worth a note and what isn't:** skip anything git or a spec already records, and skip routine details.
- **Never write secrets.** If something sensitive comes up, leave it out of the note.
- When a project has no hub yet, create the hub the first time something in it is worth noting.
- **Saving:** after writing, run `git add -A`, commit with a message like `vault: <what changed>`, then `git pull --rebase` and `git push`. If the push fails, leave the commit local and mention it in one line. `git add -A` also picks up Ethan's own edits, which is fine because it's his private vault. `.gitignore` excludes Obsidian's per-device files (`.obsidian/workspace*.json`, cache).

### Starting content

The vault doesn't start empty. It's seeded with what already exists:

- **`Home.md`**: the map.
- **`Projects/Jarvis/Jarvis.md`**:
  - what Jarvis is;
  - repo path and GitHub link;
  - status: Sentinel body done and pushed;
  - links to the Sentinel spec and plan;
  - key decisions, like Sentinel being chosen over the other orbs, and the vault choices above.
- **`Ideas/`**, one note each for the parked items in the Sentinel spec:
  - orb skins (Arc Core, Plasma and Swarm, linked to the mockups file);
  - seeing the screen;
  - per-game full-screen exceptions;
  - morning brief;
  - Claude Code partner;
  - parked-ideas loop;
  - multi-step brain;
  - trading-bot monitor.
- **`Loose Ends/`**, from this week's work:
  - Jarvis doesn't start when Windows starts, which is why "hey Jarvis" seemed broken;
  - the Sentinel checks Ethan still needs to do by hand (full-screen game, drag, right-click and tray, a spoken "hey Jarvis");
  - ElevenLabs voice falls back to the local voice, as the voice log shows `requested: elevenlabs, fallback: local`;
  - the deferred minor review items from the Sentinel build, in one note.
- **`Projects/Trading Bot/Trading Bot.md`** and **`School/School.md`**: short hubs with status "not started", ready to fill.
- **`Templates/`**: one file for each note type. These work with Obsidian's built-in Templates plugin; Ethan points it at `Templates/` once.

### Opening it in Obsidian

The vault is added to Obsidian by opening it once through Obsidian's own `obsidian://open?path=…` link, rather than by editing Obsidian's settings file while the app may be running.

## Left to the builder

- The exact wording of the Home note, the hubs, the templates, the CLAUDE.md section and the skill, within the rules above.
- Which deferred review items go in the single loose-end note. Use the list in the Sentinel work summary.
- The repo description.

## Done when

- `Desktop\Vault` exists with the layout and starting notes. It opens in Obsidian, and Home links work.
- `C8Vette/Vault` exists on GitHub, is **private**, and has the first commit pushed.
- `~/.claude/CLAUDE.md` and `~/.claude/skills/vault/SKILL.md` exist. A fresh Claude Code session in `jarvis-agent` reads the Jarvis hub when it starts work, and files a test note on request using the format.
- No secrets anywhere in the vault.
