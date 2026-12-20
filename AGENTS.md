# Technocop-Reslopped — Agent Guide

## Project Goal
Rework the Sega Genesis game **Technocop (USA)** into a genuinely fun, responsive, well-paced game by fixing its notorious issues (responsiveness, time limits, physics/feel, and other pain points).

**Division of labor:**
- **Agent:** Does all reverse engineering, 68000 disassembly, patching, automated MAME verification, and documentation maintenance.
- **User:** Sets direction and acts as the playtester for subjective feel. Keep the user's effort near zero — never hand them an unverified build.

## Start Every Session Here
1. Read [STATUS.md](STATUS.md) to see where the project stands, the latest playtest feedback, and what is **Next Up**.
2. Read [docs/MEMORY_MAP.md](docs/MEMORY_MAP.md) before investigating any ROM routine or RAM address so you never redo discovery work.
3. Read [docs/DESIGN.md](docs/DESIGN.md) for active playtest notes and feel targets.
4. Follow [docs/PROCESS.md](docs/PROCESS.md) and use the project skills in `.agents/skills/`:
   - `mame-verify` — headless MAME verification, input injection, RAM watching, and snapshots
   - `rom-patch-build` — authoring modular patches in `patches/` and building via `tools/build.py`
   - `m68k-re` — 68000 disassembly, ROM/RAM cross-referencing, and hook safety checks
   - `commit-and-push` — anonymized commit and push workflow

## Golden Rules
1. **Never modify `Technocop (USA).md`.** Treat the base ROM as strictly read-only.
2. **All changes must be reproducible code/patches** in `patches/` registered in `patches/manifest.py` and built via `tools/build.py` into `build/` (with automatic Genesis checksum recalculation at `$018E`). No ad-hoc manual hex edits.
3. **Verify before handoff.** Every build handed to the user must first pass `python3 tools/build.py --verify` (clean boot, reaches gameplay, no crashes/hangs, intended behavior verified via RAM/snapshots).
4. **Periodic meta-review.** Every 3–5 completed fixes (or when a workflow feels clunky), review `AGENTS.md`, `STATUS.md`, `docs/PROCESS.md`, and `.agents/skills/` to prune stale info, tighten procedures, or extract/cull skills.

## Mandatory Task Completion Checklist (Definition of Done)
**Do NOT finish any task or hand off to the user/next agent until every applicable box is done:**
- [ ] **Verified:** If any patch or tool changed, `python3 tools/build.py --verify` passed (exit code 0) and any targeted RAM/behavior check succeeded.
- [ ] **Memory Map Updated:** Every newly confirmed ROM routine, RAM address, or hardware/state finding is recorded in [docs/MEMORY_MAP.md](docs/MEMORY_MAP.md) with `[verified]` or `[hypothesis]` tags.
- [ ] **README Updated:** After adding, removing, or materially changing a patch, updated the patch list in [README.md](README.md).
- [ ] **Design Updated:** Checked off completed items and recorded tunable constants / decisions in [docs/DESIGN.md](docs/DESIGN.md).
- [ ] **Status Updated:** Updated [STATUS.md](STATUS.md) with current phase, latest build details, completed backlog items, and an unambiguous **Next Up** section for the next agent.
- [ ] **Skills / Process Checked:** If a new repeatable workflow was proven (e.g., 68k disassembly / RAM hunting), extracted or updated the corresponding skill in `.agents/skills/`.
