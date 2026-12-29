---
name: m68k-re
description: >-
  Reverse-engineer Motorola 68000 routines, RAM variables, sprite descriptors, and
  safe hook sites in Technocop (USA).md using Python capstone, binary xref scans,
  and headless MAME RAM/register probes.
---

# 68000 Reverse Engineering on *Technocop (USA)* (`m68k-re`)

Always check `docs/MEMORY_MAP.md` first so you never redo discovery work, and treat `Technocop (USA).md` as strictly read-only.

## 1. Quick 68000 Disassembly (`capstone`)

Use `tools.rom_lib.disassemble_m68k` directly from Python:

```bash
python3 -c '
from pathlib import Path
from tools.rom_lib import disassemble_m68k
rom = Path("Technocop (USA).md").read_bytes()
for line in disassemble_m68k(rom[0x02F478:0x02F562], 0x02F478):
    print(line)
'
```

## 2. Finding All ROM Cross-References to a RAM or ROM Address

Scan for the big-endian 32-bit absolute address (Technocop uses `.l` addressing almost everywhere for `$FFxxxx` RAM and `$02xxxx`/`$03xxxx` ROM):

```bash
python3 -c '
import struct
from pathlib import Path
from tools.rom_lib import disassemble_m68k

rom = Path("Technocop (USA).md").read_bytes()
target = 0x00FF179C
needle = struct.pack(">I", target)
idx = 0
while (pos := rom.find(needle, idx)) != -1:
    start = max(0, pos - 6)
    print(f"--- ref @ 0x{pos:06X} ---")
    for line in disassemble_m68k(rom[start:pos+10], start):
        print(" ", line)
    idx = pos + 1
'
```

## 3. Finding Truly Safe Scratch RAM (Critical Gotchas!)

A zero-hit direct 32-bit scan is **NOT** sufficient proof that a RAM address is unused! Always also check:
1. **Intro starfield (`$034420`):** Clears and overwrites **`$FF0010..$FF060F`** (`64 × 24B` stars). Note that on Game Over (`$025788 -> $032E3E`), `sr = $2000` (VBlank) remains enabled during the starfield! Keep VBlank-read scratch RAM outside `$FF0010..$FF060F` (e.g., scalar gap `$FF2640..$FF264B`) and clear/mute on `$032E3E`.
2. **Soft Reset (`$00020E`):** Skips the 64 KB RAM clear (`$00025C`). Always clear patch scratch RAM explicitly on stage init (e.g. `$028D4C` driving, `$02AA10`/`$033412` on-foot).
3. **Indirect / base-indexed & mode-shared buffers:** Check nearby pointers and cross-mode lifecycles before reusing RAM:
   - SAT buffers `$FF009E..$FF059D`, VRAM cache `$FF059E..`, `$FF0DD2..`
   - On-foot pickup pool **`$FF26F4..$FF2793`** (overlaps driving `$FF2700..$FF273F` — must clear in `driving_init` `$0255C4` before `driving_main_loop`!)
   - Projectile pools `$FF2654..`/`$FF2870..`/`$FF290C..`, collected pickup log `$FF2BAC..`, PCM mixer `$FF2C9C..`
   - Plane A/B nametable shadows **`$FF2E5A..$FF4059`** (DMA'd every on-foot tick — only scratch on title/init!)
   - Live on-foot visual tilemap **`$FF68F2..$FF8B51`** (vanilla driving `$028DDE` reuses it as scratch, so **NEVER** write to `$FF68F2` during on-foot gameplay!)
4. **VRAM double-buffer hazard on-foot:** `$030310` DMAs rebuilt gameplay sprite tiles into `$4AA0` (`$FF009C == 0`) or **`$8540..$BFE0`** (`$FF009C == $FFFF`, `$FF0098 + $FF0088`) **during active display** before `$03032E` waits for VBlank — overlapping pause mini-map canvas `$7000..$ADBF`!

## 4. Hook Safety Checklist (Before Writing a Patch)

- **Main loop timing:** Both driving (`$033188`) and on-foot (`$033428`) run at **15 FPS (4 VBlanks/tick)** via `$FF006C`. VBlank (`$00036A`) runs at **60 Hz**.
- **Register preservation:**
  - At VBlank `$00036A`, NO registers have been saved yet — any hook there must save/restore every register it touches (`movem.l ...,-(a7)`).
  - `$00064C` (VDP DMA) clobbers `d0`, `d2`, `a5`, `a6`; `$001378`/`$028BE0` clobber `d0`, `a0`, `a1`; `$00098E` (`emit_sat_sprite`) clobbers `a0`.
  - When hooking a subroutine entry or mid-loop site, disassemble both the caller and the instructions immediately following the hook site to verify live registers and condition codes.
- **Always use `expected=`** on every in-place write (`write_bytes`, `write_u16`, `nop_range`, `patch_jsr`, `patch_jmp`) so overlapping patches or offset mistakes fail loudly at build time.
- **Record all confirmed findings** in `docs/MEMORY_MAP.md` with `[verified]` tags.
