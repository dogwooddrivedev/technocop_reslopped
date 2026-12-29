"""
patches/magnum_ammo_meter.py — Repurpose the unused stamina HUD meter as a Magnum ammo gauge.

Vanilla behavior ($02F91C..$02F941, onfoot_stamina_update):
  - Draws a single 8x8 indicator sprite ($86B3) on the meter to the right of the
    health bar at X = $DE + max(0, $FF2576), Y = $13A (range $DE..$104 = 0..38 px).
  - With `unlimited_stamina` enabled, stamina is no longer consumed so this meter
    sat permanently pinned at full right ($104).

Patched behavior:
  - Hooks $02F92C..$02F93B (right before `jsr $0000098E` draws the sprite, without
    conflicting with `unlimited_stamina` at $02F942) to position the indicator from
    remaining Magnum shots ($FF17A0) and reload progress ($FF179C):
      * Full magazine (10 shots): full right ($DE + 38 = $104).
      * Each Magnum shot ($FF17A0 = 9..1): steps left evenly across the 38 px bar.
      * 10th shot fired ($FF179C >= 10): hits zero at full left ($DE + 0).
      * During the 10-tick reload animation ($FF179C = 10 -> 1 -> 0): sweeps
        smoothly back from left to full right, landing at $104 as reload finishes.
  - When the in-game Options Menu is set to `GUN RELOAD: NONE` (`$FF006A == 1`),
    $FF17A0 stays at 10 and $FF179C stays at 0, so the meter remains pinned at full right.

Cross-references: docs/MEMORY_MAP.md ($02F91C, $02F0E0, $033570, $FF17A0, $FF179C).
"""

import struct

from tools.rom_lib import RomImage

NAME = "Magnum Ammo Meter"
DESCRIPTION = (
    "Repurposes the unused stamina meter to the right of the health bar into a "
    "Magnum magazine gauge that steps down per shot and refills over the reload animation."
)

# Tunable constants (fallbacks if animated_reload didn't set rom attributes)
METER_MAX_PX = 0x26            # 38 px full travel ($DE -> $104)
DEFAULT_MAG_SIZE = 10          # Vanilla Magnum magazine size
DEFAULT_RELOAD_ANIM_TICKS = 10 # Matches animated_reload's 10-tick reload animation ($FF179C = 10..1)

VANILLA_STAMINA_OFFSET = bytes.fromhex(
    "4A7900FF2576"  # tst.w  $ff2576.l
    "6F000008"      # ble.w  $2f93c
    "D07900FF2576"  # add.w  $ff2576.l, d0
)


def apply(rom: RomImage) -> None:
    mag_size = getattr(rom, "magnum_mag_size", DEFAULT_MAG_SIZE)
    reload_anim_ticks = getattr(rom, "reload_anim_ticks", DEFAULT_RELOAD_ANIM_TICKS)

    # Build 16-bit pixel offset lookup tables (0..METER_MAX_PX)
    ammo_offsets = [
        round(shots * METER_MAX_PX / mag_size)
        for shots in range(mag_size + 1)
    ]
    reload_offsets = [
        round(step * METER_MAX_PX / reload_anim_ticks)
        for step in range(reload_anim_ticks + 1)
    ]

    ammo_tbl = rom.alloc(len(ammo_offsets) * 2, align=2)
    rom.write_bytes(ammo_tbl, b"".join(struct.pack(">H", v) for v in ammo_offsets))

    reload_tbl = rom.alloc(len(reload_offsets) * 2, align=2)
    rom.write_bytes(reload_tbl, b"".join(struct.pack(">H", v) for v in reload_offsets))

    meter_hook = rom.alloc_asm(f"""
        movem.l d4/a0, -(a7)

        /* If reloading ($FF179C > 0), sweep indicator left -> right over reload anim */
        move.w  0x00FF179C.l, d4
        bgt.b   .reloading

        /* Not reloading: map $FF17A0 (0..mag_size) -> 0..METER_MAX_PX */
        move.w  0x00FF17A0.l, d4
        ble.b   .done
        cmpi.w  #{mag_size}, d4
        ble.b   .ammo_ok
        move.w  #{mag_size}, d4
    .ammo_ok:
        add.w   d4, d4
        lea     0x{ammo_tbl:08X}.l, a0
        add.w   0(a0, d4.w), d0
        bra.b   .done

    .reloading:
        /* Hold at 0 px during 10th-shot fire & reload frame 1 ($FF179C >= reload_anim_ticks) */
        cmpi.w  #{reload_anim_ticks}, d4
        bge.b   .done
        /* Progress = reload_anim_ticks - $FF179C (1..reload_anim_ticks-1) */
        neg.w   d4
        addi.w  #{reload_anim_ticks}, d4
        add.w   d4, d4
        lea     0x{reload_tbl:08X}.l, a0
        add.w   0(a0, d4.w), d0

    .done:
        movem.l (a7)+, d4/a0
        rts
    """)

    rom.patch_jsr(0x02F92C, meter_hook, expected=VANILLA_STAMINA_OFFSET[:6])
    rom.nop_range(0x02F932, 0x02F93C, expected=VANILLA_STAMINA_OFFSET[6:])
