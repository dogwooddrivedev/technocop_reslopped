# Known Bugs & QA Findings Workfile — Technocop-Reslopped

> **Purpose:** Actionable tracking file for open bugs and polish items on the **complete shipping ROM** (all 22 patches enabled), discovered during the **2026-12-29 full QA pass** and independently verified against base ROM disassembly, all 22 decoded `$FF405A` object maps, and fresh headless MAME reproducers.
>
> **Scope note:** We ship one complete rework ROM (user-selectable choices live in the in-game Options Menu; we do not ship or QA partial patch subsets).
>
> **For incoming agents:** Check off items as they are fixed, add a permanent regression assertion to `tools/qa_harness.lua`, verify on the full patched ROM (`python3 tools/build.py --verify` + `python3 tools/qa_suite.py`), and follow the Mandatory Task Completion Checklist in `AGENTS.md`.

---

## Summary Checklist

- [x] **BUG-01 (CRITICAL):** Stage 2+ Driving Tick-1 RAM corruption / crash (`smashable_roadside_signs.py`) — **Fixed 2026-12-29**
- [x] **BUG-02 (HIGH):** Options Menu text renders pitch-black then flashes white on early title Start press (`options_menu.py` + `title_reslopped.py`) — **Fixed 2026-12-29**
- [x] **BUG-03 (MEDIUM):** 1-frame playfield sprite vanish on every on-foot unpause (`pause_minimap.py`) — **Fixed 2026-12-29**
- [x] **BUG-04 (MEDIUM):** Options Menu Level Select `2D` and all `#F` (`1F`–`8F`) stages delay car upgrades by 1 stage (`options_menu.py`) — **Fixed 2026-12-29**
- [x] **BUG-05 (LOW / POLISH):** Crouched-shot release stickiness (~350 ms) (`snappy_hold_duck.py` + `shoot_while_walking.py`) — **Fixed 2026-12-29**
- [x] **BUG-06 (LOW / POLISH):** Outdoor right-edge `.pan_right` missing `$08A0` clamp & building-exit facing pans right (`tighter_scroll_deadzone.py`) — **Fixed 2026-12-29**
- [x] **BUG-07 (LOW / POLISH):** Minor polish & cleanup items (`dedicated_weapon_buttons.py`, `realtime_mission_timer.py`) — **Fixed 2026-12-29**

---

## Detailed Bug Entries

### BUG-01 — Stage 2+ Driving Tick-1 RAM Corruption / Crash
- **Severity:** CRITICAL
- **Status:** `[x] Fixed (2026-12-29)` — Moved `clear_signs_cave` to `driving_init` (`$0255C4`) using `a0`/`d7` so `$FF2700..$FF273F` is cleared before `driving_main_loop` Tick 1, added unsigned `[$00FD..$013C]` sprite-ID bounds guard in `draw_signs_cave`, and added dirty-`$FF2700` Stage 1F→2D regression assertion in `tools/qa_harness.lua` (`t6_stage1_boss_and_stage2`).
- **Affected Files:** `patches/smashable_roadside_signs.py`
- **ROM / RAM Addresses:** `$FF2700..$FF273F` (`FLYING_SIGN_RAM`), `$FF26F4..$FF2793` (on-foot pickup pool), `$02B838..$02B8C4`, `$031216`, `$0330B4` (`$0254B0` → `$02552E` `driving_init`), `$0255C4`, `$028CE0` / `$028D58`, `$033270`, `$FF0084`, `$FF0DD2`
- **Root Cause:**
  1. `FLYING_SIGN_RAM` (`$FF2700..$FF273F`) overlaps the vanilla 10-slot on-foot pickup/item pool (`$FF26F4..$FF2793`, 16 bytes/slot, populated by `$02B838`/`$02B894..$02B8BE` from the 8-entry 6-byte descriptor table at `$031216`). Pickup entry `7` (tile type `12`, `$031240`) writes `+$0C = $0005` into `$FF2700` (slot 0), `$FF2710` (slot 1), `$FF2720` (slot 2), or `$FF2730` (slot 3), while any pickup in the adjacent slot writes its `$000312xx` animation-table pointer's low word (`$1246..$1270`) into `+$0A` (`$FF270E`, `$FF271E`, `$FF272E`, `$FF273E` — matching flying-slot `14(a3)` `sprite_base`). Decoding all 22 `$FF405A` object maps confirms tile type `12` (`d0 = 7`) **organically spawns in Stages 6F, 7F, 8F, 9F, 10F, and 11F** (Stages 1F–5F only contain `d0 = 0..6`, which write `$0000` to `+$0C`, explaining why QA's Stage 1F→2D test did not catch it organically).
  2. When transitioning from any on-foot stage to the next driving stage (`$02A9A0 -> $032F04 -> $0330B4 ($0254B0 -> $02552E) -> $033188`), `driving_init` (`$02552E`) does **not** clear `$FF2700..$FF273F`.
  3. On **Tick 1** of the new driving stage, `draw_signs_cave` (hooked at `$033270`, *before* jumping to `$028CE0`) executes **before** `clear_signs_cave` (hooked at `$028D58`, *inside* `$028CE0`).
  4. `draw_signs_cave` interprets stale on-foot pickup bytes as an active flying object (`age = 0(a3) = $0005 != 0`, `sprite_base = 14(a3) = $1246..$1270`), indexes far out of bounds of `$FF0084` (317 entries), and calls `$00083C` (`draw_metasprite`) on garbage data — overflowing `$FF0DD2` / `$FF8DF2`, corrupting work RAM, and crashing the 68000.
