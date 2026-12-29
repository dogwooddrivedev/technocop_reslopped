# Project Status — Technocop-Reslopped

> **Handoff rule:** Keep this file concise and current before ending a session or switching milestones so any cold-start agent can pick up immediately. Detailed per-patch design and tuning history lives in [docs/DESIGN.md](docs/DESIGN.md). See [AGENTS.md](AGENTS.md) for the Mandatory Task Completion Checklist.

## Current Phase
**Phase 3: Polish, Cleanup & Bugfixes (Single Shipping Rework ROM)**

## Environment & Tooling
- **Base ROM:** `Technocop (USA).md` — Verified clean (512 KB, CRC32 `7459AD06`, Checksum `0xCA06` MATCH). **Strictly read-only.**
- **Emulator (Agent & User Playtest):** MAME `0.289` installed via Homebrew. Agent runs headlessly inside sandbox at ~9x–13x real-time using `/tmp/mame_technocop_*`; user playtests interactively in MAME (keeping local `cfg/`/`nvram/` gitignored).
- **Verification Harness:** `tools/verify.py` + `tools/mame_verify.lua` (quick boot smoke check) + **Automated Multi-Tier QA Suite** (`tools/qa_suite.py` + `tools/qa_harness.lua` + `docs/QA_PLAN.md`, 43 automated tests on the full patched ROM across Tiers 0–6 with continuous Tier 1 68000 exception/SP/freeze/SAT/pickup/PSG/VDP invariant monitors, IPS round-trip verification, all in-game Options Menu modes, full 22-stage sweep `1D`–`11F`, deep gameplay & bugfix checks, and end-to-end Stage 1 Boss → Stage 2, Game Over → Starfield → Restart, and Stage 11 Ending).
- **Build/Patch Pipeline:** `tools/build.py` + `tools/rom_lib.py` + `patches/manifest.py` — Base CRC check, 22 modular patches with `expected=` guards & conflict detection, `m68k-elf-as` code-cave assembler (`assemble_m68k()` / `alloc_asm()` / `write_asm()`), `capstone` disassembly helper, auto-1MB expansion, automatic Genesis checksum recalculation (`$018E`), RLE-compressed `.ips` generation, and `--verify` flag.
- **Assembler & Disassembler:** `m68k-elf-binutils` 2.47 (`m68k-elf-as`, `m68k-elf-ld`, `m68k-elf-objcopy`, `m68k-elf-objdump`) + Python `capstone`.
- **Version Control:** Git repo initialized (`.gitignore` excludes `Technocop (USA).md`, `build/*` except tracked `build/Technocop-Reslopped.ips`, and interactive MAME `cfg/`/`nvram/`/`snap/`/`sta/`).
- **Skills Installed:** `.agents/skills/{mame-verify,rom-patch-build,m68k-re,commit-and-push}/SKILL.md`

## Current Build
- **`build/Technocop-Reslopped.md`** — **22 patches applied** (all patches in `patches/manifest.py`; player choices live in the in-game Options Menu: `TIME LIMITS`, `GUN RELOAD`, `LEVEL 1D..11F`), 1 MB expanded (`1,048,576` bytes), checksum `0x478C`, CRC32 `0x44B27E4D`, IPS `64,932` bytes.
- **Recent Fixes (2026-12-28 – 2026-12-29):** *(See [docs/DESIGN.md](docs/DESIGN.md) for the full 22-patch feature & tuning log.)*
  - **Pause Entry Split-Second Upper-Right Glitch Fix (`patches/pause_minimap.py`, 2026-12-29):** Refactored pause entry into a two-VBlank atomic sequence so VRAM `$F000..$F003` (live HScroll) is never overwritten before `VDP Reg 18` flips from `$8F` to `$80`.
  - **3+ Floor Elevator Upper-Floor Tile Corruption Fix (`patches/onfoot_start_hint.py`, 2026-12-29):** Replaced `$FF68F2` scratch buffer (which clobbered live decompressed building visual tiles!) with zero-RAM direct `$07F806 -> $C00000` (VRAM `$F120`) streaming + added `$FF68F2..$FF6C71` integrity check in `t4_9_elevator_3floor_hint`.
  - **Standing Hurtbox Stale `$FF253E` Fix (`snappy_hold_duck.py`, `duck_under_throws.py`, `onfoot_bugfixes.py`, 2026-12-28):** Cleared `$FF253E` on Down-release stand-up (`$02ECDC`) and gated crouch-shoot hurtbox checks on `$FF2544 != 0` + regression check in `t4_8`.
  - **Stage 2+ Driving Pull-Out Residual Speed Fix (`driving_arrival_polish.py`, `driving_bugfixes.py`, 2026-12-28):** Synced `$FF1648` decel with auto-brake to a full 0 MPH halt before pull-over and cleared `$FF163C`/`$FF1644`/`$FF1648`/`$FF1650`/`$FF1654` on every driving stage init (`$0255BE`).

