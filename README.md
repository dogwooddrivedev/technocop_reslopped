# Technocop Reslopped

Nobody likes Technocop! I remember seeing the screenshots in magazines and being baffled by the negative reviews. How could a game where you drive a Lambo and blast criminals into piles of gore not be the coolest thing ever?

Almost 4 decades later, I finally got the chance to play it. Wow! Does it suck! Conceptually awesome, but the controls and other design decisions are death by a thousand papercuts. I'm sure the original team was working under budget and time constraints, as well as having to actually code it instead of giving direction to Gemini. Still, with just a tweak here or there ...

It turned out to be 20+ tweaks, but I think I got it as good as it's gonna get without becoming a totally different game (or without my learning how to code™).


> **Note:** No copyrighted ROM files are included in this repository. You must supply your own legally obtained copy of `Technocop (USA).md` (`CRC32: 7459AD06`, 512 KB) to build or patch.

## Current Patches

All changes are clean, toggleable Python/68000 patch modules registered in [`patches/manifest.py`](patches/manifest.py):

### Gameplay & Feel Improvements
- **Snappy Shooting** (`patches/snappy_shoot.py`) — Removes gun-draw for faster first shots and trims holster animation.
- **Snappy Hold-to-Duck** (`patches/snappy_hold_duck.py`) — Hold Down to crouch, release to stand immediately.
- **Animated Magnum Reload** (`patches/animated_reload.py`, active by default) / **No Magnum Reload** (`patches/no_reload.py`, optional quick-switch) — Replaces vanilla's silent 1.33s Magnum reload lockout with a crisp 0.67s animated reload + custom SN76489 PSG `"CHK-CHIK!"` SFX that works while standing, walking (composited over walking legs), or crouched. Switch to unlimited shooting via `python3 tools/build.py --reload-mode unlimited` or by toggling `no_reload` / `animated_reload` in `patches/manifest.py`.
- **60% Look-Ahead Camera** (`patches/tighter_scroll_deadzone.py`) — Keeps 60% of the screen (`192` px) in front of Technocop in both directions (`player_x = 112` facing right, `180` facing left), immediately sliding the camera smoothly whenever you turn around (even while standing still, crouched, or reloading) with far-left outdoor edge and indoor row guards, plus a `-4`-tile building-exit camera shift (`$02AAD0`).
- **Shoot While Walking** (`patches/shoot_while_walking.py`) — Full run-and-gun movement, turning, and scrolling while firing standing shots (compositing the aiming/firing torso over animated walking legs, plus instant Down/A ready-stance cancel), and instant Left/Right turn-around while crouching and firing.
- **Real-Time Mission Timers** (`patches/realtime_mission_timer.py`) — Fixes both on-foot (vanilla 3×) and driving (vanilla 5×) UI timers to exact 1:1 real time (60 VBlanks/sec), rebalances all 11 driving (`1:15`–`1:45`) and on-foot (`1:30`–`4:30`) mission durations (`MM:SS`), and freezes the on-foot wrist timer once the stage boss is encountered (`$FF1798 != 0`).
- **Unlimited Stamina** (`patches/unlimited_stamina.py`) — Removes the stamina gate and negative-debt bug from A-button dive-rolls while keeping the HUD stamina bar full.
- **Magnum Ammo Meter** (`patches/magnum_ammo_meter.py`) — Repurposes the unused stamina meter to the right of the health bar into a Magnum magazine indicator that steps left with each shot down to zero and sweeps back to full over the 10-tick reload animation (stays pinned full in `--reload-mode unlimited`).
- **Driving Arrival & Pull-Over Polish** (`patches/driving_arrival_polish.py`) — Calibrates driving distance to count cleanly down to `00.0`, shortens the arrival lead-in from 3.33s to 1.33s, speeds up auto-braking pull-over (~2.2–2.7s total), and removes the late-crash road-reset trap.
- **Driving Start Auto-Accel & Control Hint** (`patches/driving_start_polish.py`) — Smoothly auto-accelerates the car to `030 MPH` at the start of every driving stage (yielding immediately to Down/brake or manual Up) and overlays `"UP/DOWN TO ACCELERATE/BRAKE"` / `"B TO FIRE CANNON"` for 3 seconds right after `"STAGE #"`.
- **Dedicated Weapon Buttons** (`patches/dedicated_weapon_buttons.py`) — Maps **B** directly to Magnum and **C** directly to Net/Snare Gun on-foot (no toggle), allows firing the Net Gun while crouched (removing vanilla's stand-up abort), removes the 2-second post-net reload lockout while keeping the 1-net-in-flight guard, and replaces the Net Gun's vanilla Magnum muzzle flash + gunshot SFX with a custom SN76489 PSG `"THWIP!"` sound.
- **On-Foot Start Control Hint** (`patches/onfoot_start_hint.py`) — Overlays `"A TO JUMP / B TO FIRE MAGNUM / C TO FIRE NET GUN"` centered above the player for 3 seconds at the start of every on-foot stage.
- **Duck Under Thrown Objects** (`patches/duck_under_throws.py`) — Removes the 50% RNG downward drift on non-explosive thrown objects (`$02DF28`) and fixes crouched ready-stance hurtbox checks (`$02E17C`, `$02D09A`) so ducking reliably dodges throws and shots.
- **Damage Feedback & Knockback** (`patches/damage_feedback.py`) — Adds hurt SFX (`#$0C`), 7.5 Hz player sprite blink, 0.80s invulnerability frames, and a short wall-safe knockback (10 px over 2 ticks) on non-lethal on-foot hits.
- **Stage 1 Boss Behavior** (`patches/stage1_boss_behavior.py`) — Replaces Dan Butch's frozen post-push stance with a custom-animated retreat: after shoving the toxic barrel, he sprints left to the far wall, cowers shivering in the corner, and turns with both hands raised in surrender as Technocop approaches (while remaining shootable/arrestable at any point).

### Original-ROM Bugfixes
- **On-Foot Stock Bugfixes** (`patches/onfoot_bugfixes.py`) — Fixes 10 verified bugs in the stock ROM:
  1. Magnum wall-raycast origin clobber (`$02F634`, eliminating vanishing right shots and left-wall pass-through) + symmetric ±32 px/tick bullet speed (`$02E334`).
  2. Landmine NULL map pointer (`$02FFDA`) + out-of-bounds enemy write when projectile slots are full (`$03001C`).
  3. Explosion hitbox missing `ext.l` & missing roll/elevator/death guards (`$02E28E`).
  4. Double-life-loss death guard when hit again while dying (`$02F982`).
  5. Stale respawn action state cleanup + 2.0s respawn invulnerability (`$02F8FC`).
  6. Wounded-enemy infinite-attack cooldown collapse (`$02C456`).
  7. SAT 80-sprite overflow & zero-sprite crash guard (`$0008CA`/`$00098E`/`$0009C8`).
  8. Enemy attack-type-2 missing crouch-shoot check (`$02D022`).
  9. 0-lives HUD pip typo (`$02F850`).
  10. Pickup array overflow into VBlank PCM audio state (`$02E020`).
- **Driving Stock Bugfixes** (`patches/driving_bugfixes.py`) — Fixes 2 verified bugs in the stock ROM:
  1. 16-bit `cmp.w`/`neg.w` on 32-bit speed delta (`$02665A`/`$0266A6`), eliminating 1-frame speed snapping during hard braking/collisions.
  2. Hydraulic Wheel Rams lateral mass typo (`$026B22`: `#$253E` → `#$266A`).

### Presentation & Menus
- **Title Screen "RE-SLOPPED" Wordmark** (`patches/title_reslopped.py`) — Shifts the vanilla `TECHNOCOP` title logo slightly up and left (`-8` px X, `-10` px Y) and flashes a custom anti-aliased, Bayer-dithered 12-color neon-pink `"RE-SLOPPED"` wordmark onto the bottom-right right after the title screen fades in.
- **Title Screen Options Overlay** (`patches/options_menu.py`) — Opens a Technocop-styled cyber-HUD overlay on title Start press (`> START` selected by default so pressing Start twice launches immediately) to configure **Time Limits** (`Adjusted` / `Original` / `Off`) and **Gun Reload** (`Automatic` / `None`) at runtime with RE-SLOPPED neon-pink highlights and custom SN76489 PSG menu blips.

## Building From Source

### Requirements
- Python 3.10+
- `m68k-elf-binutils` (`m68k-elf-as`, `m68k-elf-ld`, `m68k-elf-objcopy`)
- Optional (for automated headless verification): MAME + Python `capstone`

### Build
Place a clean `Technocop (USA).md` in the repository root and run:

```bash
python3 tools/build.py
```

Or build and run headless MAME verification in one step:

```bash
python3 tools/build.py --verify
```

Outputs are written to `build/`:
- `build/Technocop-Reslopped.md` — Patched ROM with recalculated Sega Genesis header checksum (`$018E`).
- `build/Technocop-Reslopped.ips` — Distributable IPS patch (binary diffs only).

## Applying the `.ips` Patch
A prebuilt distributable patch is included at [`build/Technocop-Reslopped.ips`](build/Technocop-Reslopped.ips) (contains only our binary diffs, no copyrighted ROM data). Apply it to a clean `Technocop (USA).md` (`CRC32: 7459AD06`) using any IPS patcher (such as [RomPatcher.js](https://www.marcrobledo.com/RomPatcher.js/), Flips, or Lunar IPS).

## Project Docs
- [`STATUS.md`](STATUS.md) — Current progress, build info, and playtest feedback.
- [`docs/DESIGN.md`](docs/DESIGN.md) — Active playtest notes, tuning log, and design goals.
- [`docs/MEMORY_MAP.md`](docs/MEMORY_MAP.md) — Documented 68000 ROM routines, RAM addresses, and sprite tables.
