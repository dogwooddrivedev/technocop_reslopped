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
- **Version Control:** Git repo initialized (`.gitignore` excludes `Technocop (USA).md`, `build/*` except tracked `build/Technocop-Reslopped.ips`, and interactive MAME `cfg/`/`nvram/`/`snap/`/`sta/`).
- **Skills Installed:**
  - `.agents/skills/mame-verify/SKILL.md`
  - `.agents/skills/rom-patch-build/SKILL.md`
  - `.agents/skills/m68k-re/SKILL.md`
  - `.agents/skills/commit-and-push/SKILL.md`

## Current Build
- `build/Technocop-Reslopped.md` — **20 patches applied** (`snappy_hold_duck`, `snappy_shoot`, `tighter_scroll_deadzone`, `shoot_while_walking`, `animated_reload`, `realtime_mission_timer`, `unlimited_stamina`, `magnum_ammo_meter`, `driving_arrival_polish`, `driving_start_polish`, `hydraulic_wheel_rams`, `dedicated_weapon_buttons`, `onfoot_start_hint`, `duck_under_throws`, `damage_feedback`, `onfoot_bugfixes`, `driving_bugfixes`, `title_reslopped`, `options_menu`, `stage1_boss_behavior`; `no_reload` preserved as a build-time switch via `python3 tools/build.py --reload-mode unlimited`), 1 MB expanded (`1,048,576` bytes), checksum `0x61E3`, CRC32 `0xAE7C3444`, IPS `18,314` bytes. Verified passing via `python3 tools/build.py --verify` + headless MAME visual comparison of raised thrown projectiles (`-10` px) clearing crouched Technocop's head while lining up with his standing head.
- **Raised Thrown Projectile Height Completed (2026-12-23):** Updated `patches/duck_under_throws.py` (`THROWN_PROJ_Y_SHIFT = -10` at `$02D2BC` and `$02D458`, `#$000F` -> `#$0005`) so flat thrown objects (types `0`/`1`/`2`) fly at `Y = 71` instead of `Y = 81`, visually sailing cleanly above crouched Technocop's hair (`Y = 76+`) while still lining up squarely with his standing head (`Y = 68..79`); lobbed grenades (`$02D48C`), wall turrets (`$02DC48`), and landmines (`$030016`) remain untouched.
- **First 3+ Floor Elevator Hint Completed (2026-12-22):** Extended `patches/onfoot_start_hint.py` (`$0309B4` hook) to scan the elevator shaft `(a3)..$4(a3)` for intermediate stop tiles (`(word >> 9) == 4`) and show `"HOLD L/R TO EXIT ELEVATOR"` for `4.00s` (`60` ticks) once per playthrough (`$FF004B` bit 2), moving the on-foot hint draw hook to `$0336A6` so SAT reversal always renders hints on top of elevator/player sprites.
- **Stage 1-Only Control Hints Completed (2026-12-22):** Gated custom control-hint overlays in `patches/driving_start_polish.py` and `patches/onfoot_start_hint.py` to Stage 1 (`$FF1734 == 1`, `HINT_STAGE_ONLY = 1`) while keeping 30 MPH auto-accel on every driving stage and preserving all stock ROM upgrade banners (`$028DC2`).
- **Hydraulic Wheel Rams Side-Shove Completed (2026-12-22):** Added `patches/hydraulic_wheel_rams.py` hooking `$026B78` (`driving_car_collision`) so side collisions (`$15(a1) != 0`) with `$FF1684 != 0` apply `24` units instant knock-away (`$2(a1)`) + `44` units/tick minimum outward velocity (`$a(a1)`) while dampening player lateral bounceback (`$FF1654 >> 2`).
- **Stage 5 On-Foot Timer +30s Completed (2026-12-22):** Updated `ONFOOT_MISSION_TIMES[5]` in `patches/realtime_mission_timer.py` from `2:30` to `3:00` (Mike Metak).
- **Turn While Crouched & Firing Completed (2026-12-21):** Extended `shoot_fire_walk_hook` (`$02F478`) in `patches/shoot_while_walking.py` so pressing Left/Right while crouched-shooting (`$FF253E != 0`) immediately syncs `$FF2528`/`$FF2582` and swaps the L/R shoot/holster/muzzle tables (`$FF2592..$FF259E`, `$FF2584/$FF2588`) to match `$FF254C` (working cleanly alongside the 60% look-ahead camera).
- **Crouched Net Gun Completed (2026-12-21):** Updated `patches/dedicated_weapon_buttons.py` (`ALLOW_CROUCH_NET = True`) to NOP vanilla's crouched-net stand-up abort at `$02F06E..$02F08D`, remove the `$FF251A` crouch guard in `.want_net`, and change the `$FF2542` mid-shot guard from `beq`/`bne` to signed `ble`/`bgt` so B↔C follow-up shots work immediately during ready stance (`$FF2542 = -1/-2`).
- **60% Directional Look-Ahead Camera Completed (2026-12-21):** Upgraded `patches/tighter_scroll_deadzone.py` to keep 60% of the screen (`192` px) in front of Technocop (`TARGET_X_RIGHT = 112`, `TARGET_X_LEFT = 180`), hooking `$02B8DA` (`onfoot_scroll_update`) so turning around while standing still or crouched immediately slides the camera smoothly (`PAN_MAX_SPEED = 12` px/tick, `WALK_SCROLL_MAX = 15` px/tick) while keeping `$FF1764` and `$FF0054` pixel-locked to the ground.
- **Boss-Encounter Timer Freeze Completed (2026-12-21):** Updated `patches/realtime_mission_timer.py` (`$02F9E4` hook, `FREEZE_TIMER_ON_BOSS_LOCATED = True`) to freeze the on-foot wrist timer as soon as the boss is encountered (`$FF1798 != 0`), keeping the frozen remaining time displayed instead of ticking down pointlessly during the boss fight and exit.
- **Stage 1 Boss Behavior Completed (2026-12-21):** Added `patches/stage1_boss_behavior.py` — relocates `$065272` sprite pointer table (`$02ABE0`/`$02AD40`) to append 7 custom 4bpp Palette 3 metasprites (`$018F..$0195`: 3-frame sprint left, 2-frame shivering cower, 2-frame hands-up surrender) and hooks `$0305A4..$0305C3` so Dan Butch sprints left to the far wall after pushing the barrel, cowers shivering (`0.80s` min), and turns right with hands raised as Technocop approaches (`112` px).
- **Building-Exit Camera Shift & Smooth Catch-Up Completed (2026-12-21):** Updated `patches/tighter_scroll_deadzone.py` (and shared helper in `patches/shoot_while_walking.py`) to shift the restored outdoor camera `-4` tiles (`-64` px) on building exit (`$02AAD0`) instead of subtracting `$40` from `player_x`, and added gentle `+3` px/tick camera catch-up (`11` px/tick when `>= 16` px past deadzone, disabled at far-left map edge) so off-center spawns and knockback glide smoothly back to screen center.
- **Title Screen Options Overlay Completed (2026-12-20):** Added `patches/options_menu.py` and wired runtime option words (`$FF0068` `opt_time_limit`, `$FF006A` `opt_reload_mode`) into `realtime_mission_timer.py` and `animated_reload.py`. Pressing Start on the title screen opens a compact 24×11-tile (`192×88` px) Technocop cyber-HUD overlay (`> START`, `TIME LIMITS: ADJUSTED | ORIGINAL | OFF`, `GUN RELOAD: AUTOMATIC | NONE`) using Technocop's native 4×7 HUD font (`$001406`, 2 chars/tile) on Plane A (`$C000`, Palette 0 frame + Palette 3 RE-SLOPPED neon-pink selection highlights) with PSG menu blips.
- **Title Screen "RE-SLOPPED" Wordmark Completed (2026-12-19):** Added `patches/title_reslopped.py` — shifts `TECHNOCOP` `(-8, -10)` px and flashes a custom 8×-supersampled, anti-aliased & Bayer-dithered 12-color neon-pink `"RE-SLOPPED"` wordmark onto the bottom-right `0.30s` after the title screen fades in (verified in MAME across pre-flash, white flash peak, settled neon pink, and Start fade-out).
- **Pass C Stock ROM Bugfixes Completed (2026-12-16):** Added `patches/onfoot_bugfixes.py` (10 toggleable stock bugfixes: Magnum raycast clobber & symmetric ±32 px/tick bullets, landmine NULL `$FF2572`/`d7`/OOB fix, explosion `ext.l` & roll/elevator/death guards, double-death guard, respawn state clear + 2.0s i-frames, wounded-enemy attack-cooldown floor, SAT 80-sprite cap & zero-sprite crash guard, attack-type-2 crouch-shoot check, 0-lives HUD pip typo, and pickup array 40-entry cap) and `patches/driving_bugfixes.py` (32-bit speed delta `cmp.l`/`neg.l` and Wheel Rams lateral mass `#$266A`). Removed temporary `docs/AUDIT_TODO.md`.