- **Repro / Verification Evidence:**
  - Independently verified in headless MAME on Stage 1F → Stage 2D transition with realistic `$02B894` pickup bytes (`$FF2700 = $0005`, `$FF270E = $1246`): on Tick 1 of Stage 2 Driving, the 68000 immediately entered a hard exception storm (`$000008..$000010` bus/address/illegal-instruction vectors). Earlier repro with `$FF2700 = 0x0001`, `$FF270E = 0x1222` corrupted `$FF1734` (`mission_num`) to `20083` (`0x4E73`).
- **Recommended Fix:**
  1. Move `clear_signs_cave` from `$028D58` to `driving_init` at `$0255C4` (`clr.w $ff0032.l`, which runs via `$0330B4` `$0254B0` fallthrough *before* `driving_main_loop` `$033188` begins; unused by any other patch, and `$0255CA`/`$0255D0` immediately overwrite `a0`/`d7`) to zero `$FF2700..$FF273F` (using `a0`/`d7` or saving/restoring `a1`/`d1`).
  2. Add a defensive bounds guard in `draw_signs_cave` before indexing `$FF0084` (`cmpi.w #SIGN_SPRITE_BASE, d0; blo.w .kill_slot; cmpi.w #0x013D, d0; bhs.w .kill_slot`).
- **Regression Test Plan:** In `tools/qa_harness.lua` (`t6_1_stage1_boss_to_stage2` or dedicated test), seed realistic `$02B894` pickup bytes into `$FF2700..$FF273F` prior to exiting Stage 1F → Stage 2D and assert `$FF2700..$FF273F == 0`, `$FF1734 == 2`, and zero exceptions on Tick 1 of Stage 2D.

---

### BUG-02 — Options Menu Text Pitch-Black Then Flashes White on Early Title Start Press
- **Severity:** HIGH
- **Status:** `[x] Fixed (2026-12-29)` — Exposed register-safe `rom.title_reslopped_snap_fn` in `title_reslopped.py` and called it on VBlank inside `options_menu.py` open so early Start snaps the 4 wordmark sprites + `FINAL_PAL3` immediately (`$FF2E5C = 4`); added permanent `t2_2_early_start_options` test in `tools/qa_suite.py`/`tools/qa_harness.lua`.
- **Affected Files:** `patches/options_menu.py` and `patches/title_reslopped.py`
- **ROM / RAM Addresses:** `$0337CC`, `$0337D2`, `$0337E4`, `$FF20EA..$FF2109` (Palette 3 staging), CRAM `$C0600000`, `$FF2E5A`, `$FF2E5C`, `$FF1606`
- **Root Cause:**
  1. `options_menu.py` renders `>START`, selected values (`ADJUSTED`, `AUTOMATIC`, `1D`), and underlines using **Palette 3** indices `8, 9, 10, 12`, assuming `title_reslopped.py` has already finished its `18`-frame (`0.30s`) delay + 5-step flash and loaded `FINAL_PAL3`.
  2. If the player presses Start within the first **0.52s** after title fade-in, Palette 3 indices `8, 9, 10, 12` are still `$0000` (black) — so all selected options and the `>START` cursor render **pitch-black on dark navy (nearly invisible)** for up to 18 frames, then **flash blinding white** alongside `RE-SLOPPED`.