## Active Backlog (High-Level)
- [x] Core reverse engineering & RAM/ROM map ([docs/MEMORY_MAP.md](docs/MEMORY_MAP.md)).
- [x] Modular build pipeline (`tools/build.py`, `tools/rom_lib.py`) & headless MAME QA suite (`tools/qa_suite.py`, `tools/qa_harness.lua`).
- [x] All 22 baseline gameplay, presentation, and stock-bugfix patches implemented ([docs/DESIGN.md](docs/DESIGN.md)).
- [ ] Fix verified QA bugs tracked in [docs/BUGS.md](docs/BUGS.md) (**BUG-01..BUG-07**) and add permanent regression assertions to `tools/qa_harness.lua`.
- [ ] Final full-suite QA pass & user playtest sign-off on the complete rework build.

## Latest Playtest Feedback
- **2026-12-29 (Playtest 13 — Pause entry glitch):** Fixed split-second upper-right garbled tiles on pause entry (`pause_minimap.py`).
- **2026-12-29 (Playtest 12 — Elevator tile corruption):** Fixed permanent checkerboard tiles on upper building floors after first 3+ floor elevator (`onfoot_start_hint.py`).
- **2026-12-28 (Playtest 11 — Standing hurtbox):** Fixed stale `$FF253E` making standing TC immune to projectiles/hand weapons after crouched shots (`snappy_hold_duck.py`, `duck_under_throws.py`, `onfoot_bugfixes.py`).
- **2026-12-28 (Playtest 10 — Stage 2 pull-out road scroll):** Fixed residual `$FF1648` speed leaking from Stage 1 pull-over into Stage 2 reverse pull-out (`driving_arrival_polish.py`, `driving_bugfixes.py`).
- **2026-12-13 – 2026-12-21 (Playtests 1–9):** User approved snappy hold-to-duck, snappy shooting, animated reload + PSG SFX, Net Gun `"THWIP!"` SFX, duck under throws + 10 px damage knockback, driving arrival/start polish, building-exit camera shift, and initial deadzone feel. *(Full 22-patch suite awaiting post-bugfix playtest.)*

## Meta-Review Log
- **2026-12-13:** Initial workspace, docs, verification harness, build pipeline (`m68k-elf-binutils`, `capstone`, IPS RLE), and core skills (`mame-verify`, `rom-patch-build`) established.
- **2026-12-16:** Full debug/cleanup audit (Passes A/B/C): extracted `m68k-re` skill, relocated PSG pointer `$FF0068 -> $FF2640`, added `onfoot_bugfixes.py` & `driving_bugfixes.py`.
- **2026-12-20:** Reconciled doc/docstring drift across `README.md`, `AGENTS.md`, `STATUS.md`, `docs/DESIGN.md`, `docs/MEMORY_MAP.md`, and skills.
- **2026-12-29:** Verified all 7 entries in `docs/BUGS.md` (disassembly + all 22 decoded maps + MAME repros), formalized **single-shipping-ROM QA rules** (full patched ROM + all in-game Options Menu modes; no stock-ROM or patch-subset QA; mandatory permanent `qa_harness.lua` regression tests), retired obsolete build-time `no_reload.py` / `--reload-mode` / `T0.4` (superseded by Options Menu `GUN RELOAD: AUTOMATIC | NONE`), pruned stale build-history bloat from `STATUS.md`, and updated `AGENTS.md`, `docs/PROCESS.md`, `docs/QA_PLAN.md`, `docs/MEMORY_MAP.md`, `docs/DESIGN.md`, and all 4 skills.
- **Next scheduled review:** After BUG-01..BUG-07 are fixed and playtested.

## Next Up (For Incoming Agent)
1. Fix the verified bugs logged in [docs/BUGS.md](docs/BUGS.md) on the full shipping ROM — **BUG-01** (critical `$FF2700` Stage 2+ driving Tick-1 crash/corruption, organically reachable via tile 12 in Stages 6F–11F), **BUG-02** (high early-Start options menu Palette 3 black/flash), **BUG-03** (medium 1-frame unpause sprite vanish; use solid-black `$B000` cover, not live mini-map), **BUG-04** (medium `2D` + all `#F` `1F..8F` upgrade counter `$FF17A2` off-by-one), plus polish items **BUG-05..07** — adding permanent regression assertions for each in `tools/qa_harness.lua`.
2. Run full `python3 tools/qa_suite.py` (43+ tests, 100% PASS) + visual snapshot inspection, then hand off for user playtest of the complete 22-patch rework build.
3. Optional lower-priority stock quirks (only if desired after playtest): Z80 PCM bus-grant polling at `$025072`, one-hit-kill boss handler `$030C8A`, asymmetric right-wall fire block `$02F052`, or whether Net Gun ammo `$FF179E` should stay infinite as in stock.
4. Complete the **Mandatory Task Completion Checklist** in [AGENTS.md](AGENTS.md) before finishing!
