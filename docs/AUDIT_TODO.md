# Temporary Debug & Clean-Up Audit Tracker

> **TEMPORARY FILE:** Created to track Passes B, A, and C from the 2026-12-16 full project/ROM audit. Delete this file once all three passes are complete and verified.
>
> **Note from user:** Do NOT modify the intro sentence on line 3 of `README.md` — keep updating `README.md` normally as patches change.

---

## Pass B — Documentation, Skills & Workspace Cleanup *(DONE — 2026-12-16)*
- [x] Update `docs/MEMORY_MAP.md`:
  - Add RAM used by patches: `$FF0072`, `$FF0074`, `$FF250A`, `$FF2520`, `$FF2522`, `$FF256C`, `$FF2584..$FF259E`, `$FF2640`.
  - Add ROM routines called by patches: `$00064C` (VDP DMA), `$02578E`, `$02AA10`, `$02AF00`, `$032E3E` (game restart), `$034420` (intro starfield).
  - Add critical warning on `$FF0010..$FF060F` overlap with intro starfield `$034420`.
  - Record key audited stock ROM addresses/findings (`$02F634`, `$02FFDA`, `$02E274`, `$02C456`, `$02665A`/`$0266A6`, `$026B20`, `$0009BC`, `$025072`) so Pass C has zero re-discovery.
- [x] Fix stale comments / docstrings:
  - `patches/tighter_scroll_deadzone.py` line 35 (`~50% to ~25%` -> `145..147 / ~±14 px around screen center`)
  - `patches/driving_arrival_polish.py` line 14 (`(raw_Z - 120) / 15` -> `(raw_Z - 180) / 15`)
  - `patches/driving_start_polish.py` line 101 (`3-line` -> `2-line`)
  - `tools/mame_verify.lua` line 65 (`<= 8 bytes` -> `<= 12 bytes`)
  - `.agents/skills/rom-patch-build/SKILL.md` line 61 (removed stale `$000200` verification TODO; noted `$01A4` is verified dynamic)
- [x] Create `.agents/skills/m68k-re/SKILL.md` documenting our proven 68000 disassembly & RAM-hunting workflow.
- [x] Update `docs/PROCESS.md` (moved `m68k-re` from planned to current proven skills) and `STATUS.md` (phase, meta-review log, backlog, Next Up).
- [x] Workspace & git cleanup:
  - Removed `build/sfx_dump/` (37 leftover WAV files, ~2 MB).
  - Removed `build/verify_snaps/genesis/` (stale nested PNGs).
  - Pruned stale `refs/remotes/public/main` git ref.

---

## Pass A — Patch Safety, Edge Cases & Tooling Hygiene *(DONE & VERIFIED — 2026-12-16)*
- [x] **CRITICAL — `tools/psg_sfx.py` Game-Over starfield VBlank bug:**
  - Relocated `RAM_PSG_SFX_PTR` from `$FF0068` (inside starfield `$FF0010..$FF060F`) to `$FF2640` (unused scalar-block longword, cleared by boot `$00025C`, restart `$032E50`, and starfield exit `$03460C`).
  - Added `$032E3E` reset hook (`psg_reset_mute`) to clear `$FF2640` and mute all 4 PSG channels (`$9F/$BF/$DF/$FF` -> `$C00011`) on Game Over / Beat Game / soft-reset.
- [x] **Stale scratch RAM across stage transitions & soft-reset:**
  - `patches/damage_feedback.py`: clears `$FF0048` and `$FF004C` on every on-foot stage init (`$02AA10`).
  - `patches/driving_start_polish.py`: also `bclr #1, $FF004B` at `$028D4C` on driving stage start.
- [x] **`patches/animated_reload.py` queued-10th-shot timer hold:**
  - Sets `$FF179C = 11` (`RELOAD_ANIM_TICKS + 1`) and holds it at `11` while `$FF2540`/`$FF2542`/`$FF258C != 0` (bypassed if `$FF2552 != 0` dying), so all 10 reload animation ticks play cleanly even on rapid 9→10 double-taps or without `snappy_shoot`.
- [x] **`patches/onfoot_start_hint.py` register safety:**
  - Saves full `d0-d7/a0-a6` around `$028BE0`/`$00064C` in `cave_onfoot_init`, and `d0-d4/a0` around `$00098E` in `cave_onfoot_draw`.
- [x] **`patches/snappy_hold_duck.py` vestigial Up-flag (`$02EA38`):**
  - NOPed `$02EA38..$02EA40` (`move.w #$1, $ff251c.l`) while preserving door/elevator Up-masking at `$02EA46`.
- [x] **`patches/dedicated_weapon_buttons.py` crouched/reloading C guard:**
  - Guarded `.want_net` against `$FF251A != 0` (crouched) and `$FF179C != 0` (reloading) before setting `$FF257E = $FFFF`.
- [x] **`patches/magnum_ammo_meter.py` & `patches/manifest.py` decoupling/order:**
  - Exposed `rom.magnum_mag_size` and `rom.reload_anim_ticks` from `animated_reload` / `no_reload`; documented ordering in `patches/manifest.py`.
