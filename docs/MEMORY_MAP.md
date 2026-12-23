# Technocop (USA) — Memory & ROM Map

> **Rule:** Record every confirmed ROM routine, RAM address, and data table here with confidence notes (`[verified]` vs `[hypothesis]`) so future agents never redo discovery work.

## Base ROM Metadata `[verified]`
- **File:** `Technocop (USA).md`
- **Size:** `524,288` bytes (`512 KB`, `$000000`–`$07FFFF`)
- **CRC32:** `7459AD06`
- **MD5:** `863F39866DDE86D1EE5CC5CE743FFC7C`
- **SHA1:** `739421DD98D8073030D43CF8F50E411ACB82F7D6`
- **Header Title:** `TECHNOCOP` | Copyright: `(C)RSI 1990 SEPT` | Serial: `GM T-56016 -00` | Region: `U`
- **Header Checksum (`$018E`):** `0xCA06` (matches calculated 16-bit sum of `$000200`–`$07FFFF`)
- **Trailing Free Space:** `436` bytes of `0xFF` at `$07FE4C`–`$07FFFF` (ROM can also be expanded to 1 MB / `$0FFFFF` if needed)

## 68000 Vector Table `[verified]`
| Vector | Address | Target | Notes |
|---|---|---|---|
| Initial SP | `$000000` | `$00000000` | Wraps to `$00FFFFFC` on first push |
| Entry PC | `$000004` | `$00000200` | Boot entry point |
| HBlank (Level 4) | `$000070` | `$00000368` | |
| VBlank (Level 6) | `$000078` | `$0000036A` | Main frame interrupt |

## RAM Map (`$FF0000`–`$FFFFFF`)

