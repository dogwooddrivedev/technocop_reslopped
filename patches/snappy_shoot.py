"""
patches/snappy_shoot.py — Snappy on-foot weapon draw and holster timing (standing + crouched).

Vanilla behavior (on-foot main loop runs at 15 FPS / 4 VBlanks per tick):
  - Standing first shot ($02F1FC right / $02F316 left):
      * $FF2540 (draw) = 3 ticks -> $FF2542 (fire) = 2 ticks (aim + fire)
      * Total to first bullet: 5 ticks (20 VBlanks / ~333 ms).
      * $FF2544 (holster) = 3 ticks (12 VBlanks / 200 ms) of movement lock after cooldown.
  - Crouched first shot ($02F27C right / $02F398 left):
      * $FF2540 (draw) = 5 ticks if starting from standing ($FF251A == 0), or (6 - $FF251A)
        = 2 ticks if already crouched ($FF251A == 4) -> $FF2542 (fire) = 2 ticks.
      * Total to first bullet: 4 ticks (16 VBlanks / ~267 ms) when already crouched, or
        7 ticks (28 VBlanks / ~467 ms) for Down+Fire from standing.

Patched behavior:
  - Sets STAND_DRAW_TICKS = 0 and CROUCH_DRAW_TICKS = 0 (skipping the sluggish pre-aim
    draw frames, while keeping the 1-tick aiming pose in $FF2542 = 2 before firing on
    $FF2542 = 1).
  - Total to first bullet (standing, crouched, and Down+Fire): 2 ticks (8 VBlanks / ~133 ms),
    matching the exact 1-transition-frame / 2-tick feel of patches/snappy_hold_duck.py.
  - Reduces standing holster ($FF2544) from 3 ticks to 1 tick (4 VBlanks / ~67 ms).
  - Applies cleanly to both Magnum and Net Gun (both enter via $02F186).

Cross-references: docs/MEMORY_MAP.md ($02F186, $02F434, $02F478, $02F562, $FF2540-$FF2544).
"""

from tools.rom_lib import RomImage

NAME = "Snappy Shooting"
DESCRIPTION = "Removes sluggish gun-draw windup (2-tick / 1 aim-frame first shot, standing & crouched) and trims holster to 1 tick."

# Tunable constants (in 15 FPS game ticks; 1 tick = 4 VBlanks = ~66.7 ms)
# Note: Fire phase ($FF2542 = 2) already provides 1 aiming frame before spawning the bullet on tick 2.
STAND_DRAW_TICKS = 0      # Vanilla: 3 (0 = 1 aim frame -> fire on tick 2; 1 = 1 draw + 1 aim -> fire on tick 3)
CROUCH_DRAW_TICKS = 0     # Vanilla: 2 (already crouched) / 5 (Down+Fire from standing)
STAND_HOLSTER_TICKS = 1   # Vanilla: 3


def apply(rom: RomImage) -> None:
    # 1. Standing Right ($02F1FC): draw ($FF2540) and holster ($FF2544)
    rom.write_u16(0x02F252, STAND_DRAW_TICKS, expected=0x0003)
    rom.write_u16(0x02F262, STAND_HOLSTER_TICKS, expected=0x0003)

    # 2. Crouched Right ($02F27C): draw ($FF2540) and bypass `6 - $FF251A` override
    rom.write_u16(0x02F2D2, CROUCH_DRAW_TICKS, expected=0x0005)
    rom.nop_range(
        0x02F2FA,
        0x02F312,
        expected=bytes.fromhex("4A7900FF251A6700F7A67E069E7900FF251A33C700FF2540"),
    )

    # 3. Standing Left ($02F316): draw ($FF2540) and holster ($FF2544)
    rom.write_u16(0x02F36E, STAND_DRAW_TICKS, expected=0x0003)
    rom.write_u16(0x02F37E, STAND_HOLSTER_TICKS, expected=0x0003)

    # 4. Crouched Left ($02F398): draw ($FF2540) and bypass `6 - $FF251A` override
    rom.write_u16(0x02F3F0, CROUCH_DRAW_TICKS, expected=0x0005)
    rom.nop_range(
        0x02F418,
        0x02F430,
        expected=bytes.fromhex("4A7900FF251A6700F6887E069E7900FF251A33C700FF2540"),
    )
