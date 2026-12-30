---
name: mame-verify
description: >-
  Run headless MAME verification, input injection, RAM inspection, and screenshot
  capture on Technocop (USA) Sega Genesis ROM builds. Use before handing any build
  to the user or when testing/debugging patched behavior in RAM.
---

# MAME Headless Verification (`mame-verify`)

Use this skill to verify patched *Technocop* ROMs headlessly in MAME (no GUI window needed, runs at ~9x–13x real-time inside the sandbox).

## Standard Verification Command

Run on the latest built ROM (`build/Technocop-Reslopped.md` by default):

```bash
python3 tools/verify.py
```

Or specify a ROM path explicitly (e.g., to compare against vanilla):

```bash
python3 tools/verify.py "Technocop (USA).md"
```

### What `tools/verify.py` Checks Automatically
1. **Genesis ROM header checksum** at `$018E` matches the 16-bit sum of `$000200`–EOF.
2. **Headless boot in MAME** (`mame genesis -video none -sound none -nothrottle`) using `tools/mame_verify.lua`.
3. **CPU/RAM freeze detection:** Fails if the 68000 PC stays inside a <= 12-byte loop AND all CPU registers + work RAM remain frozen for 180+ frames (catches checksum red screens, single- and multi-instruction hang loops, and hard exceptions without false-positiving on active HV/VBlank delay loops).
4. **Reaches Stage 1 gameplay:** Default scenario presses `P1 Start` on frames `540–555` (after the RazorSoft intro and Technocop title screen).
5. **Screenshots:** Captures `frame_0500.png` (title screen) and `frame_0960.png` (Stage 1 driving) into `build/verify_snaps/`. Inspect them with `read_file` whenever visual verification matters.

## Full Automated QA Suite (`tools/qa_suite.py`)

This project ships a single complete rework ROM (all 22 patches enabled; player choices live in the in-game Options Menu). Always QA the full patched ROM — no need to QA stock ROM or partial patch subsets. For regression testing across all 22 stages (`1D`–`11F`), all runtime Options Menu modes, all gameplay patches, all stock bugfixes, IPS round-trip verification, Stage 1 Boss → Stage 2, Game Over → Starfield → Restart, and Stage 11 Ending (with continuous Tier 1 68000 exception/SP/freeze/SAT/pickup/PSG/VDP invariant checks — see `docs/QA_PLAN.md`):

```bash
python3 tools/qa_suite.py
python3 tools/qa_suite.py --filter tier3   # Run a targeted subset
```

**Mandatory rule:** Whenever you fix a bug or add a feature, promote its verification into a permanent assertion in `tools/qa_harness.lua` (covering dirty-RAM handoffs, early/impatient inputs, exact `+0/+1/+2` VDP transition frames, and all-stage parity where applicable).

## Inspecting RAM & Custom Scenarios

### Watch RAM Addresses (Snapshots, Value Changes, or Frame Windows)
Pass `--watch` with comma-separated `0xADDR:SIZE` pairs (`SIZE` = `1`, `2`, or `4` bytes):
- Default: logs at every `--snaps` frame.
- `--watch-changes`: logs on **every frame** where any watched address changes value.
- `--watch-range START:END`: logs on **every frame** inside the inclusive `[START, END]` frame window (ideal for frame-accurate crouch/shoot animation checks).

```bash
python3 tools/verify.py build/Technocop-Reslopped.md \
  --frames 1200 \
  --snaps 500,960,1150 \
  --watch 0xFF0000:2,0xFF1234:1 \
  --watch-changes \
  --watch-range 950:1020
```

### Custom Input Scenarios
Pass `--scenario path/to/scenario.lua` where the Lua file returns a list of `{ start_f, end_f, button }` events:

```lua
-- Example scenario: start game, then hold Down and press B
return {
    { start_f = 540, end_f = 555, button = "P1 Start" },
    { start_f = 1000, end_f = 1060, button = "P1 Down" },
    { start_f = 1020, end_f = 1030, button = "P1 B" },
}
```

Valid `button` names on port `:ctrl1:mdpad:PAD`:
`P1 Up`, `P1 Down`, `P1 Left`, `P1 Right`, `P1 A`, `P1 B`, `P1 C`, `P1 Start`.

## MAME Genesis Lua Reference (Verified on MAME 0.289)
- **Screen tag:** `manager.machine.screens[":megadriv"]` (`scr:snapshot("name.png")`)
- **Main 68000 CPU:** `manager.machine.devices[":maincpu"]`
  - Program memory space: `cpu.spaces["program"]` (`read_u8`, `read_u16`, `read_u32`, `write_u8`, etc.)
  - Registers: `cpu.state["PC"].value` (iterate `pairs(cpu.state)` rather than assuming register key names)
- **P1 Joypad port:** `manager.machine.ioport.ports[":ctrl1:mdpad:PAD"]`
- **Clean exit:** `manager.machine:exit()`
- **Always pass** `-seconds_to_run <N>` as a safety timeout when running with `-video none`.
- **Memory/VDP Tap Gotchas (Verified on MAME 0.289):**
  - Always store tap handles returned by `mem:install_read_tap` / `mem:install_write_tap` in a global table (e.g. `_G.qa_taps = { ... }`) — unreferenced local handles can be garbage-collected by Lua, silently uninstalling the tap!
  - `vdp.spaces["videoram"]` on `:gen_vdp` (`sega315_5313`) only exposes the 16 KB SMS-mode address window (`address_mask = 0x3FFF`), NOT Genesis 64 KB VRAM (`$D000`/`$F000`). To verify Genesis VDP state (Reg 18 `$92xx`, SAT `$D000` DMA `$5000/$0083`, or HScroll `$F000..$F003` writes), tap `$C00004` + `$C00000` writes and cross-check RAM SAT buffer B (`$FF031E`).

## When Writing Custom One-Off MAME Lua Probes
For deeper reverse engineering (e.g., logging RAM diffs between frames or setting memory tap/watch hooks), put temporary scripts in `/tmp/` or scratch space, run MAME with `-cfg_directory /tmp/mame_technocop_cfg -nvram_directory /tmp/mame_technocop_nvram` (never touch the user's interactive `cfg/`/`nvram/` in the repo root), and record any confirmed RAM/ROM findings into `docs/MEMORY_MAP.md`.
