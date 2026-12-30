# Technocop-Reslopped — Agent Guide

## Project Goal
Rework the Sega Genesis game **Technocop (USA)** into a genuinely fun, responsive, well-paced game by fixing its notorious issues (responsiveness, time limits, physics/feel, and other pain points).

**Division of labor:**
- **Agent:** Does all reverse engineering, 68000 disassembly, patching, automated MAME verification, and documentation maintenance.
- **User:** Sets direction and acts as the playtester for subjective feel. Keep the user's effort near zero — never hand them an unverified build.

## Start Every Session Here
1. Read [STATUS.md](STATUS.md) to see where the project stands, the latest playtest feedback, and what is **Next Up**.
2. Read [docs/BUGS.md](docs/BUGS.md) if working on bug fixes or QA follow-ups.
3. Read [docs/MEMORY_MAP.md](docs/MEMORY_MAP.md) before investigating any ROM routine or RAM address so you never redo discovery work.
4. Read [docs/DESIGN.md](docs/DESIGN.md) for active playtest notes and feel targets.
5. Follow [docs/PROCESS.md](docs/PROCESS.md) and [docs/QA_PLAN.md](docs/QA_PLAN.md), and use the project skills in `.agents/skills/`:
   - `mame-verify` — headless MAME verification, QA suite, input injection, RAM watching, and snapshots
   - `rom-patch-build` — authoring modular patches in `patches/` and building via `tools/build.py`
   - `m68k-re` — 68000 disassembly, ROM/RAM cross-referencing, and hook safety checks
   - `commit-and-push` — anonymized commit and push workflow

## Golden Rules
1. **Never modify `Technocop (USA).md`.** Treat the base ROM as strictly read-only.
2. **All changes must be reproducible code/patches** in `patches/` registered in `patches/manifest.py` and built via `tools/build.py` into `build/` (with automatic Genesis checksum recalculation at `$018E`). No ad-hoc manual hex edits.
3. **Verify the full patched ROM before handoff.** This project ships as one complete rework ROM (all patches enabled; user choices live in the in-game Options Menu). Do **not** spend effort QA'ing stock ROM or partial patch-subset builds. Every change to patches/tools must pass `python3 tools/build.py --verify`, targeted `python3 tools/qa_suite.py --filter <affected>` (or full `python3 tools/qa_suite.py` for critical fixes, shared-hook changes, new features, and milestone handoffs), and promote any new feature or bug repro into a permanent assertion in `tools/qa_harness.lua`.
4. **Periodic meta-review.** Every 3–5 completed fixes (or when a workflow feels clunky), review `AGENTS.md`, `STATUS.md`, `docs/PROCESS.md`, `docs/QA_PLAN.md`, and `.agents/skills/` to prune stale info, tighten procedures, or extract/cull skills.

## Mandatory Task Completion Checklist (Definition of Done)
**Do NOT finish any task or hand off to the user/next agent until every applicable box is done:**
- [ ] **Verified (Full Patched ROM):** If any patch or tool changed, `python3 tools/build.py --verify` passed (exit code 0) and required `python3 tools/qa_suite.py` checks passed (targeted `--filter` for scoped tweaks; full suite for critical fixes, shared hooks, new features, and user handoffs).
- [ ] **Regression Test Added:** Every bug fix or new feature has a permanent assertion in `tools/qa_harness.lua` (never leave reproducers only in `/tmp/`).
- [ ] **Bugs Doc Updated:** Removed fixed bugs from [docs/BUGS.md](docs/BUGS.md) (keep it open-bugs-only, no historical log; add any newly discovered issues or concise reusable pitfalls).
- [ ] **Memory Map Updated:** Every newly confirmed ROM routine, RAM address, or hardware/state finding is recorded in [docs/MEMORY_MAP.md](docs/MEMORY_MAP.md) with `[verified]` or `[hypothesis]` tags.
- [ ] **README Updated:** After adding, removing, or materially changing a user-visible feature/patch, updated [README.md](README.md).
- [ ] **Design Updated:** Checked off completed items and recorded tunable constants / decisions in [docs/DESIGN.md](docs/DESIGN.md).
- [ ] **Status Updated:** Updated [STATUS.md](STATUS.md) with current phase, latest build details, and an unambiguous **Next Up** section for the next agent (keeping `STATUS.md` concise — detailed history belongs in `docs/DESIGN.md`).
- [ ] **Skills / Process Checked:** If a new repeatable workflow or gotcha was proven, updated the corresponding skill in `.agents/skills/`.
