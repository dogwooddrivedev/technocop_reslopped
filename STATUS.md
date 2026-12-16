# Project Status — Technocop-Reslopped

> **Handoff rule:** Always keep this file current before ending a session or switching milestones so any agent can pick up immediately. See `AGENTS.md` for the Mandatory Task Completion Checklist.

## Current Phase
**Phase 3: Polish, Cleanup & Stock ROM Bugfixes**

## Environment & Tooling
- **Base ROM:** `Technocop (USA).md` — Verified clean (512 KB, CRC32 `7459AD06`, Checksum `0xCA06` MATCH). **Strictly read-only.**
- **Emulator (Agent & User Playtest):** MAME `0.289` installed via Homebrew. Agent runs headlessly inside sandbox at ~9x–13x real-time using `/tmp/mame_technocop_*`; user playtests interactively in MAME (keeping local `cfg/`/`nvram/` gitignored).
- **Verification Harness:** `tools/verify.py` + `tools/mame_verify.lua` — Verified working (checks Genesis checksum, boots past title screen to Stage 1 driving, detects CPU+RAM freezes/hangs, supports `--watch`, `--watch-changes`, `--watch-range`, `--scenario` input scripts, and headless PNG snapshots in `build/verify_snaps/`).
- **Build/Patch Pipeline:** `tools/build.py` + `tools/rom_lib.py` + `patches/manifest.py` — Verified working (base CRC check, modular patches with expected-byte guards & conflict detection, `m68k-elf-as` code-cave assembler via `assemble_m68k()` / `alloc_asm()` / `write_asm()`, `capstone` disassembly helper, free-space allocator with auto-1MB expansion, automatic Genesis checksum recalculation, RLE-compressed `.ips` generation, and `--verify` flag).
- **Assembler & Disassembler:** `m68k-elf-binutils` 2.47 (`m68k-elf-as`, `m68k-elf-ld`, `m68k-elf-objcopy`, `m68k-elf-objdump`) + Python `capstone` installed.
- **Version Control:** Git repo initialized (`.gitignore` excludes `Technocop (USA).md`, `build/`, and interactive MAME `cfg/`/`nvram/`/`snap/`/`sta/`).
- **Skills Installed:**
  - `.agents/skills/mame-verify/SKILL.md`
  - `.agents/skills/rom-patch-build/SKILL.md`
  - `.agents/skills/m68k-re/SKILL.md`
  - `.agents/skills/commit-and-push/SKILL.md`

## Current Build
- `build/Technocop-Reslopped.md` — **14 patches applied** (`snappy_hold_duck`, `snappy_shoot`, `tighter_scroll_deadzone`, `shoot_while_walking`, `animated_reload`, `realtime_mission_timer`, `unlimited_stamina`, `magnum_ammo_meter`, `driving_arrival_polish`, `driving_start_polish`, `dedicated_weapon_buttons`, `onfoot_start_hint`, `duck_under_throws`, `damage_feedback`; `no_reload` preserved as an instant quick-switch via `python3 tools/build.py --reload-mode unlimited` or `patches/manifest.py`), 1 MB expanded (`1,048,576` bytes), checksum `0x1CC1`, CRC32 `0x0F83A267`, IPS `4,111` bytes. Verified passing via `python3 tools/build.py --verify` + 32-combo build matrix + targeted headless MAME Pass A behavioral suite.
- **Pass B & Pass A Cleanup Completed (2026-12-16):**
  - Relocated `RAM_PSG_SFX_PTR` from `$FF0068` (clobbered by intro starfield `$034420` after Game Over!) to `$FF2640` and added `$032E3E` reset PSG mute in `tools/psg_sfx.py`.
  - Cleared `damage_feedback` scratch RAM (`$FF0048`/`$FF004C`) on on-foot init (`$02AA10`) and `driving_start_polish` hint-layout bit on driving start (`$028D4C`).
  - Fixed `animated_reload` queued-10th-shot timer hold (`$FF179C = 11` held until `$FF2540`/`$FF2542`/`$FF258C == 0`), `onfoot_start_hint` full register saves, `snappy_hold_duck` vestigial `$02EA38` write, `dedicated_weapon_buttons` crouched/reloading C guard, and `magnum_ammo_meter` config decoupling.
  - Cleaned `tools/rom_lib.py` (bounds checks, dead attr), `tools/build.py`, `tools/verify.py` (recursive PNG cleanup), docs/comments, `build/sfx_dump/`, `build/verify_snaps/genesis/`, and stale `remotes/public/main`; extracted `.agents/skills/m68k-re/SKILL.md`.