## Active Backlog (High-Level)
- [x] Capture initial playtest notes in [docs/DESIGN.md](docs/DESIGN.md).
- [x] Build MAME headless verification & input-injection harness (`tools/verify.py`, `tools/mame_verify.lua`) and create `.agents/skills/mame-verify/SKILL.md`.
- [x] Build modular ROM patcher (`tools/build.py`, `tools/rom_lib.py`, `patches/manifest.py`) and create `.agents/skills/rom-patch-build/SKILL.md`.
- [x] Reverse-engineer and map core RAM addresses & 68000 routines in [docs/MEMORY_MAP.md](docs/MEMORY_MAP.md):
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
- [x] Complete full debug/clean-up audit: Pass B (docs/skills/workspace), Pass A (patch safety & tooling hygiene), and Pass C (stock ROM bugfixes: `onfoot_bugfixes.py`, `driving_bugfixes.py`).

## Latest Playtest Feedback
- **2026-12-21 (Playtest 9 — Building-exit view-ahead):** User noticed exiting the building in Stage 1 on-foot placed Technocop very close to the left screen edge, reducing view-ahead distance. Fixed in `patches/tighter_scroll_deadzone.py` (+ shared `rom.scroll_delta_fn` in `shoot_while_walking.py`) by shifting the outdoor camera `-4` tiles at `$02AAD0` instead of `subi.w #$40, $ff1764.l` and adding `+3` px/tick smooth camera catch-up. Verified in headless MAME.
- **2026-12-16 (Playtest 8 — `dedicated_weapon_buttons` Net SFX):** User noticed pressing C played the Magnum gunshot SFX (vanilla `$02F4EA..$02F50A` reused muzzle flash + SFX `#$12` for both weapons) and requested no muzzle flash + a `"THWIP!"` SFX. Implemented & verified in MAME.
- **2026-12-16 (Playtest 7 — `animated_reload`):** User approved the 0.67s animated reload (feet locked to ground, run/duck support) and custom 60 Hz SN76489 PSG `"CHK-CHIK!"` SFX tuned to 20% volume (`PSG_ATTEN_OFFSET = 7`, -14 dB); `no_reload` kept as instant quick-switch (`--reload-mode unlimited`).
- **2026-12-16 (Playtest 6 — `duck_under_throws` + `damage_feedback`):** User approved both fixes overall and requested reducing knockback to `10` px (tuned to `2 × 5` px).
- **2026-12-15 (Playtest 5 — `driving_start_polish`):** User approved the 30 MPH auto-accel + 2-line control hint overlay (`UP/DOWN TO ACCELERATE/BRAKE` / `B TO FIRE CANNON`) and requested dedicated on-foot weapon buttons (B = Magnum, C = Net Gun).
- **2026-12-15 (Playtest 4 — `tighter_scroll_deadzone`):** User approved the super-tight centered deadzone (`145..147` / `$91..$93`, ~±14 px around true screen center) with the far-left map edge fallback.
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
- **2026-12-16 (Full debug/cleanup audit & meta-review):** Completed Passes B, A, and C (docs/MEMORY_MAP/comments/workspace cleanup, extracted `.agents/skills/m68k-re/SKILL.md`, fixed critical Game Over starfield `$FF0068` PSG bug by moving to `$FF2640` + `$032E3E` mute, hardened patch edge cases & tooling, added `onfoot_bugfixes.py` + `driving_bugfixes.py`, and removed temporary `docs/AUDIT_TODO.md`).
- **2026-12-20 (Docs & code hygiene pass):** Reconciled doc/docstring drift across `README.md` (grouped improvements vs. original-ROM bugfixes), `AGENTS.md`, `STATUS.md`, `docs/DESIGN.md`, `docs/MEMORY_MAP.md`, `.agents/skills/rom-patch-build/SKILL.md`, `tools/build.py`, and 7 patch module docstrings; added `$FF1684`, `$00045C`, `$000520`, and `$000638` to `docs/MEMORY_MAP.md`.
- **Next scheduled review:** After next major playtest cycle (~3–5 new fixes).

## Next Up (For Incoming Agent)
1. Get playtest feedback on the full 20-patch build (`hydraulic_wheel_rams` + `realtime_mission_timer` Stage 5 `3:00` + `tighter_scroll_deadzone` 60% directional look-ahead camera + `stage1_boss_behavior` + `options_menu` + `title_reslopped` + `onfoot_bugfixes`/`driving_bugfixes`).
2. Address any new playtest feel tweaks or lower-priority stock quirks (e.g., Z80 PCM bus-grant polling at `$025072`, one-hit-kill boss handler `$030C8A`, asymmetric right-wall fire block `$02F052`, or whether Net Gun ammo `$FF179E` should stay infinite as in stock).
3. Remember to complete the **Mandatory Task Completion Checklist** in [AGENTS.md](AGENTS.md) before finishing!
