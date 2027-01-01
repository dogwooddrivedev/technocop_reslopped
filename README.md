# Technocop Reslopped

<img width="480" height="336" alt="01_title_screen" src="https://github.com/user-attachments/assets/378d2083-99cd-4ba4-b1e2-5cc3bb5793ed" />

Nobody likes Technocop! I remember seeing the screenshots in magazines and being baffled by the negative reviews. How could a game where you drive a Lambo and blast criminals into piles of gore not be the coolest thing ever?

~35 years later, I finally got the chance to play it, and it is what it is: A mediocre-at-best port of a mediocre-at-best computer game. It had the potential to be fun (if forgettable), but the controls and other design decisions lead to death by a thousand papercuts. It's shallow AND a struggle to play. But maybe with a few tweaks ...

It turned out to be around 20 tweaks, and I think this is as good as it's gonna get without becoming a totally different game (or without my learning to code™). Speaking of learning to code,

## AI Use
I used Gemini *heavily* in creating this patch. The fun for me was identifying ways the game could be improved, and then figuring out solutions within the existing constraints of gameplay and the ROM. I do not consider this project a labor of love. It was something I would only do if I could direct someone or something else, and Gemini was the perfect tool for the job.


**Note:** No copyrighted ROM files are included in this repository. You must supply your own legally obtained copy of `Technocop (USA).md` (`CRC32: 7459AD06`, 512 KB) to build or patch.


## Improvements
### Gameplay
- **Adjusted Mission Timers** - Fixes timers to real time. Rebalances all mission durations. Freezes the on-foot wrist timer once the stage boss is encountered.
- **Shoot While Walking** - Full run-and-gun action.
- **Faster Shooting** - Eliminates gun-draw for faster first shots and trims holster animation.
- **Increased look-ahead** - Keeps 60% of the screen in front of Technocop.
- **Hold to Crouch** - Hold Down to crouch, release to stand immediately.
- **Animated Magnum Reload** (default) / **No Magnum Reload** (optional) - Replaces invisible reload delay with animation and sound effect. Optionally set to no reload.
- **Magnum Ammo Meter** - Repurposes the unused stamina meter to show remaining Magnum ammo.
- **Dedicated Weapon Buttons & Net Improvements** - Maps **B** directly to Magnum and **C** directly to Net/Snare Gun. Allows firing the Net Gun while crouched or during Magnum reload. Removes the 2-second post-net reload lockout. Replaces the Net Gun's original muzzle flash + gunshot SFX with its own sound.
- **Duck Under Thrown Objects** - Ducking now consistently avoids damage from thrown objects and gun shots. They now sail cleanly over Technocop's head when crouched.
- **On-foot Damage Feedback** - Adds slight knockback and invulnerability on non-lethal on-foot hits. Makes it clear you got hit.
- **Boss Behavior** - Some bosses just stood there and let you kill them. Stage 1 boss runs away, cowers, and surrenders; Stage 2 boss now always faces Technocop and raises his arm to cast his smoke-teleport spell before vanishing.
- **Boss Defeat Lives Option & No Boss Spawn Heal** - Removes the silent full-health refill on boss spawn and makes boss-defeat extra lives an Options Menu toggle (`EARN LIVES: ON | OFF`, default `ON`) that displays `"EXTRA LIFE EARNED"` on the boss defeat banner and turns the rightmost life pip yellow when you have 6+ lives.
- **Unlimited Stamina** - Did you know that every time you jumped, it used stamina? That's why sometimes you wouldn't jump.
- **Driving Arrival & Pull-Over Polish** - Calibrates driving distance to count down to `00.0` instead of `00.4`. Reduces arrival sequence lead-in time, speeds up auto-braking pull-over, and removes weird behavior when crashing during this sequence.
- **Driving Start Auto-Accelerate** - Auto-accelerates to `30 MPH` at the start of every driving stage.
- **Improved Hydraulic Wheel Rams** - Enemy cars are now shoved by the Stage 5+ Wheel Rams.
- **Smashable Road Signs & Motorcycles** - The VMAX can't be stopped (except by trees and cars). Signs cause no damage or speed reduction, motorcycles cause a small amount.

### Presentation & Menus
- **Mini-Map** - On-foot stages now show a mini-map when paused. Revealed as player moves through the building.
- **Additional Animations & SFX** - Gemini was able to repurpose some of the existing sprites into new animations (e.g., boss 1 running away before surrendering), and to create new SFX. I appreciated its can-do attitude when I asked it to do stuff like that.
- **On-Screen Control Hints** - I'm not going to make you look up the instructions.
- **Title Screen Options Overlay**

### Stock ROM Bugfixes
I asked Gemini to find any stock bugs. Assuming these are all legit, it's pretty cool that an agent can debug some random 40-year-old game.
- **On-Foot Stock Bugfixes** - Fixes 10 verified bugs in the stock ROM:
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
- **Driving Stock Bugfixes** - Fixes 3 verified bugs in the stock ROM:
  1. 16-bit `cmp.w`/`neg.w` on 32-bit speed delta (`$02665A`/`$0266A6`), eliminating 1-frame speed snapping during hard braking/collisions.
  2. Hydraulic Wheel Rams lateral mass typo (`$026B22`: `#$253E` → `#$266A`).
  3. Residual speed/RPM not cleared on driving stage init (`$0255BE`), preventing forward road scroll during Stage 2–11 shoulder pull-out animations.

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