## Active Backlog (High-Level)
- [x] Capture initial playtest notes in [docs/DESIGN.md](docs/DESIGN.md).
- [x] Build MAME headless verification & input-injection harness (`tools/verify.py`, `tools/mame_verify.lua`) and create `.agents/skills/mame-verify/SKILL.md`.
- [x] Build modular ROM patcher (`tools/build.py`, `tools/rom_lib.py`, `patches/manifest.py`) and create `.agents/skills/rom-patch-build/SKILL.md`.
- [ ] **NEXT:** Reverse-engineer and map remaining core RAM addresses & 68000 routines in [docs/MEMORY_MAP.md](docs/MEMORY_MAP.md):
  - [x] Controller input polling (`$000402` / `$A10003` -> `$FF161A`, `$FF161C`, `$FF161E`)
  - [x] Side-scroller entry (`$FF174C` pull-over flag -> `$028F5E` -> `$0332DA` -> `$033428`)
  - [x] On-foot crouch/stand state machine & timing (`$02EA20`, `$02EC46`, `$FF251A`/`$FF251C`, 15 FPS / 4 VBlanks per tick, 4 frames / 3 transition frames each way)
  - [x] Confirm on-foot shooting draw/fire/holster timing (`$02F186`–`$02F5F2`: 3 draw + 2 fire + 3 holster standing; 2–5 draw + 2 fire crouched)
  - [x] On-foot Magnum ammo & reload system (`$02F052`/`$02F0E0`, `$FF17A0` 10-round mag, `$FF179C` 20-tick lockout, `$033570` countdown, `$02B1EC`/`$032592` HUD ticker, `$00083C` dynamic metasprite loader)
  - [x] On-foot walk, scroll, dive-roll/jump (`$02EE8C`, `$02B8C6`, `$02ED04`, `$FF2570`, `$FF2576` stamina, `$065272` metasprite Piece 0/1 layout, `$000310` dynamic `$01A4` boot checksum)
  - [x] Side-scroller & driving mission timers (`$02A4A2` master table for all 11 missions, `$02FA0C`/`$FF264C` on-foot 3× -> 1× real time, `$027BB8`/`$FF17B6` driving 5× real time)
  - [x] Driving arrival, distance-to-crime, & auto-pullover state machine (`$0256E0`, `$0272FE`, `$029B12`, `$0279F0`/`$FF17C8`, `$029052`/`$FF166A`/`$FF1668`, `$028F5E`/`$FF174C`)
  - [x] On-foot player damage, death collapse, and enemy projectile/throw collision (`$02F972`/`$FF25AE`, `$02F89E`/`$FF254E`/`$FF2550`/`$FF2552`, `$02DEBA`/`$02E070`/`$FF290C`, `$02D084`)
- [x] Implement & verify first batch of modular patches in `patches/` targeting all baseline playtest notes in [docs/DESIGN.md](docs/DESIGN.md).
- [x] Extract proven 68k reverse-engineering workflow into `.agents/skills/m68k-re/SKILL.md`.
- [x] Complete full debug/clean-up audit: Pass B (docs/skills/workspace) & Pass A (patch safety & tooling hygiene) — see temporary tracker [docs/AUDIT_TODO.md](docs/AUDIT_TODO.md).
- [ ] **NEXT:** Pass C — implement stock ROM bugfix patch(es) (`onfoot_bugfixes.py`, `driving_bugfixes.py`) from [docs/AUDIT_TODO.md](docs/AUDIT_TODO.md), then delete `docs/AUDIT_TODO.md`.