- **Repro / Verification Evidence:**
  - Confirmed in headless MAME pressing Start 2 frames after title fade-in: `Pal3[8,9,10,12]` remained `0000,0000,0000,0000` (pitch-black) for 13 frames (`+01f..+13f`), flashed `0EEE,0EEE,0EEE,0EEE` (blinding white) at `+14f..+16f`, and only reached final neon pink (`0A0E,0A2E,0C6E,0EAE`) at `+30f`.
- **Recommended Fix:**
  - Expose a register-safe `rom.title_reslopped_snap_fn` helper from `title_reslopped.py` and call it when `options_menu.py` opens: if `$FF2E5C != 4` (wordmark still hidden or mid-flash), immediately snap the 4 `RE-SLOPPED` sprites to `WORDMARK_SCREEN_Y`, DMA SAT via `$0009BC`, load full `FINAL_PAL3` into CRAM `$C0600000` and `$FF20EA` staging, and set `$FF2E5C = 4` so both the wordmark and menu appear cleanly with zero black/white flash. **Register-safety caveat:** `options_menu.py` line 585 only saves `d0-d4/a0-a1`, whereas `$0009BC` (`sat_reverse_and_dma` → `$00064C`) clobbers `d5-d7/a5-a6`; save/restore `d0-d7/a0-a6` around the snap/DMA call.
- **Regression Test Plan:** In `tools/qa_harness.lua` (`t2_1_title_options`), press Start 2 frames after title fade-in (before `RE-SLOPPED` settles) and assert `$FF20EA + 20 == 0x0C6E` (`P3_PINK_NEON`) and `$FF2E5C == 4` immediately upon menu open.

---

### BUG-03 — 1-Frame Playfield Sprite Vanish on Every On-Foot Unpause
- **Severity:** MEDIUM
- **Status:** `[x] Fixed (2026-12-29)` — Implemented two-phase atomic unpause in `pause_minimap.py`: VBlank #A hides diamond + fills Window rows 1..13 with solid black `$A580` (VRAM `$B000`) + sets `RAM_UNPAUSE_PENDING` (`$FF1F50 = 1`); `$030336` skips HScroll write while covered; `$03039A` (after `$0009BC` SAT DMA) waits for a clean VBlank if needed and atomically restores Palette 1 + live HScroll (`$FF007E`) + `VDP Reg 18 = $8F` (with cleanup guards on `$02AA16`/`$02AC94`). Verified visually (`unp_cover` -> `unp_reveal`) and via hardware VDP protocol assertions across all 22 pauses in `verify_pause_minimap` (`tools/qa_harness.lua`).
- **Affected Files:** `patches/pause_minimap.py`
- **ROM / RAM Addresses:** `$033450`, `$0334D8`, `$03032A..$03039A` (`$0009BC` SAT DMA), VDP Reg 18 (`$9280` / `$928F`), VRAM `$D000` (SAT), `$F000..$F003` (HScroll)
- **Root Cause:**
  - On `.unpause`, `pause_minimap.py` waits for VBlank #A, hides all playfield sprites via `SAT[0]` (leaving only Wrist HUD sprites linked), restores Palette 1 and HScroll, and immediately switches `VDP Reg 18 = $8F` before jumping to `$0334D8`.
  - The resumed gameplay tick (`$0334D8..$03039A`) does not rebuild the dynamic sprite VRAM cache (`$033536`) and DMA the restored playfield SAT (`$0009BC`) until **VBlank #A+1** (`$03032E`).
  - Result: on every unpause, the playfield background is displayed for **1 full frame (16.7 ms) with Technocop, enemies, and projectiles completely invisible**.
