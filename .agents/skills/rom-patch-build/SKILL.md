---
name: rom-patch-build
description: >-
  Author modular 68000 ROM patches in patches/, register them in patches/manifest.py,
  and build + verify build/Technocop-Reslopped.md and .ips via tools/build.py.
  Use whenever creating, modifying, toggling, or building a Technocop ROM patch.
---

# Modular ROM Patch & Build (`rom-patch-build`)

All ROM modifications in this repository MUST be reproducible Python patch modules in `patches/` built via `tools/build.py`. **Never modify `Technocop (USA).md`.**

## Creating a New Patch Module

1. Create a new file `patches/<short_name>.py` exporting `NAME`, `DESCRIPTION`, and `apply(rom: RomImage)`:

```python
"""
Brief explanation of what the vanilla 68000 code does and what this patch changes.
Include the exact ROM/RAM addresses (cross-referenced with docs/MEMORY_MAP.md).
"""

from tools.rom_lib import RomImage

NAME = "Example Patch Name"
DESCRIPTION = "Short summary of gameplay effect."

# Tunable constants at the top so future playtest adjustments are a 1-line edit
EXAMPLE_VALUE = 0x0010


def apply(rom: RomImage) -> None:
    # Always pass expected=... when patching existing ROM code/data so
    # accidental address mistakes or conflicts fail loudly at build time.
    rom.write_u16(0x012340, EXAMPLE_VALUE, expected=0x0004)

    # For code caves, use rom.alloc_asm() backed by m68k-elf-as:
    # cave = rom.alloc_asm("""
    #     move.w #0x0010, d0
    #     rts
    # """)
    # rom.patch_jsr(0x012350, cave, expected=b"...")
```

2. Register the module in `patches/manifest.py`:

```python
PATCHES: list[tuple[str, bool]] = [
    ("example_patch", True),
]
```

## Available `RomImage` & 68000 Helpers (`tools/rom_lib.py`)
- `assemble_m68k(source, origin=0)` — assembles 68000 assembly via `m68k-elf-as` (`-m68000 --register-prefix-optional --bitwise-or`) + `m68k-elf-ld` (with a `SUBALIGN(2)` linker script at `origin`) + `m68k-elf-objcopy`.
- `disassemble_m68k(code, origin=0)` — disassembles 68000 bytes via `capstone` for build/debug verification.
- `rom.write_asm(addr, source, expected=None, max_len=None)` — assembles in-place at `addr` (optional `max_len` guard).
- `rom.alloc_asm(source, align=2)` — allocates free ROM space, links/assembles at that exact address, and writes the bytes.
- `rom.write_bytes(addr, payload, expected=None)` — writes raw bytes; verifies `expected` bytes first if supplied.
- `rom.write_u8(addr, val, expected=None)` / `write_u16(...)` / `write_u32(...)` — big-endian (68000 native).
- `rom.nop_range(start, end, expected=None)` — fills `[start, end)` with 68000 `NOP` (`0x4E71`).
- `rom.alloc(size, align=2)` — allocates free ROM space starting at `$07FE4C` (436 trailing `0xFF` bytes) and automatically expands the ROM to 1 MB (`$0FFFFF`, updating header ROM end at `$01A4`) if needed. *(Verified safe: `$000310` boot checksum dynamically reads `$01A4`.)*
- `rom.patch_jsr(addr, target, expected=None)` / `rom.patch_jmp(addr, target, expected=None)` — writes 6-byte `JSR/JMP abs.l`.
- **Conflict detection:** `RomImage` automatically raises `ValueError` if two different patches write to the same ROM offset.
- **IPS RLE compression:** `build_ips()` automatically emits IPS RLE records for repeated runs (so 1 MB ROM expansion keeps `.ips` files small).

## Building & Verifying

Run build + headless MAME verification in one command:

```bash
python3 tools/build.py --verify
```

Outputs generated in `build/`:
- `build/Technocop-Reslopped.md` — Patched ROM with recalculated Genesis header checksum (`$018E`)
- `build/Technocop-Reslopped.ips` — Distributable IPS patch (with RLE compression)
- `build/build_manifest.json` — Applied patches, CRC32, checksum, free space used
- `build/verify_snaps/` — Headless MAME screenshots

## Post-Patch Requirements (Full Patched ROM Only)
We ship one complete rework ROM (all patches enabled; user choices live in the in-game Options Menu). Do not spend effort QA'ing partial patch subsets. Before finishing a patch or bugfix task, you MUST:
1. Confirm `python3 tools/build.py --verify` passes with exit code 0 AND run `python3 tools/qa_suite.py --filter <affected>` (or full `python3 tools/qa_suite.py` for critical fixes, shared-hook changes, new features, or user handoffs).
2. Add a permanent feature or regression assertion in `tools/qa_harness.lua` (never leave reproducers only in `/tmp/`).
3. Update `docs/BUGS.md` (check off fixed items), `docs/MEMORY_MAP.md` (new ROM/RAM discoveries), `README.md` (if user-visible behavior changed), `docs/DESIGN.md` (decisions & tunables), and `STATUS.md` (concise current build & **Next Up**).