- [x] **Tooling cleanup:**
  - `tools/rom_lib.py`: removed dead `self.applied_patches`; added integer bounds validation in `write_u8`/`write_u16`/`write_u32`.
  - `tools/build.py`: removed redundant `sys.path.insert(0, str(ROOT / "tools"))`.
  - `tools/verify.py`: switched cleanup to `snap_dir.rglob("*.png")`.
- [x] **Verify Pass A:**
  - Full 32-build matrix: 0 failures.
  - `python3 tools/build.py --verify`: PASS (`checksum=0x1CC1`, `CRC32=0x0F83A267`, IPS `4,111` bytes).
  - Targeted headless MAME verification: confirmed `$FF0048`/`$FF004C` init clear, crouched C leaves `$FF257E == 0`, rapid double-tap 9→10 holds `rt=11` then steps `10..0` with 17-frame PSG SFX at `$FF2640`, and real on-foot Game Over → `$032E3E` → starfield (`$034476`, `SR=0x2000`) runs 80/80 clean frames with `$FF0068 == 0x00020000` untouched and `$FF2640 == 0`.

---

## Pass C — Stock ROM Bugfixes *(Queued after Passes B & A are confirmed)*

### Candidate 1: `patches/onfoot_bugfixes.py` (or split logically)
1. **[CRITICAL] Magnum bullet wall-raycast bug (`$02F634` + `$02E334`):**
   - `$02F634: move.w #$22, d1` clobbers muzzle X before `$02F65E` wall raycast (vanishing bullets when a wall is behind you facing right; shooting through solid walls facing left). Restore muzzle X from `-$10(a1)` before `$02F65E`.
   - `$02E334`: remove stray `addi.w #1, $8(a1)` making bullet speed asymmetric (+33 right vs -31 left).
2. **[CRITICAL] Landmine NULL map pointer (`$02FFDA`) + OOB Enemy Slot 0 overwrite (`$03001C`):**
   - Stop clearing `$FF2572 = 0` as a hacky boolean flag (`$02FFDA`); check `$02DEBA` slot allocation before writing `$1c(a1)` at `$03001C`.
3. **[CRITICAL] Grenade/mine explosion hitbox missing `ext.l` (`$02E274..$02E290`) + missing guards:**
   - Add `ext.l d0..d3` before 32-bit `aabb_overlap_1d` (`$026B8C`), and skip damage when `$FF2552` (dying), `$FF251E` (dive-rolling), or `$FF256C` (elevator) is non-zero.
4. **[HIGH] Wounded enemy infinite-spam attack cooldown (`$02C456..$02C45E`):**
   - `$02C456` runs `lsr.b #1, $f(a1)` every tick once wounded, zeroing the cooldown mask in 4 ticks. Fix so cooldown halves once (or floors at a sane minimum like `$07`).
5. **[HIGH] Death / respawn hygiene (`$02F972` / `$02F8FC`):**
   - Guard `$02F972` with `tst.w $ff2552.l; bne rts` (prevents double-life-loss).
   - On death/respawn (`$02F8FC`), clear stale `$FF251E` (roll), `$FF251A` (crouch), `$FF2540..$FF258C`/`$FF2570` (shoot state), and grant brief respawn i-frames (e.g. via `$FF004C`).
6. **[HIGH] SAT 80-sprite overflow cap (`$00083C`/`$00098E`) + zero-sprite crash guard (`$0009BC`):**
   - Cap `$FF160A` at 80 sprites to prevent corrupting `$FF059E` VRAM cache template; guard `$0009BC` against `$FF160C <= 1`.
7. **[OPTIONAL MEDIUM POLISH — confirm with user before including]:**
   - Asymmetric right-wall-only fire block (`$02F052..$02F06C`).
   - Attack-type-2 crouch check (`$02D022` checking `$FF251A` instead of `$FF253E`).
   - Lives HUD typo (`$02F850`: `d4 = 4` -> `0` so 0 lives blanks all 5 pips).
   - Pickup array cap (`$02E020`: cap at 40 entries so `$FF2BAC` can't overflow into `$FF2C9C`).

### Candidate 2: `patches/driving_bugfixes.py`
1. **[HIGH] 16-bit `cmp.w`/`neg.w` on 32-bit speed delta (`$02665A` & `$0266A6`):**
   - Change `$02665A` to `cmp.l d7, d1` and `$0266A6..$0266A8` to `neg.l d1; cmp.l d7, d1` to eliminate 1-frame speed snapping during hard braking/spinouts/collisions.
2. **[MEDIUM] Hydraulic Wheel Rams lateral mass typo (`$026B20`):**
   - Fix `#$253E` -> `#$266A` to match the other 3 collision denominators (`$026A44`, `$026A86`, `$026B62`).

### Noted Stock Quirks (Keep on radar, lower priority)
- Z80 bus-request race / VBlank re-entrancy in `$025072` (hardware/accuracy issue — careful testing needed before touching PCM mixer).
- Enemies attacking through walls within 47 px (`$02C1F6..$02C214`) — would need careful level-design verification.
- One-hit-kill boss handler (`$030D20..$030D44`) — verify which mission/boss uses `$030C8A` before changing.
- Unfinished Net Gun ammo (`$FF179E` never decremented in stock ROM) — verify whether infinite net ammo is actually preferred by the user!
