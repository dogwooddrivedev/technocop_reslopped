# Technocop Reslopped

Nobody likes Technocop! I remember seeing the screenshots in magazines and being baffled by the negative reviews. How could a game where you drive a Lambo and blast criminals into piles of gore not be the coolest thing ever?

Almost 4 decades later, I finally got the chance to play it. Wow! Does it suck! Conceptually awesome, but the controls and other design decisions are death by a thousand papercuts. I'm sure the original team was working under budget and time constraints, so maybe ... with just a tweak here or there ...

It turned out to be around 20 tweaks, but I think I got it as good as it's gonna get without becoming a totally different game (or without my learning how to code™). Speaking of ...

## AI Use
I used Gemini *heavily* in creating this patch. The fun for me was identifying ways the game could be improved, and then figuring out solutions within the existing constraints of the rom and system. 


**Note:** No copyrighted ROM files are included in this repository. You must supply your own legally obtained copy of `Technocop (USA).md` (`CRC32: 7459AD06`, 512 KB) to build or patch.


## Improvements
### Gameplay
- [**Snappy Shooting**](patches/snappy_shoot.py) - Removes gun-draw for faster first shots and trims holster animation.
- [**Snappy Hold-to-Duck**](patches/snappy_hold_duck.py) - Hold Down to crouch, release to stand immediately.
- [**Animated Magnum Reload**](patches/animated_reload.py) (default) / [**No Magnum Reload**](patches/no_reload.py) (optional) - Replaces invisible reload delay with animation and sound effect. Optionally set to no reload.
- [**60% Look-Ahead Camera**](patches/tighter_scroll_deadzone.py) - Keeps 60% of the screen in front of Technocop.
- [**Shoot While Walking**](patches/shoot_while_walking.py) - Full run-and-gun movement.
- [**Real-Time Mission Timers**](patches/realtime_mission_timer.py) - Fixes both driving and on-fot timers to exact 1:1 real time. Rebalances all mission durations. Freezes the on-foot wrist timer once the stage boss is encountered; It didn't do anything after that point.
- [**Unlimited Stamina**](patches/unlimited_stamina.py) - Removes stamina. Did you know that every time you jumped, it used stamina? That's why sometimes you wouldn't jump.
- [**Magnum Ammo Meter**](patches/magnum_ammo_meter.py) - Repurposes the unused stamina meter to show remaining Magnum ammo.
- [**Driving Arrival & Pull-Over Polish**](patches/driving_arrival_polish.py) - Calibrates driving distance to count down to `00.0` instead of `00.4`. Reduces arrival sequence lead-in time, speeds up auto-braking pull-over, and removes weird behavior when crashing during this sequence.
- [**Driving Start Auto-Accel**](patches/driving_start_polish.py) - Auto-accelerates to `30 MPH` at the start of every driving stage.
- [**Driving Control Hint**](patches/driving_start_polish.py) - Displays basic controls at the start of Stage 1 driving. I'm not going to make you look up the instructions for this.
- [**Hydraulic Wheel Rams Side-Shove**](patches/hydraulic_wheel_rams.py) - Gives the Stage 5+ Hydraulic Wheel Rams a strong outward side-shove against traffic (launching cars across lanes and off the road) and cuts player lateral bounceback on side rams.
- [**On-Foot Control Hints**](patches/onfoot_start_hint.py) - Displays basic controls at the start of Stage 1 on-foot, and `"HOLD L/R TO EXIT ELEVATOR"` the first time you enter a 3+ floor elevator.
- [**Dedicated Weapon Buttons & Net Improvements**](patches/dedicated_weapon_buttons.py) - Maps **B** directly to Magnum and **C** directly to Net/Snare Gun on-foot. Allows firing the Net Gun while crouched. Removes the 2-second post-net reload lockout. Replaces the Net Gun's original muzzle flash + gunshot SFX with its own sound.
- [**Duck Under Thrown Objects**](patches/duck_under_throws.py) - Ducking now actually dodges thrown objects and gun shots, and thrown projectiles are raised so they visually sail cleanly over Technocop's head when crouched.
- [**Damage Feedback & Knockback**](patches/damage_feedback.py) - Adds slight knocback and invulnerability on non-lethal on-foot hits.
- [**Boss Behavior**](patches/stage1_boss_behavior.py) - Some bosses just stood there and let you kill them (boss 1, for instance). Now they at least show some emotion and self-preservation.

### Presentation & Menus
- [**Title Screen Options Overlay**](patches/options_menu.py) - Adjust some of the new settings on the title menu.
- **Additional Animations & SFX** - Gemini was able to repurpose some of the existing sprites to add new animations (e.g., boss 1 running away before surrendering) and create a reloading sfx with the 8-bit sound chip. I really appreciated its can-do attitude when I asked it to do stuff like that.

### Stock ROM Bugfixes
I asked Gemini to find any stock bugs. Assuming these are all legit, it's pretty cool that an agent can debug some random 40-year-old game.
- [**On-Foot Stock Bugfixes**](patches/onfoot_bugfixes.py) - Fixes 10 verified bugs in the stock ROM:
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
- [**Driving Stock Bugfixes**](patches/driving_bugfixes.py) - Fixes 2 verified bugs in the stock ROM:
  1. 16-bit `cmp.w`/`neg.w` on 32-bit speed delta (`$02665A`/`$0266A6`), eliminating 1-frame speed snapping during hard braking/collisions.
  2. Hydraulic Wheel Rams lateral mass typo (`$026B22`: `#$253E` → `#$266A`).

## Applying the `.ips` Patch
A prebuilt distributable patch is included at [`build/Technocop-Reslopped.ips`](build/Technocop-Reslopped.ips). Apply it to a clean `Technocop (USA).md` (`CRC32: 7459AD06`) using any IPS patcher (such as [RomPatcher.js](https://www.marcrobledo.com/RomPatcher.js/), Flips, or Lunar IPS).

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
- `build/Technocop-Reslopped.md` - Patched ROM with recalculated Sega Genesis header checksum (`$018E`).
- `build/Technocop-Reslopped.ips` - Distributable IPS patch (binary diffs only).

## Project Docs
- [`docs/MEMORY_MAP.md`](docs/MEMORY_MAP.md) - Documented 68000 ROM routines, RAM addresses, and sprite tables.