| Address | Size | Name | Status | Notes |
|---|---|---|---|---|
| `$FF0000` | word | `frame_counter` | `[verified]` | Increments by 1 each 60 Hz VBlank at `$00036A` (`0x0002` at frame 555 -> `0x01BF` at frame 1000) |
| `$FF0002` | long | `vblank_mode_magic` | `[verified]` | `'END_'` (`$454E445F`) -> `$033B46`; `'FFEJ'` (`$4646454A`) -> `$025072` (active on title screen `$03370C`, cleared to `0` at `$032E7C` when gameplay begins) |
| `$FF000A` | word | `intro_delay_counter` | `[verified]` | Decremented per HV wait in RazorSoft logo delay loop at `$033C7E` (`subq.w #1, $ff000a.l`) |
| `$FF0022` | word | `player_action_lock` | `[verified]` | Non-zero during locked player actions (dive/roll `$02EDB4`, elevator, death/hurt); blocks walking/crouching/shooting |
| `$FF0024` | word | `scroll_pixel_x` | `[verified]` | On-foot horizontal scroll pixel offset (`scroll_left_tiles * 16`, updated `±$10` in `$02E73E`/`$02E79E`; saved to `$FF003C` on building entry) |
| `$FF0028` | word | `scroll_left_tiles` | `[verified]` | On-foot horizontal scroll column counter (incremented in `$02E796` / decremented in `$02E736`); when `0` alongside `$FF002A` and `$FF25AC`, `$02E6F0` blocks further left scrolling |
| `$FF002A` | word | `scroll_left_ext` | `[verified]` | Secondary left-scroll guard checked alongside `$FF0028` and `$FF25AC` in `$02E6F0` |
| `$FF0032` | word | `driving_overlay_timer` | `[verified]` | 48-tile hardware sprite overlay countdown (15 FPS ticks, VRAM `$F120` / tiles `$789..$7B8`). Used by driving (`$028C78`, palette 3) and reused on-foot by `onfoot_start_hint` (`$033412`/`$03356A`, palette 0) |
| `$FF0038` | word | `onfoot_stage_exit_walk` | `[verified]` | Set to `1` at `$02E6C6` when hitting the far-left outdoor map edge while `$FF003A != 0`; `$02E7CC` walks player off-screen left and advances mission (`$02A9A0`) |
| `$FF003A` | word | `onfoot_escaping_flag` | `[verified]` | Set to `1` at `$02AAE0` upon exiting a building back onto the street; prevents re-entering doors (`$030280`) and enables left-edge stage exit (`$02E6BE`) |
| `$FF003C` | word[5] | `saved_outdoor_state` | `[verified]` | Saved by `$0302B0` on entering a building (`$FF25AC == 0`) and restored by `$02AA9E` on exit: `$FF003C`=`scroll_pixel_x`, `$FF003E`=`scroll_left_tiles`, `$FF0040`=`player_x`, `$FF0042`=`player_y`, `$FF0044` (long)=`$FF2558` map col ptr |
| `$FF0048` | word | `hurt_knockback_state` | `[verified]` | Repurposed low-RAM word used by `damage_feedback` (high byte `$FF0048` = remaining knockback ticks; low byte `$FF0049` = push direction `$04` Left / `$08` Right). **Warning:** `$FF0010..$FF060F` is reused by intro starfield `$034420` (cleared on exit at `$03460C`) |
| `$FF004A` | word | `driving_start_flags` | `[verified]` | Repurposed low-RAM word used by `driving_start_polish` & `onfoot_start_hint` (`$FF004B` bit 0 = auto-accel to 30 MPH active, bit 1 = driving control hint overlay active, bit 2 = 3+ floor elevator hint already shown this playthrough, bit 3 = on-foot hint layout `0`=Stage 1 3-row / `1`=elevator 1-row). Overwritten by intro starfield `$034420` (cleared at `$03460C`) |
| `$FF004C` | word | `hurt_iframe_timer` | `[verified]` | Repurposed low-RAM word used by `damage_feedback` (remaining invulnerability & 7.5 Hz sprite-blink ticks at 15 FPS). Overwritten by intro starfield `$034420` (cleared at `$03460C`) |
| `$FF0052` | word | `queued_player_sprite` | `[verified]` | Player `sprite_id` queued by `$030DFE` and rendered at `$0336A0` (`$FF0054` = X, `$FF0056` = Y); vanilla uses low byte `$00..$FF` |
| `$FF0068` | word | `opt_time_limit` | `[verified]` | Unused low-RAM word repurposed by `options_menu` & `realtime_mission_timer` (`0`=Adjusted, `1`=Original, `2`=Off). Cleared to `0` by starfield exit `$03460C` before title screen; NOT cleared by post-title `$032E9E` (`$FF0090..$FF2E57`) or LZW decompression (`$FF2E5A..`) |
| `$FF006A` | word | `opt_reload_mode` | `[verified]` | Unused low-RAM word repurposed by `options_menu` & `animated_reload` (`0`=Automatic, `1`=None). Same lifetime as `$FF0068` |
| `$FF006C` | word | `onfoot_next_vblank` | `[verified]` | On-foot main loop sets `frame_counter + 4` (`$0334DE`) and spins until `$FF0000 >= $FF006C` -> **15 FPS (4 VBlanks/tick)** |
| `$FF0072` | word | `sprite_attr_or_mask` | `[verified]` | Per-draw sprite attribute OR-mask cleared by `$00083C` (`draw_metasprite`) and OR'd into SAT tile attrs at `$0008FC` |
| `$FF0074` | word | `sprite_y_anchor_mode` | `[verified]` | Metasprite vertical anchor flag checked in `$000886` (`0` = subtract full height, `1` = subtract 3/4 height, `$FF` = top-left / no Y shift) |
| `$FF0084` | long | `sprite_ptr_table` | `[verified]` | Pointer to ROM table of 32-bit metasprite descriptors indexed by `sprite_id << 2` (high byte = palette/flags, low 24 bits = descriptor ROM address); read by `$00083C` |
| `$FF009E` | byte[640] | `sat_buffer_a` | `[verified]` | Double-buffered VDP Sprite Attribute Table A (`$FF009E..$FF031D`; buffer B at `$FF031E..$FF059D`), 80 × 8-byte entries (`+0` Y, `+2` size/link, `+4` attr/tile, `+6` X); written by `$00098E` via cursor `$FF1606` |
| `$FF0DD2` | word[] | `sprite_vram_cache` | `[verified]` | Dynamic VRAM tile index cache per `sprite_id` (populated on demand by `$0007A8` from `$00083C`) |
| `$FF161A` | word | `pad1_cooked` | `[verified]` | Written by `$000402`. Low byte: bits 0–3 held D-pad (`01`=Up, `02`=Down, `04`=Left, `08`=Right); bits 4–7 newly-pressed (`10`=B, `20`=C, `40`=A, `80`=Start) |
| `$FF161C` | word | `pad1_raw` | `[verified]` | Written by `$000402`. Low byte: all 8 buttons active-high held state |
| `$FF161E` | byte | `pad1_prev` | `[verified]` | Previous frame's raw button byte for edge detection in `$000402` |
| `$FF1630` | word | `driving_gear` | `[verified]` | Current driving transmission gear (`0..4`; auto-shifted in `$0258FE`; indexes gear multiplier table `$02953C` where gear 0 = `9`) |
| `$FF1634` | long | `driving_car_x` | `[verified]` | Driving car horizontal X position (16.16 fixed point; clamped `[-$C8, +$C8]`; pull-over anim `$028F5E` adds `$02A43C` deltas = `+285`) |
| `$FF1638` | long | `driving_car_z` | `[verified]` | Driving car forward Z position along road (16.16 fixed point; initialized to `$0021.0000` at `$02556A`; advances by `$FF1648` per tick at `$02658A`) |
| `$FF163C` | word | `driving_rpm` | `[verified]` | Driving engine RPM / speed metric (`0..$1964`; `$0EEC` = 3820 RPM in 1st gear = exact 30 MPH); auto-brake `$029052` waits until `< $32` (50) before starting `$FF174C` pull-over animation |
| `$FF1644` | long | `driving_target_z_speed` | `[verified]` | Target forward Z-speed computed from `driving_rpm * gear_mult * 2` at `$02662C`; `$FF1648` tracks this value |
| `$FF1648` | long | `driving_z_speed` | `[verified]` | Driving forward Z-step per tick (16.16 fixed point); added to `$FF1638` (`$02658A`), subtracted from `$FF17BA` (`$027C14`), and divided by `$08F2` (2290) at `$025AB2` for HUD MPH (`30 MPH = $00010C5C`) |
| `$FF1654` | long | `driving_x_vel` | `[verified]` | Player driving lateral X velocity (16.16 fixed point, computed from `$FF1650` steering at `$0264DA` and added to `$FF1634` at `$0264F8`); updated by `driving_car_collision` at `$026B78` (hooked by `hydraulic_wheel_rams`) and converted back to `$FF1650` at `$0265A0` |
| `$FF1664` | word | `driving_collision_flag` | `[verified]` | Set to `1` at `$02697C` when the player car collides with a traffic/enemy vehicle in `$0267BE`; triggers `$FF1654 -> $FF1650` steering bounceback at `$026596` |
| `$FF1666` | word | `driving_spinout_timer` | `[verified]` | Non-zero during crash/spin-out animation (`$0289AE`); blocks auto-pullover (`$029062`) and shows `"AUTOMOBILE HAS LOST CONTROL!!"` (`$032B24`) |
| `$FF1668` | word | `driving_autobrake_flag` | `[verified]` | Set to `1` by `$029052` while auto-braking for pull-over (after locking input via `$FF0022 = 1`) |
| `$FF166A` | word | `driving_pullover_ready` | `[verified]` | Set to `1` at `$027B8C` when `$FF17C8 == $46` (`"PULLING OVER NOW!"`); tells `$029052` to lock controls and auto-brake into `$FF174C` |
| `$FF1684` | word | `driving_wheel_rams_flag` | `[verified]` | Non-zero once Hydraulic Wheel Rams upgrade is awarded (`$028E36`); checked in collision mass math (`$026A16..$026B58`) and wheel-ram spin anim (`$028750`) |
| `$FF16CC` | word | `driving_road_base_z` | `[verified]` | Current loaded road segment base Z; `$0272FE` refills look-ahead buffer when `car_z - $20 > $FF16CC` |
| `$FF16CE` | long | `driving_road_cursor` | `[verified]` | Pointer into current mission's road segment list; sentinel `$029B12` triggers `$FF16D2 = 1` and `$FF17C8 = $C8` at `$027340` |
| `$FF16D2` | word | `driving_end_reached` | `[verified]` | Set to `1` once look-ahead road loader `$0272FE` hits end-of-road sentinel `$029B12` |
| `$FF16EE` | long | `rng_state` | `[verified]` | 32-bit LFSR PRNG state updated by `$02A932` (`rng_next`) |
| `$FF16F6` | word | `driving_roadside_count` | `[verified]` | Number of active roadside objects (`0..10`) in the `$FF17CA..$FF1819` queue |
| `$FF16F8` | word | `driving_roadside_road_x` | `[verified]` | Temporary `road_x + $87` computed during `$026DC6` (`driving_roadside_collision`) |
| `$FF1704` | word | `driving_car_health` | `[verified]` | Driving VMAX health (`0..72`; decremented by `10` on roadside crash at `$026F5A`) |
| `$FF1712` | word | `pending_score_delta` | `[verified]` | Pending score/rank points added to HUD score (`$02B0D2` on-foot / `$02598E` driving); `+5` per enemy kill/net (`$02C486`/`$02E4B8`, gated by `$FF2606 == 0`), `+500` (`$1F4`) boss per orders (`$02FD38`), `+250` (`$FA`) boss wrong method (`$02FDD6`) |
| `$FF1720` | word | `onfoot_odd_tick` | `[verified]` | 1-bit odd/even tick toggle flipped each on-foot tick at `$02DDF4` (`eori.w #1`); used to halve rates to 7.5 Hz (e.g. stamina regen at `$02F942`) |
| `$FF172A` | word | `driving_recenter_flag` | `[verified]` | Set to `1` after spin-out ends (`$028AEE`); `$028AFA` slides car back to road center before clearing `$FF0022`; blocks `$029052` auto-pullover |
| `$FF1734` | word | `mission_num` | `[verified]` | 1-indexed current mission number (`1..11`; initialized to `1` at `$032EBC`, final mission `11` = D.O.A. King Pin checked at `$02FD5A`) |
| `$FF174C` | word | `driving_pullover_flag` | `[verified]` | Set by `$0290A6` once auto-brake slows `$FF163C < $32`; `$028F5E` runs 30-tick pull-over exit (`$FF1762` `0..$1E`) then jumps to `$0291D0` -> `$0332DA` (on-foot) |
| `$FF1762` | word | `driving_pullover_timer` | `[verified]` | Counts `0..$1E` (30 ticks) during car pull-over exit sequence |
| `$FF1764` | word | `player_x` | `[verified]` | On-foot player screen X coordinate (`0..319`, initialized to `$64` at `$02AA28`; true visual screen center ≈ `$92` = 146 px for 32 px R / 24 px L walk sprites; vanilla scroll thresholds `$5A..$B4` -> locked at `77..192`) |
| `$FF1766` | word | `player_y` | `[verified]` | On-foot player screen Y coordinate (initialized to `$44` at `$02AA30`) |
| `$FF1774` | word | `driving_dist_tenths` | `[verified]` | Distance-to-crime tenths digit (`0..9`); cleared to `0` at `$025736`, decremented every `15` Z-units (`$000F0000`) at `$027C28` |
| `$FF1776` | word | `driving_dist_miles` | `[verified]` | Distance-to-crime whole miles (`floor(total_Z / 150)` at `$02572C`, e.g. `20` on Stage 1); freezes as soon as `$FF17C8 != 0` |
| `$FF1778` | word | `timer_minutes` | `[verified]` | Shared HUD timer minutes (`0..9`); loaded from `$02A4A2[mission*8 + 4]` (driving, `$0256FA`) or `+ 5` (on-foot, `$02AA68`) |
| `$FF177A` | word | `timer_seconds` | `[verified]` | Shared HUD timer seconds (`0..59`); cleared on mission start, wraps `0 -> 59` while decrementing `$FF1778` |
| `$FF1782` | word | `driving_stage_banner_timer` | `[verified]` | `"STAGE #"` sky banner countdown (`$1E` = 30 ticks / 2.0 s -> 0 in `$028CE0`); tick `$1E` runs `$028D44` (`driving_mission_init`), tick `1` runs `$028DA4` (upgrade award / start hint) |
| `$FF1794` | word | `onfoot_timeout_flag` | `[verified]` | Set to `1` at `$02FA58` when on-foot timer hits `0:00` inside a building (`$FF25AC != 0`) before locating the boss (`$FF1798 == 0`); prevents boss spawn (`$02B582`), unlocks exit (`$02E57A`), and shows `"TIME LIMIT EXCEEDED / CRIMINAL HAS ESCAPED"` (`$032C44`) |
| `$FF1798` | word | `boss_located_flag` | `[verified]` | Set to `1` at `$02B606` when the stage boss spawns (`"SUSPECT LOCATED!"`, cleared on stage init `$028D58` and building entry `$02ACAC`); once non-zero, `$02FA46` suppresses the `0:00` timeout escape penalty |
| `$FF179C` | word | `reload_timer` | `[verified]` | On-foot weapon reload lockout timer (ticks at 15 FPS). Set to `20` (`$14`) on every 10th Magnum shot (`$02F0F2`) or `30` (`$1E`) on Net Gun shot (`$02F0C0`); blocks B-button firing at `$02F098`; decremented in `$033570` and clears HUD message bar on reaching 0 |
| `$FF179E` | word | `net_ammo` | `[verified]` | Net Gun ammo count (initialized to `5` at `$028D70` and `$02AF54`, tested at `$02F0B6`/`$02F624`, never decremented in stock ROM, and not shown on HUD) |
| `$FF17A0` | word | `magnum_ammo` | `[verified]` | Magnum magazine counter (not shown on HUD). Initialized to `10` (`$0A`) at `$028D78` & `$02AEBE`; decremented at `$02F0E0`; resets to `10` and triggers `$FF179C = 20` on hitting 0 |
| `$FF17A2` | word | `driving_upgrade_counter` | `[verified]` | Stages completed since last car upgrade; when `>= 2` at `$028DA4` (and `$FF17A4 < 4`), awards next upgrade and shows 2-line banner (`$02A846`) |
| `$FF17A4` | word | `driving_upgrade_level` | `[verified]` | Number of car upgrades awarded (`0..4`: turbo, wheel rams, rapid cannon, 5 nukes) |
| `$FF17B6` | word | `driving_timer_subtick` | `[verified]` | Driving timer sub-second divider at `$027BB8`; vanilla reloads to `2` (`$027BC4`) -> 3 ticks × 4 VBlanks = **12 frames/sec (5× real time, 12s per displayed minute)** |
| `$FF17BA` | long | `driving_dist_accum` | `[verified]` | 16.16 fixed-point tenths-of-a-mile accumulator (`$027C14`); subtracts `$FF1648` each tick, reloads `+$000F0000` (`15` Z-units = `0.1` mi) on underflow |
| `$FF17C8` | word | `driving_arrival_timer` | `[verified]` | Arrival crime-info countdown (`$C8`=200 -> 0 at 15 FPS in `$027A0C`). Freezes timer & distance immediately (`$027B9E`); shows State 1 at `$96`, State 2 at `$6E`, State 3 (`"PULLING OVER NOW!"`) + `$FF166A=1` at `$46`; if still not braking/pulling over at `1`, resets road to start (`$027A76`) |
| `$FF17CA` | byte[80] | `driving_roadside_queue` | `[verified]` | 10 × 8-byte roadside object queue stored backwards from `$FF1812` down to `$FF17CA` (count in `$FF16F6`): `+$00` `z_rel` (`$64` -> `-$14` despawn), `+$02` `x_offset` (`+$82` right / `-$A5` left), `+$04` `type_id` (`0`/`13`/`14`=trees, `3`=roadside arrow sign), `+$06`/`+$07` X/Z crossing flags |
| `$FF181A` | word[10] | `driving_car_active` | `[verified]` | Active flags for 10 driving traffic/enemy car slots paired with `$FF1842` (`10 × $40` = 64-byte structs: `+$02` X 16.16, `+$06` Z 16.16, `+$0A` X vel 16.16, `+$0E` Z vel 16.16, `+$15` side-collision dir `<0` L / `>0` R, `+$18` off-road/hit damage counter) |
| `$FF208A` | byte[128] | `cram_palette_staging` | `[verified]` | 4 × 16-word Genesis CRAM staging buffer copied to hardware CRAM by fade-in (`$000520`) and fade-out (`$00045C`). On the title screen (`$033752`), Palettes 0–2 load from `$00647C`, while Palette 3 (`$FF20EA..$FF2109`) only uses index 11 (`$0444`) and index 15 (`$0EEE`) for copyright text — leaving 13 free CRAM slots |
| `$FF250A` | word | `hud_ticker_active` | `[verified]` | Non-zero while an on-foot HUD status ticker message is displayed; cleared at `$033584` when `$FF179C` reload timer expires |
| `$FF2514` | word | `scroll_delta` | `[verified]` | Horizontal scroll step (`0..8` px/tick) cleared each tick at `$02E818`, computed in `$02EEF2` (`onfoot_walk_update`), and consumed by `$02B8C6` -> `$02E6F0`/`$02E776` |
| `$FF251A` | word | `crouch_step` | `[verified]` | On-foot crouch animation step: `0`=standing, `1..3`=transition frames, `4`=fully crouched |
| `$FF251C` | word | `standing_up_flag` | `[verified]` | `0`=crouching/holding crouch (sticky), `1`=standing back up (set when Up pressed at `$02EA38`) |
| `$FF251E` | word | `roll_step` | `[verified]` | Dive-roll / jump animation counter (`1..11` at `$02ED64`), triggered by A button (`$02ED04`) |
| `$FF2520` | word | `player_door_enter_flag` | `[verified]` | Non-zero while entering/exiting a door or stage transition (`$02EAD0`); checked by `$02F972` to ignore damage |
| `$FF2522` | word | `player_invuln_flag` | `[verified]` | Non-zero during invulnerable cutscene/exit states; checked first in `$02F972` (`player_take_damage`) to ignore damage |
| `$FF2528` | word | `shoot_facing` | `[verified]` | Facing direction (`$04`=Left, `$08`=Right) matching currently loaded L/R shoot sprite pointers (`$FF2582`–`$FF259E`) |
| `$FF253A` | word | `walk_frame` | `[verified]` | On-foot walk animation frame index (`0..7`); increments Right / decrements Left (`$02EF62`), footstep SFX `#$14` when `(walk_frame & 3) == 3` |
| `$FF253C` | word | `shoot_cooldown` | `[verified]` | Aiming/ready stance countdown (`5 -> 0` at `$02F4CA`); follow-up shots while `> 0` skip draw (`$02F186`) |
| `$FF253E` | word | `crouch_shoot_flag` | `[verified]` | Set to `1` when shooting while crouched (`$02F2F2` right / `$02F410` left); `0` when standing |
| `$FF2540` | word | `shoot_draw_step` | `[verified]` | Weapon draw animation countdown (`$02F434`–`$02F476`): vanilla `3` standing, `2` crouched (`6-$FF251A`), `5` Down+Fire from standing |
| `$FF2542` | word | `shoot_fire_step` | `[verified]` | Weapon fire countdown (`$02F478`–`$02F560`): `2` = aiming pose (1 tick), `1 -> 0` = spawns muzzle flash, SFX, and bullet (`$02F5F4`) |
| `$FF2544` | word | `shoot_holster_step` | `[verified]` | Weapon holster countdown (`$02F562`–`$02F5F2`): vanilla `3` standing (locks movement via `$FF2570`), `5` crouched (bypassed via `$02F58A`) |
| `$FF2546` | word | `onfoot_pad_copy` | `[verified]` | Copy of `$FF161A` made by `$0303A0` each on-foot tick |
| `$FF254C` | word | `player_facing` | `[verified]` | Last non-zero Left/Right bits (`$04`=Left, `$08`=Right) from `$0303D6` |
| `$FF254E` | word | `death_collapse_a` | `[verified]` | 4-frame death collapse intro counter (`$02E82E`, tables `$030E80` R / `$030E9E` L). Set to `4` on hit, but `$02F90E` clears it immediately on the same tick if `$FF2552 == 0` (non-lethal) |
| `$FF2550` | word | `death_collapse_b` | `[verified]` | 3-frame death collapse intro counter (`$02E8CE`, tables `$030EBC` R / `$030ED4` L). Set to `3` on hit, but `$02F914` clears it immediately on the same tick if `$FF2552 == 0` (non-lethal) |
| `$FF2552` | word | `player_death_timer` | `[verified]` | Set to `$19` (25 ticks) on lethal hit (`$02F996`); locks player (`$FF0022 = 1`) and restores `$FF25AE = $90` when it expires at `$02F8FC` |
| `$FF2558` | long | `onfoot_map_col_ptr` | `[verified]` | Pointer into unpacked playfield map (`$FF405A+`), advancing `±2` bytes per 2 tiles (32 px metatile column) in `$02E752`/`$02E7B2` |
| `$FF255C` | word | `onfoot_half_metatile` | `[verified]` | Toggles `0 ↔ 8` on every tile boundary (`$02E746`/`$02E7A6`) so `$FF2558` steps once every 2 tiles; cleared by `$02E7BE` |
| `$FF256A` | word | `onfoot_fine_scroll` | `[verified]` | Sub-tile horizontal scroll offset (`0..15` px) updated by `$02E71A`/`$02E784`; crossing `>15` or `<0` steps `$FF0028` by `±1` tile |
| `$FF256C` | word | `elevator_active` | `[verified]` | Non-zero while riding an elevator; checked by `shoot_while_walking`, `animated_reload`, and `damage_feedback` to avoid interfering with elevator sequences |
| `$FF2570` | word | `shoot_move_lock` | `[verified]` | Set to `1` during shooting (`$02F248` etc.) and elevators (`$0309C2`); causes `$0303C2` -> `$0303F6` to mask D-pad out of `$FF2546` |
| `$FF2576` | word | `player_stamina` | `[verified]` | Stamina bar under HUD timer (`0..$26` = `0..38`; regenerates `+1` every 2nd tick = 7.5 Hz at `$02F958` gated by `$FF1720`). Only consumer is dive-roll (`$02ED40`–`$02ED52`), which subtracts `15` (`$0F`) before checking `> 0` (so pressing A at `0..15` aborts the roll *and* drives stamina negative down to `-15`) |
| `$FF257A` | byte | `wall_block_a` | `[verified]` | Collision wall-block bits OR'd with `$FF257C` (`& 3`) to index `$031014` (`walk_wall_mask_table`) |
| `$FF257C` | byte | `wall_block_b` | `[verified]` | Right/left wall-block bits cleared each tick at `$02FE4A` and set by `$02FE30` (`onfoot_collision_update`) |
| `$FF257E` | word | `weapon_toggle` | `[verified]` | `0` = Magnum, non-zero = Net Gun; inverted (`not.w`) on C button press at `$02FC0A` |
| `$FF2580` | word | `net_active` | `[verified]` | Non-zero while a fired net is active in flight (set at `$02F0D4`, cleared at `$02E462`/`$02E5F2`); blocks firing another net at `$02F0AC` |
| `$FF2582` | word | `muzzle_flash_dir` | `[verified]` | `0` = Right (`$20`), `1` = Left (`$21`); toggled alongside `$FF2584..$FF259E` pointers when changing shoot facing (`$02F120`) |
| `$FF2584` | long[2] | `shoot_muzzle_ptrs` | `[verified]` | Active (`$FF2584`) and opposite-facing (`$FF2588`) muzzle flash `(dx, dy)` offset pointers; sign of `($FF2584)` also selects projectile velocity sign at `$02F522` |
| `$FF258C` | word | `shoot_queued_count` | `[verified]` | Queued shots counter (incremented at `$02F172` on B press, decremented at `$02F544` after each bullet spawns) |
| `$FF2592` | long[4] | `shoot_anim_ptrs` | `[verified]` | Active/opposite fire-table pointers (`$FF2592`/`$FF2596`) and holster-table pointers (`$FF259A`/`$FF259E`) swapped on facing change (`$02F128`) |
| `$FF25A2` | word | `onfoot_pad_ud` | `[verified]` | Masked Up/Down bits (`$03`) of `$FF2546` stored by `$0303EA` |
| `$FF25AC` | word | `scroll_left_override` | `[verified]` | Override flag allowing `$02E6F0` to scroll left even when `$FF0028 == 0` and `$FF002A == 0` |
| `$FF25AE` | word | `player_health` | `[verified]` | On-foot health (`0..$90` = `0..144`; HUD bar at `$02B072` draws `health >> 1`, max `$48` = 72 px) |
| `$FF25B0` | word | `boss_defeat_method` | `[verified]` | Pending boss resolution event consumed by `$02FD06` (`1` = killed, `2` = netted, `9` = escaped/failed); awards promotion/points (`$FF1712`), extra life (`$FF2628`), and `"RETURN TO VMAX"` (`$032606`) |
| `$FF2606` | word | `onfoot_timer_zero` | `[verified]` | Set to `1` each tick in `$02F9E4` whenever `$FF1778:$FF177A == 0:00` or `$FF1794 != 0`; only effect when `$FF1794 == 0` is suppressing `+5` score points for killing/netting regular enemies (`$02C47C`/`$02E4AE`) |
| `$FF261A` | word | `onfoot_rng_word` | `[verified]` | Per-tick RNG word written by `$02DE12` (`$02A932`); bit 3 (`$08`) gives enemy projectiles `dy = 1` downward drift at `$02DF28` |
| `$FF2624` | word | `pickup_count` | `[verified]` | Number of 6-byte `(type, map_ptr)` entries stored in `$FF2BAC` (`$02E020`); capped at `40` by `onfoot_bugfixes` so entries cannot overflow into `$FF2C9C` (VBlank PCM audio mixer) |
| `$FF2626` | word | `boss_capture_order` | `[verified]` | Mission boss briefing order checked on net hit (`$02E472`) and boss resolution (`$02FD24`): `0` = Dead or Alive, `1` = Kill (boss immune to net), `2` = Capture Alive (must net for `+500` & promotion) |
| `$FF2628` | word | `player_lives` | `[verified]` | Player lives (`0..5`; initialized to `5` at `$032ED4`, decremented on lethal hit at `$02F990`; rendered as the 5 red rectangles below the suspect portrait at `$02F84C` via VRAM `$FB02` tiles `$86AD` lit / `$86AE` dark; stock `$02F850` had `moveq #4, d4` typo fixed to `0` by `onfoot_bugfixes`) |
| `$FF2640` | long | `psg_sfx_ptr` | `[verified]` | Unused scalar-block longword (`$FF2640..$FF2643`, outside intro starfield `$FF0010..$FF060F`, cleared on boot/restart/starfield-exit) repurposed by `tools/psg_sfx.py` (`0` = idle, non-zero = ROM pointer to next 60 Hz SN76489 PSG frame; muted & cleared at `$032E3E`) |
| `$FF264C` | word | `onfoot_timer_subtick` | `[verified]` | On-foot timer sub-second divider at `$02FA0C`; vanilla reloads to `4` (`$02FA16`) -> 5 ticks × 4 VBlanks = **20 frames/sec (3× real time, 20s per displayed minute)**. Reloading to `14` (`$000E`) gives exact 60 frames = 1.000s NTSC |
| `$FF2700` | byte[64] | `flying_sign_slots` | `[verified]` | Unused during driving (inside on-foot projectile pool); repurposed by `smashable_roadside_signs` as 4 × 16-byte active flying-sign slots (`+$00` age, `+$02` X, `+$04` Y, `+$06` VX, `+$08` VY, `+$0A` angle `0..7`, `+$0C` spin_dir `±1`), cleared on `$028D58` |
| `$FF2794` | byte[18×N] | `elevator_table` | `[verified]` | Building elevator descriptors (`$12` = 18 bytes/entry, count in `$FF25B6`, built by `$02BD1C`): `+$00` top map ptr, `+$04` bottom map ptr (`> top`, `+$A0` per row), `+$08` step (`±$A0`), `+$0A` current map ptr, `+$0E` sub-tile accum, `+$10` door-open state. Intermediate floors between top and bottom have `(word >> 9) == 4` (`$02BA18`) |
| `$FF2870` | word[8] | `enemy_proj_active` | `[verified]` | Active flags for 8 enemy projectile/thrown-object slots paired with `$FF290C` (`8 × 32B`: `+$12`=`dy`, `+$14`=`accum_y_drop`, `+$1C`=explosion timer, `+$1E`=arc/gravity flag) |
| `$FF28A8` | word[10] | `enemy_active_flags` | `[verified]` | Active flags for 10 on-foot enemy slots paired with `$FF2A1C` (`10 × $32` = 50-byte structs: `+$00` map ptr, `+$0E` type where `>= $14` = boss, `+$14` X offset, `+$19` boss anim/push step, `+$1C` damage, `+$24` dead flag, `+$26` netted flag, `+$27` max HP, `+$2E` boss proj X offset, `+$30` trigger timer; Stage 1 boss uses unused `+$10`/`+$17`/`+$18` in `stage1_boss_behavior`) |
| `$FF2BAC` | byte[240] | `collected_pickups` | `[verified]` | 6-byte `(type, map_ptr)` log of collected pickups / triggered landmines appended by `$02E020` (40 entries max before colliding with `$FF2C9C` PCM audio state) |
| `$FF2E5A` | byte[128] | `cram_fade_scratch` | `[verified]` | Temporary 128-byte CRAM interpolation buffer used during `$000520` (fade-in) and `$00045C` (fade-out); unused during the title Start-wait loop (`$0337D2..$0337E2`), reused there by `title_reslopped` (`$FF2E5A` start frame, `$FF2E5C` flash step) |

