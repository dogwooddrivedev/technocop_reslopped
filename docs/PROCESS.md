# Process — Technocop-Reslopped

This document describes how we work. It is intentionally lightweight and **evolves as we learn what works** on this ROM.

## Core Fix Loop
For each improvement or bug fix:

1. **Define** — Describe the problem and desired feel in [DESIGN.md](DESIGN.md) (keep it concrete: e.g., *"on-foot hold-to-duck"*, *"side-scroller timer too fast"*).
2. **Investigate** — Locate the relevant RAM variables and 68000 routines using Python `capstone` disassembly and MAME Lua/watchpoints (see `.agents/skills/mame-verify/SKILL.md`). Record every verified finding in [MEMORY_MAP.md](MEMORY_MAP.md).
3. **Patch** — Add a clean, self-contained, toggleable patch module in `patches/` and register it in `patches/manifest.py` (see `.agents/skills/rom-patch-build/SKILL.md`). Never edit `Technocop (USA).md`.
4. **Build & Auto-Verify (Agent)** — Run `python3 tools/build.py --verify` plus any targeted `--watch` / `--scenario` check to confirm:
   - Valid Genesis checksum (`$018E`) and `.ips` output
   - Clean headless MAME boot (no red screen / CPU hang)
   - Target gameplay state reached and intended behavior confirmed in RAM/screenshots
5. **Playtest (User)** — Hand the user `build/Technocop-Reslopped.md` with a short summary of what changed and what to feel for. Record their feedback in [STATUS.md](../STATUS.md).
6. **Mandatory Post-Task Documentation Gate** — Complete the checklist below before finishing.

## Definition of Done (Required After Every Task)
No task is complete until all applicable documentation is updated:
1. **[MEMORY_MAP.md](MEMORY_MAP.md):** All newly discovered ROM routines, RAM addresses, and game-state values added with `[verified]` or `[hypothesis]`.
2. **[README.md](../README.md):** Updated **Current Patches** whenever a patch is added, removed, or materially changed.
3. **[DESIGN.md](DESIGN.md):** Completed items checked off; tuning parameters and rationale logged under **Decisions & Tuning Log**.
4. **[STATUS.md](../STATUS.md):** Current Phase, Current Build, Active Backlog, and **Next Up** updated so a cold-start agent can resume immediately without re-reading chat history.
5. **Skills (`.agents/skills/`):** Any newly proven repeatable workflow extracted into a skill, or existing skill updated if commands/flags changed.

## Building Skills as We Go
- **Rule of thumb:** Do not write speculative skills. Build a workflow, prove it works reliably on *Technocop*, and then extract the repeatable steps into `.agents/skills/<skill-name>/SKILL.md`.
- Current proven skills:
  - `.agents/skills/mame-verify/SKILL.md` — Headless MAME verification, input injection, RAM watch, snapshots
  - `.agents/skills/rom-patch-build/SKILL.md` — Modular patch authoring, `RomImage` helpers, checksum & IPS build
  - `.agents/skills/m68k-re/SKILL.md` — 68000 disassembly, ROM/RAM cross-referencing, and hook safety checks on *Technocop*
  - `.agents/skills/commit-and-push/SKILL.md` — Safe anonymized commit & push workflow

## Periodic Meta-Review (Docs, Process & Skills)
Every **3–5 completed fixes** (or whenever the workflow feels noisy, repetitive, or out of sync), pause and do a quick meta-review:
- **Docs (`AGENTS.md`, `STATUS.md`, `docs/*.md`):** Remove outdated notes, condense completed history, fix drift between docs and reality.
- **Process (`docs/PROCESS.md`):** Drop steps that add friction without value; formalize shortcuts that worked well.
- **Skills (`.agents/skills/`):**
  - *Expand* skills with newly discovered gotchas or useful scripts.
  - *Create* new skills for repeated tasks we keep redoing manually.
  - *Cull or merge* skills that aren't pulling their weight.
- Log the review date and any changes in `STATUS.md` under **Meta-Review Log**.
