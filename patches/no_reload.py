"""
patches/no_reload.py — Removes the Magnum reload lockout in on-foot stages.

Vanilla behavior ($02F0E0–$02F105, Magnum branch of B-button fire handler at $02F052):
  - $FF17A0 (`magnum_ammo`) is initialized to 10 ($000A) at $028D78 (stage init) and $02AEBE
    (on-foot init). There is no Magnum ammo counter anywhere on the HUD.
  - Each Magnum shot decrements $FF17A0 (`subq.w #1, $ff17a0.l` at $02F0E0).
  - On the 10th shot ($FF17A0 hits 0):
      * Resets $FF17A0 = 10 ($02F0EA)
      * Sets $FF179C (`reload_timer`) = 20 ($0014) ticks = 80 VBlanks / ~1.33s ($02F0F2)
      * Prints "RELOADING" ($032592) to the HUD message bar via $02B1EC ($02F0FA)
      * Fires the 10th shot, then silently ignores all B-button presses at $02F098 while
        $FF179C counts down to 0 in the main loop ($033570), with no character animation or SFX.

Patched behavior:
  - When MAGNUM_MAG_SIZE is None (default): skips the ammo decrement ($02F0E0) and always
    branches past the reload trigger (`bra.w $02F106` at $02F0E6), so the Magnum never runs
    out of ammo, never locks out firing, and never prints "RELOADING".
  - When MAGNUM_MAG_SIZE is set to an int (1..65535): updates all three magazine-size
    immediates ($028D7A, $02AEC0, $02F0EC) from 10 to MAGNUM_MAG_SIZE.
  - Leaves Net Gun ammo ($FF179E, not shown on HUD) and net-in-flight state ($FF2580) untouched.

Cross-references: docs/MEMORY_MAP.md ($02F052, $02F0E0, $033570, $FF179C, $FF17A0).
"""

from tools.rom_lib import RomImage

NAME = "No Magnum Reload"
DESCRIPTION = "Removes the 10-shot Magnum reload lockout so the gun always fires without silent pauses."

# Tunable: None = infinite magazine (never reloads); int 1..65535 = custom clip size (vanilla: 10)
MAGNUM_MAG_SIZE: int | None = None


def apply(rom: RomImage) -> None:
    if MAGNUM_MAG_SIZE is None:
        # Skip `subq.w #1, $ff17a0.l` ($02F0E0..$02F0E5) and change `bne.w $2f106` ($02F0E6)
        # to unconditional `bra.w $2f106` so the reload block ($02F0EA..$02F105) is never entered.
        rom.nop_range(0x02F0E0, 0x02F0E6, expected=bytes.fromhex("537900FF17A0"))
        rom.write_asm(
            0x02F0E6,
            "bra.w . + 0x20",
            expected=bytes.fromhex("6600001E"),
            max_len=4,
        )
    else:
        if not (1 <= MAGNUM_MAG_SIZE <= 0xFFFF):
            raise ValueError(f"MAGNUM_MAG_SIZE must be 1..65535 or None, got {MAGNUM_MAG_SIZE}")
        rom.magnum_mag_size = MAGNUM_MAG_SIZE  # type: ignore[attr-defined]
        rom.write_u16(0x028D7A, MAGNUM_MAG_SIZE, expected=0x000A)
        rom.write_u16(0x02AEC0, MAGNUM_MAG_SIZE, expected=0x000A)
        rom.write_u16(0x02F0EC, MAGNUM_MAG_SIZE, expected=0x000A)