## ROM Routines & Data Tables (`$000000`–`$07FFFF`)

| Address | Name | Status | Notes |
|---|---|---|---|
| `$000200` | Boot / Entry | `[verified]` | TMSS init + boot checksum loop at `$000310`–`$000340` that dynamically reads ROM end from header `$01A4` and compares 16-bit sum against `$018E` (1 MB ROM expansion is 100% hardware-safe!) |
| `$000368` | HBlank Handler | `[verified]` | From L4 vector (`rte`) |
| `$00036A` | VBlank Handler | `[verified]` | Increments `$FF0000`, dispatches on `$FF0002` (`'END_'` / `'FFEJ'`) |
| `$000402` | `read_controller_1` | `[verified]` | Polls `$A10003`, writes `$FF161C` (raw), `$FF161E` (prev), `$FF161A` (cooked) |
| `$00045C` | `cram_fade_out` | `[verified]` | Fades all 4 palettes from `$FF208A` (`cram_palette_staging`) to black using `$FF2E5A` scratch buffer |
| `$000520` | `cram_fade_in` | `[verified]` | Fades palette byte range `(d3` offset, `d4` length) from black into `$FF208A` using `$FF2E5A` scratch buffer |
| `$000638` | `vdp_copy_longs` | `[verified]` | Writes VDP control word `d0` to `$C00004` and copies `d1 + 1` longwords from `(a0)+` to `$C00000` (clobbers `a0`, `a1`, `d1`) |
| `$00064C` | `vdp_dma_vram` | `[verified]` | Triggers 68k->VRAM DMA (`d0` = VRAM dest, `a0` = source RAM/ROM ptr, `d1` = word count); clobbers `d0`, `d2`, `a5`, `a6` |
| `$0007A8` | `load_sprite_vram` | `[verified]` | Uploads a metasprite's 4bpp tiles from ROM to VRAM DMA buffer (`$FF160E`), returning `d7 = tile_idx + 1` (Z=1 on success) |
| `$00083C` | `draw_metasprite` | `[verified]` | Dynamic VRAM-cached metasprite renderer; looks up `($FF0084)[d0*4]`, uploads tiles on cache miss via `$0007A8` into `$FF0DD2`, emits hardware SAT pieces in `$0008B8`–`$000958` using size table `$00096E` *(stock bug: no 80-sprite cap)* |
| `$00098E` | `emit_sat_sprite` | `[verified]` | Appends one 8-byte VDP SAT entry (`d1`=Y, `d2`=size/link, `d3`=tile/attr, `d0`=X) to `($FF1606)` in `$FF009E`/`$FF031E` and increments `$FF160A`/`$FF160C` (clobbers `a0`; *stock bug: no 80-sprite cap*) |
| `$0009BC` | `sat_reverse_and_dma` | `[verified]` | Reverses SAT buffer A (`$FF009E`) into buffer B (`$FF031E`) and updates link bytes *(stock bug: no zero-sprite guard at `$0009D4`, overflows into `$FF059E` VRAM cache template if >80 sprites)* |
| `$001378` | `render_sprite_glyph` | `[verified]` | Copies one 8×8 4bpp tile (32 bytes) from `$07F806` (ASCII `'A'`-based) or clears 32 bytes for `' '` into `(a0)+` (clobbers `d0`, `a1`) |
| `$007D24` | `driving_sprite_ptr_table` | `[verified]` | 253-entry (`$00..$FC`) driving metasprite pointer table loaded into `$FF0084` at `$033172` (entries `$00..$25` point to RAM `$FFCD38..$FFFAA4` decompressed from `$008118` at `$0254D8`; relocated/extended to `$011C` by `smashable_roadside_signs` with 32 spinning/scaling sign sprites) |
| `$025072` | `pcm_dac_vblank_update` | `[verified]` | Z80 PCM/DAC feeder called on 60 Hz VBlank (`$000392` when `$FF0002 == 'FFEJ'`) and main loops *(stock quirk: doesn't poll `$A11100` bus grant and is VBlank-reentrant)* |
| `$0254B0` | `driving_sprite_init` | `[verified]` | Sets driving sprite clip bounds (`$FF0076=$80`, `$FF0078=$1A0`, `$FF007A=$60`, `$FF007C=$100`), decompresses `$008118` roadside sprites into `$FFCD38`, and pre-caches sprite IDs `$00..$25` |
| `$02561C` | `driving_dash_print` | `[verified]` | Renders a 72-char driving dashboard monitor string from `a6` into `$FFFFC8B8` (36 tiles, 2 chars/tile via `$0013A8`), DMA'd to VRAM `$CB80` each tick by `$02920A` |
| `$0256E0` | `driving_mission_init` | `[verified]` | Reads `$02A4A2[$FF1734 * 8]`: road ptr `+0`, driving minutes `+4` -> `$FF1778`, clears `$FF177A` at `$025700` (`4279 00FF177A`, hooked by `realtime_mission_timer` to load driving seconds from `+7` and prime `$FF17B6`), sums road segments `((word)+1)*15` before `$029B12` and sets `$FF1776 = floor(total_Z / 150)`, `$FF1774 = 0` |
| `$02578E` | `onfoot_gameover_countdown` | `[verified]` | Checks `$FF175C` Game Over countdown timer; transitions via `$025758` -> `$025788` (`jmp $032E3E`) on expiration |
| `$025A16` | `driving_speedo_rpm_hud` | `[verified]` | Updates driving dashboard RPM (`$FF163C`, floor `$320` = 800 RPM) and MPH (`$FF1648 / $08F2` at `$025AB2`) gauges & bar sprites |
| `$026644` | `driving_z_speed_ramp` | `[verified]` | Ramps `$FF1648` toward `$FF1644` *(stock bug: `$02665A`/`$0266A6` use 16-bit `cmp.w`/`neg.w` on 32-bit delta, snapping speed in 1 frame)* |
| `$026A44` | `driving_car_collision` | `[verified]` | Driving car collision momentum math *(stock bug: `$026B20` `addi.w #$253E, d1` immediate at `$026B22` should be `#$266A` for Hydraulic Wheel Rams lateral mass)*. Tail at `$026B78` (`move.l d5, $ff1654.l`) hooked by `hydraulic_wheel_rams`; enemy cars recover laterally at `±8`/tick and snap back within `18` units at `$026314`, while off-road cars (`< -20` or `> 270` at `$025F1C`) increment `$18(a1)` damage |
| `$026B8C` | `aabb_overlap_1d` | `[verified]` | 1D interval overlap check (`[d0..d1]` vs `[d2..d3]`), increments `d5` on overlap |
| `$026BAE` | `driving_roadside_spawn` | `[verified]` | Spawns up to 10 roadside objects into `$FF17CA..$FF1819` (`$FF16F6`) using random types from `$029576` (`0`/`3`/`13`/`14`) at `z_rel=$64`, `x_offset=+$82` (R) or `-$A5` (L) |
| `$026C76` | `driving_roadside_update` | `[verified]` | Advances roadside object Z in `$FF17CA..$FF1819` and compacts/despawns entries with `z_rel <= -$14` (`$FFEC`) |
| `$026D1E` | `driving_roadside_collision` | `[verified]` | Checks player car AABB against active roadside objects (`$026DC6`); hit handler at `$026F20` triggers spinout (`$FF1666`), `-10` damage (`$FF1704`), and SFX `#$04` (hooked at `$026F20` by `smashable_roadside_signs` for type `3`) |
| `$0272FE` | `driving_road_loader` | `[verified]` | Look-ahead road buffer loader (`$FA` = 250 Z-units ahead); hitting sentinel `$029B12` sets `$FF16D2 = 1` and `$FF17C8 = $C8` (`200` ticks) |
| `$0279F0` | `driving_hud_and_arrival` | `[verified]` | Calls `$027E26` (damage bar), `$027B9E` (timer + distance), and runs `$FF17C8` multi-state crime-info display (`$96` State 1, `$6E` State 2, `$46` State 3 + `$FF166A=1`, `$01` road-reset fallback) |
| `$027BB8` | `driving_timer_tick` | `[verified]` | Driving timer (`$FF17B6`, vanilla reload `#$2` -> 5× real time) & distance (`$FF17BA`/`$FF1774`/`$FF1776`); skipped completely whenever `$FF17C8 != 0` or `$FF174C != 0` (`$027B9E`) |
| `$028BE0` | `render_sprite_string` | `[verified]` | Renders null-terminated uppercase ASCII string `(a6)+` into tile buffer `(a0)+` via `$001378` (`$07F806` font) |
| `$028900` | `driving_project_3d` | `[verified]` | Projects driving world `(d0=Z, d6=X, d7=scale_count)` into screen `(d1=X, d2=Y, d0=scale_idx or -1 if clipped)` |
| `$028BF8` | `driving_draw_stage_banner` | `[verified]` | Renders `"STAGE #"` into `$FF2A1C`, DMAs to VRAM `$F020`, and emits two 4×1 hardware sprites at `Y=$B8` (`$00098E`) |
| `$028C78` | `driving_overlay_draw` | `[verified]` | While `$FF0032 > 0`, decrements `$FF0032` and emits 2×6 hardware sprites (24 chars/line) from VRAM `$F120` (tiles `$E789..`) at `Y=$B0` (`X=$C4`) and `Y=$BA` (`X=$C0`) |
| `$028CE0` | `driving_stage_banner_update` | `[verified]` | Calls `$028C78`, ticks down `$FF1782` (`$1E -> 0`): tick `$1E` runs `$028D44` (`driving_mission_init`), tick `1` runs `$028DA4` (upgrade banner / start hint -> DMA `$FF68F2` to `$F120`, sets `$FF0032`) |
| `$028D64` | `stage_ammo_init` | `[verified]` | Clears `$FF179A`/`$FF179C`, sets `$FF179E = 5` (nets) and `$FF17A0 = 10` (magnum) |
| `$028F5E` | `driving_pullover_update` | `[verified]` | Checks `$FF174C`; counts `$FF1762` `0..$1E`, steers car right via `$02A43C` (+285 X), then jumps to `$0291D0` -> `$0332DA` |
| `$029052` | `driving_autobrake_pullover` | `[verified]` | When `$FF166A != 0` (and not spinning out `$FF1666` or recentering `$FF172A`), locks input (`$FF0022 = 1`), auto-brakes via `$0293DA`, and sets `$FF174C = 1` once `$FF163C < $32` |
| `$0292BC` | `driving_read_input` | `[verified]` | Driving controls (Up=accel, Down=brake, L/R=steer, B=shoot); skipped when `$FF0022 != 0` |
| `$029576` | `driving_roadside_spawn_types` | `[verified]` | 4-word roadside type list (`$0000`, `$0003`, `$000D`, `$000E`): types `0`/`13`/`14` are green trees, type `3` is the `16×29` orange roadside arrow sign (`$02957E` holds 16-byte type descriptors) |
| `$029B12` | `driving_road_end_sentinel` | `[verified]` | End-of-road segment pointer marking arrival in all mission road lists (`$0297FC`, `$029888`, `$029910`, `$02999C`, `$029A28`) |
| `$02A97C` | `driving_draw_sprite` | `[verified]` | Driving wrapper around `$00083C` (`draw_metasprite`): clears `$FF0074`, offsets `d1 += $20`, `d2 += $10`, clamps `d0 <= $FD` |
| `$02A4A2` | `master_mission_table` | `[verified]` | 8 bytes/entry, 1-indexed by `$FF1734 = 1..11` (`+0..3` road ptr, `+4` driving min, `+5` on-foot min, `+6..+7` unused `0x00` in vanilla). Only referenced at `$0256E2` (driving) & `$02AA56` (on-foot). On-foot vanilla mins (`1..11`): `4, 5, 5, 6, 5, 3, 8, 5, 8, 7, 9`; Driving mins: `6, 6, 6, 6, 6, 6, 6, 7, 8, 9, 9` |
| `$02A846` | `driving_upgrade_banners` | `[verified]` | 4 × 48-byte (2 lines × 24 chars) uppercase strings for car upgrade awards (`DUAL STAGE TURBO CHARGER`, `HYDRAULIC WHEEL RAMS`, `RAPID FIRE 20MM CANNON`, `FIVE NUKE'EM EXPLOSIVES`) |
| `$02A932` | `rng_next` | `[verified]` | LFSR PRNG updating `$FF16EE`, returns random byte replicated across `d0` |
| `$02A960` | `play_sfx` | `[verified]` | Plays Z80 SFX ID in `d0` (jumps to `$025312`). Confirmed on-foot IDs: `#$0A` death, `#$0B` dive-roll, `#$0C` hurt grunt, `#$12` Magnum gunshot, `#$14` footstep, `#$15` enemy gunshot, `#$16` item pickup chime, `#$1D` crisp percussive "ch", `#$1E` sharp metallic "chik" |
| `$02AA10` | `onfoot_player_pos_init` | `[verified]` | Resets on-foot scroll counters, `$FF1764 = $64`, `$FF1766 = $44`, `$FF254C = 0`, then falls into `$02AA5A` (jumped to at `$033418` after `$02AF00`) |
| `$02AA5A` | `onfoot_mission_timer_init` | `[verified]` | Reads `$02A4A2[$FF1734 * 8 + 5]` -> `$FF1778` (minutes) and clears `$FF177A` (seconds) at `$02AA6E` |
| `$02AA9E` | `onfoot_building_exit_restore` | `[verified]` | Restores saved outdoor camera/player state (`$FF003C..$FF0044` -> `$FF0024`/`$FF0028`/`$FF1764`/`$FF1766`/`$FF2558`), subtracts `#$40` from `$FF1764` at `$02AAD0` in vanilla (hooked by `tighter_scroll_deadzone` to shift camera `-4` tiles instead), sets `$FF003A = 1`, and disables building door (`$02AFA4`) |
| `$02AC94` | `onfoot_building_enter_init` | `[verified]` | Loads building interior map (`$FF25AC = 1` at `$02AD58`, `$FF1764 = $6A` at `$02AD48`, `$FF1766 = $30`) when entering a `#$62` door from the street (`$0302E2`) |
| `$02AEBE` | `onfoot_magnum_init` | `[verified]` | Initializes `$FF17A0 = 10` (`$0A`) on entering on-foot stage (`$02AF54` initializes `$FF179E = 5`) |
| `$02AF00` | `onfoot_stage_vars_init` | `[verified]` | Initializes on-foot stage clip bounds (`$FF0076..$FF007C`), scroll override `$FF25AC = 0`, and net ammo `$FF179E = 5` (called at `$033412`) |
| `$02B072` | `onfoot_draw_health_bar` | `[verified]` | Redraws on-foot HUD health bar from `$FF25AE >> 1` (max `$48` = 72 px) |
| `$02B1EC` | `hud_print_ticker` | `[verified]` | Renders 30-char HUD status string from `a6` into `$FF8C12` buffer (used for `"RELOADING"` at `$032592` and blank clear at `$0325B2`) |
| `$02B3B8` | `enemy_spawn_init` | `[verified]` | Allocates an enemy slot in `$FF28A8`/`$FF2A1C`, zero-clears all 50 bytes (`$00..$31`), and initializes enemy type (`d0 == $54` -> `$02B582` boss spawn: `$0E(a1)=$14`, `$16(a1)=1`, `$27(a1)=$0A` HP) |
| `$02B8C6` | `onfoot_scroll_update` | `[verified]` | Guards `$FF0022`/`$FF0038`, then at `$02B8DA` checks Left (`bit 2`) / Right (`bit 3`) in `$FF2546` and calls `$02E6F0` (`scroll_left`) or `$02E776` (`scroll_right`) using `$FF2514` (hooked at `$02B8DA` by `tighter_scroll_deadzone` for continuous 60% directional look-ahead panning) |
| `$02C43A` | `enemy_wounded_cooldown` | `[verified]` | Non-boss wounded behavior *(stock bug: `$02C456` runs `lsr.b #1, $f(a1)` every tick, zeroing attack cooldown mask in 4 ticks)* |
| `$02D022` | `enemy_attack2_crouch` | `[verified]` | Enemy attack type 2 (`$18` damage) crouch check; vanilla checks only `$FF251A` (forgetting `$FF253E` crouch-shoot; fixed in `onfoot_bugfixes`) |
| `$02D084` | `player_take_damage_standing` | `[verified]` | Wrapper around `$02F972` used by enemy gunshots (`$02D0F8`, `$02D188`); skips damage when crouched (`$FF251A == 4`) or crouch-shooting (`$FF253E != 0 && $FF2542 != 0 && $FF2540 == 0`) |
| `$02D2A6` | `enemy_throw_type01` | `[verified]` | Spawns flat thrown object types `0`/`1` (`d0 = $0D(a1) - 6`) via `$02DEBA` at `d2 = enemy_y - 6 + 15 + $1E(a1)` (`$02D2BC` `#$000F` patched to `#$0005` by `duck_under_throws` to raise throws `-10` px over crouched hair) |
| `$02D442` | `enemy_throw_type2` | `[verified]` | Spawns flat thrown object type `2` (`d0 = 2`, spinning `$031CCE`) via `$02DEBA` at `d2 = enemy_y - 6 + 15 + $1E(a1)` (`$02D458` `#$000F` patched to `#$0005` by `duck_under_throws`) |
| `$02D478` | `enemy_throw_grenade` | `[verified]` | Spawns lobbed grenade type `3` (`d0 = 3`, `+$1E = 1` arc/explosion) via `$02DEBA` at `d2 = enemy_y - 6 + 15 + $1E(a1)` (kept untouched so ground explosion aligns with floor) |
| `$02DBCE` | `wall_turret_update` | `[verified]` | Wall-mounted rocket turret (`$02DBD0`..`$02DC96`); draws emerging rocket at `d2 = enemy_y - 7 + $1E(a1) + $0E` (`$02DC48`) and launches types `4`/`5` (`$031CDC`/`$031CDE`) at `$02DC8C` |
| `$02DCD2` | `enemy_screen_pos` | `[verified]` | Converts enemy `(a1)` map pointer + `$14(a1)` X offset relative to camera `$FF2558`/`$FF25D4` into screen `(d1, d2)` |
| `$02DD22` | `enemy_death_anim` | `[verified]` | Plays enemy/boss death splatter & corpse animation (`$031C38` table) when `$24(a1) != 0` |
| `$02DDF4` | `onfoot_tick_counters` | `[verified]` | Called once per 15 FPS tick at `$0336C2`; flips `$FF1720` (`onfoot_odd_tick`) and advances `$FF25E0` (`0..31`) |
| `$02DEBA` | `enemy_spawn_projectile` | `[verified]` | Spawns enemy projectile/thrown object (`d0` = type `0..5` from `$031A82`) into `$FF2870`/`$FF290C`. Type `3` sets `+$1E = 1` (lobbed grenade/arc). 50% RNG (`$FF261A & 8` at `$02DF28`) sets `+$12 = 1` (1 px/2-tick downward drift) |
| `$02E020` | `record_pickup_or_mine` | `[verified]` | Appends 6-byte `(d0, d1)` to `$FF2BAC` using `$FF2624` *(stock bug: unbounded, overflows into `$FF2C9C` past 40 entries; capped in `onfoot_bugfixes`)* |
| `$02E070` | `enemy_projectiles_update` | `[verified]` | Updates active `$FF290C` projectiles. Crouch check at `$02E166` -> `$02E1C2` (`cmpi.w #$2, $14(a1)`) only avoids projectiles whose accumulated Y drop `+$14 < 2`. Explosions (`$02E23E`, `+$1C == 3`) deal `$47` damage *(stock bugs at `$02E274`: missing `ext.l` on `d0..d3` before 32-bit `$026B8C` and no `$FF2552`/`$FF251E`/`$FF256C` guards)* |
| `$02E6F0` | `scroll_left` / `$02E776` `scroll_right` | `[verified]` | Scrolls on-foot playfield/camera by `$FF2514` pixels (safe no-op when `$FF2514 == 0`) |
| `$02E7CC` | `onfoot_player_update` | `[verified]` | Main on-foot player state/input/render dispatcher called from `$0335CA` |
| `$02EA20` | `onfoot_stand_up_trigger` | `[verified]` | If Up pressed (`$FF2546` bit 0) and `$FF251A != 0`, sets `$FF251C = 1` |
| `$02EA94` | `onfoot_fire_dispatch` | `[verified]` | Reads `$FF161A` bit 4 (B) and branches to `$02F052` (`onfoot_fire_button`); hooked by `dedicated_weapon_buttons` to dispatch B -> Magnum and C (bit 5) -> Net Gun |
| `$02EC46` | `onfoot_crouch_update` | `[verified]` | Handles ducking (`$FF251A` `0->1->2->3->4` on Down), sticky crouch (`$FF251C == 0`), and standing up (`4->3->2->1->0` at `$02ECCA`) |
| `$02ED04` | `onfoot_jump_roll` | `[verified]` | A-button (`bit 6`) forward dive-roll (`$FF251E = 1..11`). Runs before `$02EE8C` so works while walking; blocked by wall tiles `2/3` ahead, `$FF2576 <= 15` stamina, crouch, or shooting |
| `$02EE8C` | `onfoot_walk_update` | `[verified]` | Wall-checked horizontal walking (`8` px/tick, scroll deadzone `$5A..$B4`, sets `$FF2514` & `$FF1764`, advances `$FF253A`, footstep SFX `#$14`, sprites `$00..$0F`) |
| `$02F052` | `onfoot_fire_button` | `[verified]` | B-button fire entry from `$02EA9E`. Vanilla `$02F06E..$02F08D` aborts crouched Net Gun shots and forces `$FF251C = 1` (NOPed by `dedicated_weapon_buttons`); checks `$FF179C` reload lockout (`$02F098`), splits Net Gun (`$02F0AC`) vs Magnum (`$02F0E0`) |
| `$02F0E0` | `onfoot_magnum_ammo_check` | `[verified]` | Decrements `$FF17A0`; on 0, refills `$FF17A0 = 10`, sets `$FF179C = 20` (`$14`), prints `"RELOADING"` (`$032592`) via `$02B1EC` |
| `$02F186` | `onfoot_shoot_init` | `[verified]` | Initiates standing (`$02F1FC` R / `$02F316` L) or crouched (`$02F27C` R / `$02F398` L) draw/fire/holster sequence; used by both Magnum and Net Gun |
| `$02F434` | `onfoot_shoot_draw` | `[verified]` | Draw-weapon animation (`$FF2540` countdown using `$03102C`/`$0310D8` standing, `$031044`/`$0310F0` crouched) |
| `$02F478` | `onfoot_shoot_fire` | `[verified]` | Fire-weapon animation (`$FF2542`: 2=aim, 1->0=draws muzzle flash `$20/$21` at `$02F4EA..$02F500` & plays SFX `#$12` at `$02F506..$02F50A` unconditionally in vanilla even for Net Gun, then calls `$02F5F4`; `$FF253C` ready-stance cooldown) |
| `$02F562` | `onfoot_shoot_holster` | `[verified]` | Holster-weapon animation (`$FF2544`); crouched shot exit at `$02F58A` sets `$FF251A = 4` and vanilla `$02F59E` does `ori.w #2, d0` before `bra $02EAD0` |
| `$02F5F4` | `onfoot_spawn_projectile` | `[verified]` | Allocates slot in `$FF2894`/`$FF2654` and spawns Magnum bullet (`$FF257E == 0`) or Net Gun snare (`$FF257E != 0`, checks `$FF179E > 0`) *(stock bug at `$02F634`: `move.w #$22, d1` clobbers muzzle X before `$02F65E` wall raycast)* |
| `$02F89E` | `player_death_timer_tick` | `[verified]` | Called every tick via `$02F762` -> `$02F820`. Decrements `$FF254E`/`$FF2550`/`$FF2552` while dying, or immediately clears `$FF254E` & `$FF2550` at `$02F90E` whenever `$FF2552 == 0` (non-lethal hit) |
| `$02F91C` | `onfoot_stamina_update` | `[verified]` | Called once per 15 FPS tick via `$02F72E` (`$02F768`). Draws stamina indicator sprite (`$86B3`) at `x = $DE + max(0, $FF2576)`, `y = $13A`, then increments `$FF2576` by `+1` up to `$26` (38) when `$FF1720 == 0` (every 2nd tick = 7.5 Hz) |
| `$02F972` | `player_take_damage` | `[verified]` | Central on-foot damage handler (`d0` = damage). Subtracts `d0` from `$FF25AE` and redraws HUD bar (`$02B072`) — **no** flinch, blink, palette flash, i-frames, or hurt SFX on non-lethal hits. On `<= 0`, decrements `$FF2628`, sets `$FF2552 = $19`, and plays death SFX `#$0A` |
| `$02F9E4` | `onfoot_timer_tick` | `[verified]` | Called once per 15 FPS tick via `$02F75E` -> `$02F9D8`. Decrements `$FF264C` (reload `#$4` at `$02FA16` -> 20 frames/sec = 3× real time), decrements `$FF177A`/`$FF1778`, triggers timeout at `0:00` |
| `$02FBFE` | `onfoot_weapon_switch` | `[verified]` | Toggles `$FF257E` on C button press (`0` = Magnum, non-zero = Net Gun) |
| `$02FE30` | `onfoot_collision_update` | `[verified]` | Updates wall-block flags `$FF257A`/`$FF257C` and map pointer `$FF2572` from player X and scroll position *(stock bugs: landmine `$02FFDA` does `clr.l $ff2572.l` leaving it NULL for subsequent callers; `$03001C` writes OOB if all 8 projectile slots full)* |
| `$030280` | `onfoot_door_transition` | `[verified]` | Triggered by tile type `#$62` at `$0300B0` (skipped when `$FF003A != 0`). If `$FF25AC == 0` (street), saves `$FF0024`/`$FF0028`/`$FF1764`/`$FF1766`/`$FF2558` to `$FF003C..$FF0044` and jumps to `$02AC94` (enter building); if `$FF25AC != 0` (interior), jumps to `$02AA9E` (exit building) |
| `$0303A0` | `onfoot_latch_input` | `[verified]` | Copies `$FF161A` -> `$FF2546`, updates `$FF254C` (facing) and `$FF25A2` (Up/Down); `$0303F6` handles `$FF2570 != 0` lock (`$030412`: `andi.w #$80, d1`) |
| `$03045E` | `boss_dispatch_and_stage1` | `[verified]` | Boss AI dispatcher jumped to from `$02C18C`/`$02C198` (`$0E(a1) >= $14`, `$FF1734 != 8`). Handles Stage 1 boss Dan Butch (`$03045E..$030653`: barrel `$015D`/`$00F4`, idle `$015B`/`$00F2`, push `$015C`/`$00F3`, sprite select hooked at `$0305A4..$0305C3` by `stage1_boss_behavior`) before dispatching Stage 2+ at `$03066E` |
| `$0309B4` | `onfoot_elevator_enter` | `[verified]` | Inside `$030930` elevator entry check: copies `(a3)` -> `$FF25EA`, sets `$FF256C = 1` (`elevator_active`), `$FF2570 = 1`, `$FF2520 = 1`, `$FF0050 = $FF`. Hooked by `onfoot_start_hint` to detect first entry into a 3+ floor elevator |
| `$030DD6` | `onfoot_draw_enemy_sprite` | `[verified]` | Adds `#$69` to `d0` and falls into `$030DDA` (`onfoot_draw_sprite` -> `$00083C`) |
| `$030DC2` | `play_hurt_sfx_0c` | `[verified]` | Register-preserving helper (`movem.l d0-d7/a0-a6`) that plays hurt grunt SFX `#$0C` via `$02A960` |
| `$030DDA` | `onfoot_draw_sprite` | `[verified]` | Clips `(d1, d2)` to playfield bounds and jumps to `$00083C` (`draw_metasprite`) |
| `$030DFE` | `onfoot_queue_player_sprite` | `[verified]` | Queues player `(d0, d1, d2)` into `$FF0052..$FF0056` (or draws via `$030DDA` when `$FF0050 != 0`) |
| `$030E20` | `walk_offset_tables` | `[verified]` | Right walk `dy` (`$030E20`, 8×4B) & `dx` (`$030E40`, 8×2B); Left walk `dy` (`$030E50`, 8×4B) & `dx` (`$030E70`, 8×2B) |
| `$030F10` | `crouch_frame_table_left` | `[verified]` | 4 entries × 6 bytes `(sprite_id, dx, dy)`: `($38,-7,+2)`, `($39,-7,+5)`, `($3A,-5,+7)`, `($3B,-8,+8)` |
| `$030F28` | `crouch_frame_table_right` | `[verified]` | 4 entries × 6 bytes `(sprite_id, dx, dy)`: `($33,-7,+2)`, `($34,-7,+5)`, `($35,-5,+7)`, `($36,-5,+8)` |
| `$031014` | `walk_wall_mask_table` | `[verified]` | 4-word input mask indexed by `($FF257A \| $FF257C) & 3` to block walking into walls/doors (`$03101C` = crouched L/R projectile spawn `(dx, dy)` offsets `(12,9)/(5,9)`, `$031024` = standing `(12,11)/(5,11)`) |
| `$03102C` | `shoot_sprite_tables` | `[verified]` | 6-byte `(sid, dx, dy)` tables for standing/crouched draw & fire: Stand Draw R `$03102C` (`$13/$12/$11`), Crouch Draw R `$031044` (`$37..$33`), Stand Fire R `$031068` (`$15/$14`), Crouch Fire R `$03107A` (`$17/$16`), Stand Draw L `$0310D8` (`$1B/$1A/$19`), Crouch Draw L `$0310F0` (`$3C..$38`), Stand Fire L `$031114` (`$1D/$1C`), Crouch Fire L `$031126` (`$1F/$1E`) |
| `$032592` | `hud_str_reloading` | `[verified]` | 30-byte HUD ticker string (`\\\\\\\\\\RE\LOADING\\\\\\\\\\`); `$0325B2` is the 30-space clear string |
| `$032732` | `suspect_briefing_table` | `[verified]` | 11 entries × 12 bytes (Missions 1–11 in order): Dan Butch, Dave Rock, Rob Krull, Bill Drune, Mike Metak, Kevin Zak, Bob Devio, Don John, Mike Grubb, Cam Davie, D.O.A. King Pin |
| `$032E3E` | `game_main_entry` | `[verified]` | Main title/restart entry point (reached from boot `$000360`, Game Over `$025788`, and Beat Game `$032E94`); clears `$FF0002`, clears `$FF0000..$FF4FFF`, runs RazorSoft logo (`$033C38`) and starfield (`$034420`), then enables VBlank (`$032E72: move.w #$2000, sr`). *(Note: Game Over/Beat Game re-enter here with `sr = $2000` still enabled!)* |
| `$033188` | `driving_main_loop` | `[verified]` | Driving stage main loop; calls `$0279F0` -> `$027B9E` (driving timer) at `$03325E` and paces to 4 VBlanks/tick (15 FPS) via `$FF006C` at `$0332C2` |
| `$0332DA` | `onfoot_level_init` | `[verified]` | Entry point for on-foot side-scroller from driving pull-over (`$0291E4`) |
| `$033428` | `onfoot_main_loop` | `[verified]` | Main on-foot loop; paces ticks to 4 VBlanks (`$0334DE`: `addi.w #4, d0` -> `$FF006C`; spin-wait at `$0336FA`–`$033706`); ticks down `$FF179C` reload timer at `$033570`; renders queued player sprite `$FF0052` via `$0336A0` |
| `$03370C` | `title_screen_main` | `[verified]` | Title screen setup, fade-in, and Start-wait loop: decompresses `TECHNOCOP` logo tiles (`$005F90` -> VRAM `$7B20`), loads 3 palettes (`$00647C` -> `$FF208A`) + Palette 3 copyright colors (`$0444` @ idx 11, `$0EEE` @ idx 15), calls `$033816`, fades in Palette 0 (`$03379A`, `$000520`), loads portrait/city (`$033906`), fades in Palettes 1–3 (`$0337CC`, `$000520`), loops `$025072` + `$000402` waiting for Start (`$0337D2..$0337E2`), then fades all 4 palettes out via `$00045C` |
| `$0337F2` | `title_logo_sprite_tables` | `[verified]` | 9-word X coordinate table (`$00F9..$019E`) and 9-word tile attribute table (`$033804`, Palette 0 tiles `$3D9..$439`) for the 9 `32×32` `TECHNOCOP` + `TM` title sprites |
| `$033816` | `title_screen_build_sprites` | `[verified]` | Emits 9 `TECHNOCOP` `32×32` sprites (`Y = $0124` at `$033818`, `d2 = $0F00`), renders 18 copyright `32×8` sprites (`VRAM $9000`, `d3 = $E480`, Palette 3), and jumps to `$0009BC` (which **reverses** `$FF009E` into `$FF031E` so last-emitted sprites get highest hardware priority `SAT[0..]`) |
| `$033C7E` | HV-Counter Frame Delay Loop | `[verified]` | Waits for `$C00008 == $E0` then `!= $E0`, decrements `$FF000A` until 0 (used during RazorSoft logo screen) |
| `$034420` | `intro_starfield` | `[verified]` | Title-screen starfield intro; clears & uses **`$FF0010..$FF060F`** (`64 × 24B` stars, writing `$00020000` into `$FF0068`), then clears RAM at `$03460C` on exit |
| `$065272` | `onfoot_sprite_ptr_table` | `[verified]` | 399-entry (`$000..$18E`) metasprite pointer table loaded into `$FF0084` at `$02ABE0` & `$02AD40` (relocated/extended to `$0195` by `stage1_boss_behavior`; `$FF0DD2` VRAM cache supports up to `$419`). Walk sprites `$00..$0F`: `[Piece 0=torso y=0, Piece 1=legs y=32]`. Stand shoot/draw `$12/$13/$14/$15` (R) & `$1A/$1B/$1C/$1D` (L): `[Piece 0=static legs y=30, Piece 1=torso, Piece 2=gun arm]` (all composite cleanly over walking legs via `$0336A0`); `$11`/`$19` has 4×4 Piece 0 at `y=15` (standing still only) |
| `$07F806` | `sprite_font_tiles` | `[verified]` | 50 × 32-byte 8×8 4bpp white-with-black-outline uppercase font tiles (`'A'`–`'r'`, pixel indices `[0, 11, 15]`; `'['`–`'d'` = `'0'`–`'9'`, `'q'`/`$71` = `'/'`), used by `$001378` for `"STAGE #"` and driving/on-foot overlays |

## Hardware / I/O Notes
- Genesis Controller 1 data port: `$A10003` (control `$A10009`)
- VDP Data: `$C00000`, VDP Control: `$C00004`
- SN76489 PSG (`$C00011` on 68000 / `$7F11` on Z80): **100% unused** by Technocop's Z80 sound driver (driver uses YM2612 FM/DAC at `$4000` exclusively) — free for custom 68000-driven PSG tone/white-noise SFX with zero channel contention `[verified]`
