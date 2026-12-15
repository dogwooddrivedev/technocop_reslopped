# Technocop Reslopped

Nobody likes Technocop! If you describe it to sometone and show them

> **Note:** No copyrighted ROM files are included in this repository. You must supply your own legally obtained copy of `Technocop (USA).md` (`CRC32: 7459AD06`, 512 KB) to build or patch.

## Current Patches

All gameplay changes are clean, toggleable Python/68000 patch modules registered in [`patches/manifest.py`](patches/manifest.py):

- **Snappy Hold-to-Duck** (`patches/snappy_hold_duck.py`) — Hold Down to crouch, release to stand immediately, with 2-tick (1 transition frame) transitions and instant mid-animation reversal.
- **Snappy Shooting** (`patches/snappy_shoot.py`) — Removes sluggish gun-draw windup for crisp 2-tick standing/crouched first shots and trims standing holster to 1 tick.
- **No Magnum Reload** (`patches/no_reload.py`) — Removes the silent 10-shot Magnum reload lockout (tunable clip size if reloading is revisited later).
- **Tighter Scroll Deadzone** (`patches/tighter_scroll_deadzone.py`) — Tightens and re-centers the on-foot horizontal camera deadzone around true visual screen center (`$5A..$B4` → `145..147` / `$91..$93`, ~±14 px around center, with a far-left edge fallback so edge doors/elevators remain reachable).
- **Shoot While Walking** (`patches/shoot_while_walking.py`) — Full run-and-gun movement, turning, and scrolling while firing standing shots, compositing the aiming/firing torso over animated walking legs (plus instant Down/A ready-stance cancel).
- **Real-Time Mission Timers** (`patches/realtime_mission_timer.py`) — Fixes both on-foot (vanilla 3×) and driving (vanilla 5×) UI timers to exact 1:1 real time (60 VBlanks/sec) and rebalances all 11 driving (`1:15`–`1:45`) and on-foot (`1:30`–`4:30`) mission durations (`MM:SS`).
- **Unlimited Stamina** (`patches/unlimited_stamina.py`) — Removes the stamina gate and negative-debt bug from A-button dive-rolls while keeping the HUD stamina bar full.
- **Driving Arrival & Pull-Over Polish** (`patches/driving_arrival_polish.py`) — Calibrates driving distance to count cleanly down to `00.0`, shortens the arrival lead-in from 3.33s to 1.33s, speeds up auto-braking pull-over (~2.2–2.7s total), and removes the late-crash road-reset trap.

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
