# Process — Technocop-Reslopped

This document describes how we work. It is intentionally lightweight and **evolves as we learn what works** on this ROM.

## Core Fix Loop
For each improvement or bug fix:

1. **Define** — Describe the problem and desired feel in [DESIGN.md](DESIGN.md) or track the verified defect in [BUGS.md](BUGS.md).
2. **Investigate** — Locate the relevant RAM variables and 68000 routines using Python `capstone` disassembly and MAME Lua/watchpoints (see `.agents/skills/m68k-re/SKILL.md` and `.agents/skills/mame-verify/SKILL.md`). Record every verified finding in [MEMORY_MAP.md](MEMORY_MAP.md).
3. **Patch** — Add or update a clean, modular patch in `patches/` registered in `patches/manifest.py` (see `.agents/skills/rom-patch-build/SKILL.md`). Never edit `Technocop (USA).md`.
4. **Build & Automated QA (Full Patched ROM Only)** — We ship one complete rework ROM (all patches enabled; player choices live in the in-game Options Menu). Do **not** test stock ROM or partial patch-subset builds. Verify according to the policy below:

| Change Type | Required Verification | Regression Test Rule |
|---|---|---|
| **Bug fix** | 1. Confirm repro on current build<br>2. `python3 tools/build.py --verify`<br>3. `python3 tools/qa_suite.py --filter <affected>` (full `qa_suite.py` for critical / shared-hook fixes) | **Mandatory:** Add a permanent regression assertion in `tools/qa_harness.lua` (never leave repros only in `/tmp/`). |
| **New patch / feature** | 1. `python3 tools/build.py --verify`<br>2. `python3 tools/qa_suite.py --filter <domain>`<br>3. Full `python3 tools/qa_suite.py` + key PNG inspection before handoff | **Mandatory:** Add a permanent feature test in `tools/qa_harness.lua` covering normal use + edge/timing cases. |
| **Tuning tweak** (constants only) | `python3 tools/build.py --verify` + `python3 tools/qa_suite.py --filter <affected>` | Update existing assertion bounds if needed. |
| **Shared infra** (`rom_lib.py`, `psg_sfx.py`) or **milestone handoff** | Full `python3 tools/qa_suite.py` (100% PASS) + visual snapshot spot-check | All new/fixed items covered in `tools/qa_harness.lua`. |

5. **Playtest (User)** — Hand the user `build/Technocop-Reslopped.md` with a short summary of what changed and what to feel for. Record their feedback in [STATUS.md](../STATUS.md).
6. **Mandatory Post-Task Documentation Gate** — Complete the checklist below before finishing.

## Definition of Done (Required After Every Task)
No task is complete until all applicable items are updated:
1. **Verified & Regression-Covered:** `build.py --verify` + required `qa_suite.py` checks passed on the full patched ROM, and any new feature or bug fix has a permanent assertion in `tools/qa_harness.lua`.
2. **[BUGS.md](BUGS.md):** Fixed bugs removed once verified & regression-tested (keep it open-bugs-only, no historical log; log new defects or concise reusable pitfalls).
3. **[MEMORY_MAP.md](MEMORY_MAP.md):** All newly discovered ROM routines, RAM addresses, and game-state values added with `[verified]` or `[hypothesis]`.
4. **[README.md](../README.md):** Updated whenever a user-visible feature/patch is added, removed, or materially changed.
5. **[DESIGN.md](DESIGN.md):** Completed items checked off; tuning parameters and rationale logged under **Decisions & Tuning Log**.
6. **[STATUS.md](../STATUS.md):** Current Phase, Current Build (concise!), and **Next Up** updated so a cold-start agent can resume immediately without re-reading chat history.
7. **Skills (`.agents/skills/`):** Any newly proven repeatable workflow or gotcha extracted into or updated in `.agents/skills/`.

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