## Latest Playtest Feedback
- **2026-12-16 (Playtest 8 — `dedicated_weapon_buttons` Net SFX):** User noticed pressing C played the Magnum gunshot SFX (vanilla `$02F4EA..$02F50A` reused muzzle flash + SFX `#$12` for both weapons) and requested no muzzle flash + a `"THWIP!"` SFX. Implemented & verified in MAME.
- **2026-12-16 (Playtest 7 — `animated_reload`):** User approved the 0.67s animated reload (feet locked to ground, run/duck support) and custom 60 Hz SN76489 PSG `"CHK-CHIK!"` SFX tuned to 20% volume (`PSG_ATTEN_OFFSET = 7`, -14 dB); `no_reload` kept as instant quick-switch (`--reload-mode unlimited`).
- **2026-12-16 (Playtest 6 — `duck_under_throws` + `damage_feedback`):** User approved both fixes overall and requested reducing knockback to `10` px (tuned to `2 × 5` px).
- **2026-12-15 (Playtest 5 — `driving_start_polish`):** User approved the 30 MPH auto-accel + 3-line control hint overlay (`UP TO ACCELERATE / DOWN TO BRAKE / B TO FIRE CANNON`) and requested dedicated on-foot weapon buttons (B = Magnum, C = Net Gun).
- **2026-12-15 (Playtest 4 — `tighter_scroll_deadzone`):** User approved the super-tight centered deadzone (`145..147` / `$91..$93`, ±16 px around true screen center) with the far-left map edge fallback.
- **2026-12-14 (Playtest 3 — `driving_arrival_polish`):** User confirmed the 1.33s lead-in, clean `00.0` distance countdown, and snappier auto-brake/pull-over feel way better.
- **2026-12-14 (Playtest 2 — `no_reload`):** User confirmed unlimited shooting works well; asked to note revisiting reloading later (perhaps as a toggleable option vs. unlimited shooting).
- **2026-12-13 (Playtest 1 — `snappy_hold_duck` + `snappy_shoot`):** User confirmed both fixes feel good.
- **2026-12-13 (Vanilla baseline):**
  - Unclear that you can pull over to enter the initial side-scrolling level.
  - Duck and stand animations should be instant.
  - Shooting animation should be instant.
  - Duck should be hold Down, release to stand.
  - Side-scroller timer seems fast — questioning whether a timer is needed at all.

## Meta-Review Log
- **2026-12-13:** Initial workspace structure, `AGENTS.md`, `STATUS.md`, `docs/`, verification harness, modular build pipeline, and first two skills (`mame-verify`, `rom-patch-build`) created and verified. Added Mandatory Task Completion Checklist to `AGENTS.md` and `docs/PROCESS.md`.
- **2026-12-13 (Setup review):** Installed `m68k-elf-binutils`, added `assemble_m68k()` / `alloc_asm()` / `write_asm()` + `capstone` helper and IPS RLE compression in `tools/rom_lib.py`, added `--watch-changes` / `--watch-range` and CPU+RAM freeze detection in `tools/mame_verify.lua`, ignored interactive MAME `cfg/`/`nvram/`, and initialized git repo.
- **2026-12-16 (Full debug/cleanup audit & meta-review):** Completed Passes B & A (docs/MEMORY_MAP/comments/workspace cleanup, extracted `.agents/skills/m68k-re/SKILL.md`, fixed critical Game Over starfield `$FF0068` PSG bug by moving to `$FF2640` + `$032E3E` mute, fixed reload double-tap hold, scratch RAM init clears, register saves, and tooling hygiene). Remaining Pass C stock ROM bugfixes tracked in temporary [docs/AUDIT_TODO.md](docs/AUDIT_TODO.md).
- **Next scheduled review:** After Pass C stock ROM bugfixes and next playtest cycle.

## Next Up (For Incoming Agent)
1. **Pass C (Stock ROM Bugfixes):** Confirm scope with user and implement stock ROM bugfix patch(es) tracked in [docs/AUDIT_TODO.md](docs/AUDIT_TODO.md) (`onfoot_bugfixes.py` and `driving_bugfixes.py`), verify in headless MAME, then delete temporary `docs/AUDIT_TODO.md`.
2. Get playtest feedback on `magnum_ammo_meter`, `dedicated_weapon_buttons` (Net Gun no-flash + PSG `"THWIP!"`), `onfoot_start_hint`, driving timer durations, `shoot_while_walking`, `realtime_mission_timer`, and `unlimited_stamina`.
3. Remember to complete the **Mandatory Task Completion Checklist** in [AGENTS.md](AGENTS.md) before finishing!