- **Repro / Verification Evidence:**
  - Confirmed visually frame-by-frame in headless MAME (`unp_f00_paused.png` = mini-map → `unp_f01.png` = playfield brick wall + Wrist HUD visible with Technocop and enemy completely invisible → `unp_f02.png` = Technocop and enemy pop back in).
- **Recommended Fix (Verified Constraints):**
  - **Do NOT hold the mini-map canvas (`$7000..$ADBF`) visible during the resumed tick:** on-foot `$FF0098 = $4AA0` and `$FF0088 = $3AA0`, so whenever `$FF009C == $FFFF` (~50% of unpauses), `$030310` DMAs rebuilt gameplay sprite tiles into **`$8540..$9A00`** *during active display* (before `$03032E` waits for VBlank), which would corrupt the visible mini-map with sprite garbage.
  - **Safe approach (solid-black cover on VBlank #A → atomic reveal on VBlank #A+1):**
    1. On `.unpause` VBlank #A, switch Window rows `1..13` to solid black (`$A580`, VRAM `$B000`, safely above `$9A00`), hide the pink diamond while keeping Wrist HUD sprites solid, set a one-shot `RAM_UNPAUSE_PENDING = 1` flag in `pause_minimap` scratch RAM, keep `VDP Reg 18 = $80`, and jump to `$0334D8`.
    2. **Do NOT overwrite HScroll (`$F000..$F003`) from `RAM_SAVED_HSCROLL` after `$030336`:** `$030336` already restores HScroll from live `$FF007E` inside `$0302E8` (restoring `RAM_SAVED_HSCROLL` afterward would clobber any 1-tick scroll movement on the unpause tick).
    3. **VBlank timing & early-exit caveats:** MAME `$C00008` HV sampling right after `$0302E8` (`$0009BC`) measured `V = 231..250` on light frames but **`V = 30..35` (active display)** on heavy frames (due to 4.6 KB Plane A/B DMA + SAT reverse/DMA). To avoid mid-screen tear on heavy frames, restore Palette 1 + `VDP Reg 18 = $8F` either right after `$0009BC` (verifying visually on heavy frames) or via a clean VBlank sync, and ensure `RAM_UNPAUSE_PENDING` / `VDP Reg 18 = $8F` are also cleared if the resumed tick exits into a door/building/stage transition before reaching `$0302E8`.
- **Regression Test Plan:** In `tools/qa_harness.lua` (`t3_2_onfoot` or dedicated pause test), sample SAT + `VDP Reg 18` on every frame across unpause and assert that on the very first frame `Reg 18 == $8F`, playfield sprites are already present in VDP SAT (`SAT[0]` Y != 0).

---

### BUG-04 — Options Menu Level Select `2D` and All `#F` (`1F`–`8F`) Stages Shift Car Upgrades Late by 1 Stage
- **Severity:** MEDIUM
- **Status:** `[x] Fixed (2026-12-29)` — Updated `options_menu.py` launch cave (`blt.b .upg_rem` and `add.w d0, d2` for `$FF17A2 = (d1 & 1) + d0`), with permanent regression assertions across all 22 stages in `t3_driving_stage` and `t3_onfoot_stage` (`tools/qa_harness.lua`).
- **Affected Files:** `patches/options_menu.py`
- **ROM / RAM Addresses:** `$032EFE`, `$027B24`, `$FF17A2` (`driving_upgrade_counter`), `$FF17A4` (`driving_upgrade_level`), `$028DA4`
- **Root Cause:**
  1. Vanilla increments `$FF17A2` at **`$027B24`** during **driving arrival** (when `$FF17B4 == 0`), **not** on on-foot exit. Therefore, during normal play after an on-time driving arrival:
     - `1D/3D/5D/7D` start with `$FF17A2 = 0`
     - `1F/2D/3F/4D/5F/6D/7F/8D` have `$FF17A2 = 1`
     - `2F/4F/6F/8F` have `$FF17A2 = 2` (ready to trigger the next upgrade on entering the following odd driving stage!)
  2. In `options_menu.py` lines 906–926:
     ```asm
     cmpi.w  #2, d1
     blt.b   .upg_done
     ...
     .upg_rem:
     move.w  d1, d2
     andi.w  #1, d2
     move.w  d2, 0x00FF17A2.l
     ```
     - For `2D` (`d1 = 1, d0 = 0`), `blt.b .upg_done` bypasses `.upg_rem` and leaves `$FF17A2 = 0` instead of `1`.
     - For **all `#F` stages `1F..8F`** (`d0 = 1`), skipping that stage's driving arrival is never accounted for — leaving `1F/3F/5F/7F` at `0` (should be `1`) and `2F/4F/6F/8F` at `0` or `1` (should be `2`), shifting every subsequent car upgrade late by 1 stage!
- **Repro / Verification Evidence:**
  - Confirmed in headless MAME (`2D`: `$FF1734 = 2`, `$FF17A2 = 0`, `$FF17A4 = 0`) and verified `$027B24` driving-arrival increment in base ROM disassembly.
- **Recommended Fix:** In `patches/options_menu.py`:
  1. Change line 907 from `blt.b .upg_done` to `blt.b .upg_rem`.
  2. Inside `.upg_rem` (lines 923–926), add `d0` (`is_onfoot`, `0` or `1`) so `$FF17A2 = (d1 & 1) + d0`:
     ```asm
     .upg_rem:
         move.w  d1, d2
         andi.w  #1, d2
         add.w   d0, d2
         move.w  d2, 0x00FF17A2.l
     ```
- **Regression Test Plan:** In `tools/qa_harness.lua` (`t3_1_driving` and `t3_2_onfoot`), assert `r16(0xFF17A2) == ((stage - 1) & 1)` for `1D..8D` and `r16(0xFF17A2) == ((stage - 1) & 1) + 1` for `1F..8F` (e.g., `1D=0, 1F=1, 2D=1, 2F=2, 3D=0, 3F=1, 4D=1, 4F=2`).

---

### BUG-05 — Crouched-Shot Stand-Up Stickiness (~350 ms)
- **Severity:** LOW / POLISH
- **Status:** `[x] Fixed (2026-12-29)` — Added immediate crouched ready-stance cancel in `shoot_while_walking.py` (`$02F478` hook) when `$FF253E != 0`, `$FF2542 <= 0`, and Down is released (`$FF251A = 4` -> `jmp $02EAD0`), standing up in 2 ticks (~8 frames); added `<= 12`-frame stand-up assertion in `t4_onfoot_controls_reload_camera` (`tools/qa_harness.lua`).
- **Affected Files:** `patches/shoot_while_walking.py`, `patches/snappy_hold_duck.py`
- **ROM / RAM Addresses:** `$02F478`, `$02EAD0`, `$FF161A`, `$FF251A`, `$FF253C`, `$FF253E`, `$FF2542`, `$FF2544`, `$FF2570`
- **Root Cause:**
  - Standing shots cancel ready-stance (`$FF2542 <= 0`) immediately when Down, A, or walk is pressed (`shoot_while_walking.py` lines 121–133).
  - Crouched shots do **not** cancel crouched ready-stance (`$FF253C = 3 -> 2 -> 1 -> 0`) when Down is released, keeping Technocop crouched for 4 extra ticks before entering `$02F58A` holster exit + 2-tick stand-up.
- **Repro / Verification Evidence:**
  - Confirmed in headless MAME: normal crouch Down-release stood up in **6–8 frames (2 ticks / ~100–133 ms)**, whereas releasing Down right after a crouched shot fired took **19–21 frames (5 ticks / ~317–350 ms)** due to the 3 extra `$FF253C` ready-stance ticks (`3 -> 2 -> 1 -> 0`). (Hurtbox stays synced with visuals throughout.)
- **Recommended Fix:** In `shoot_fire_walk_hook` (`shoot_while_walking.py`), when `$FF253E != 0` and `$FF2542 <= 0` and Down (`bit 1` of `$FF161A`) is **not** held, clear `$FF253C/$FF2542/$FF2544/$FF2570/$FF253E`, set `$FF251A = 4`, pop return address (`addq.l #4, a7`), reload `d0 = $FF161A`, and `jmp $02EAD0` so `snappy_hold_duck` immediately steps `$FF251A` `4 -> 2` on the **same** tick (`2 -> 0` on the next tick). Verified `$02EAD0..$02EC46` preserves `d0`.

---

### BUG-06 — Minor Camera Edge & Building-Exit Facing Quirks
- **Severity:** LOW / POLISH
- **Status:** `[x] Fixed (2026-12-29)` — Applied `MAX_SCROLL_X = $08A0` right-edge clamp unconditionally (indoor + outdoor) in `.walk_right` and `.pan_right`, patched `$02AADA` (`$FF254C = 1 -> 4` Left) so building exit faces the VMAX and auto-pans left to `180`, and added building-exit facing/pan assertion in `t6_stage1_boss_and_stage2` (`tools/qa_harness.lua`).
- **Affected Files:** `patches/tighter_scroll_deadzone.py`
- **ROM / RAM Addresses:** `$02AAD8`, `$02B8DA`, `$02E776`, `$FF0024`, `$FF003A`, `$FF254C`, `$FF25AC`
- **Details:**
  1. **Outdoor `.pan_right` (and `.walk_right`) missing `$08A0` right-edge guard:** Vanilla `$02E776` (`scroll_right`) has no right-edge limit; `.pan_right` (lines 229–232) and `.walk_right` (lines 119–122) check `$FF0024 < $08A0` indoors (`$FF25AC != 0`), but skip the check outdoors (`$FF25AC == 0`). Decoded all 11 outdoor maps (`$04A97A`): Stage 11 is the widest (`max_walk_col = 62`, door at col `65`, max `$FF0024 ≈ $0750`), so applying the `$08A0` clamp unconditionally (indoor + outdoor) is 100% safe and prevents any outdoor map from ever scrolling past column 80.
  2. **Building-exit facing pans right instead of left:** Verified in MAME on Stage 1F exit: vanilla `$02AAD8` sets `$FF254C = 1`. Since `tighter_scroll_deadzone` checks `btst #2, $FF254D` (`0` = Right), Technocop exits facing **right** (away from the VMAX) and stays at `TARGET_X_RIGHT = 112` (or actively pans right if the player entered facing left at `180`) until the player presses Left. Setting `$FF254C = 4` (Left) at `$02AAD8` (or inside the `$02AAD0` hook) faces the escape direction and smoothly pans left to `180` automatically.

---

### BUG-07 — Minor Polish & Cleanup Items
- **Severity:** LOW / POLISH
- **Status:** `[x] Fixed (2026-12-29)` — Removed `$FF179C` block from `.want_net` and gated vanilla `$02F098` reload check on Magnum only (`$FF257E == 0`) in `dedicated_weapon_buttons.py` (plus signed `bgt` `$FF2542` guards in `animated_reload.py`), removed redundant `move.w 0x00FF1734.l, d0` in `realtime_mission_timer.py`, and added mid-Magnum-reload Net Gun assertion in `t4_onfoot_controls_reload_camera` (`tools/qa_harness.lua`).
- **Items:**
  1. **`dedicated_weapon_buttons.py` (line 127) + vanilla `$02F098`:** `tst.w 0x00FF179C.l; bne.s .ignore` prevents firing the Net Gun (`C`) during the 0.67s Magnum reload animation even though the weapons are independent. **Important:** relaxing line 127 alone is *not* sufficient, because `.want_net` jumps to `$02F052` where vanilla `$02F098` (`tst.w $ff179c.l; bne.w $2eaa8`) independently blocks firing before the Magnum/Net split at `$02F0A2`! Fixing this requires also gating `$02F098` on Magnum (`$FF257E == 0`) or jumping past `$02F098` (once done, `animated_reload`'s `$033570` pauses the reload countdown for the 2 Net fire ticks while `$FF2542 != 0` and `$033686` already skips sprite override when `$FF2542 != 0`).
  2. **`realtime_mission_timer.py` (line 228):** Redundant dead instruction `move.w 0x00FF1734.l, d0` immediately overwritten by `moveq #0, d0; move.w 0x00FF1734.l, d0` at lines 230–231.
