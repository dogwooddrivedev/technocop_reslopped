"""
patches/driving_bugfixes.py — Fixes verified stock-ROM bugs in the driving stages.

1. FIX_SPEED_RAMP ($02665A, $0266A6):
   `driving_z_speed_ramp` ($026644) computes the 32-bit delta between target Z-speed
   ($FF1644) and current Z-speed ($FF1648), then compares it to the per-tick step d7
   (`move.l #$1F40, d7`) with 16-bit `cmp.w` / `neg.w`. Whenever the delta's low word
   happens to be <= $1F40 as a signed word (including $8000..$FFFF), the speed snaps
   straight to the target in a single frame instead of ramping (e.g. during crashes,
   gear changes, or hard auto-braking). Fix: use 32-bit `cmp.l` / `neg.l`.

2. FIX_WHEEL_RAMS_MASS ($026B20):
   With the Hydraulic Wheel Rams upgrade ($FF1684 != 0), three of the four collision
   momentum denominators add `#$266A` to the player mass, but the player lateral bounce
   at $026B20 adds `#$253E` (off by 300). Fix: use `#$266A` to match.

Cross-references: docs/MEMORY_MAP.md ($026644, $026A44, $FF1644, $FF1648, $FF1684).
"""

from tools.rom_lib import RomImage

NAME = "Driving Stock Bugfixes"
DESCRIPTION = "Fixes 16-bit speed-ramp compare (1-frame speed snapping) and the Wheel Rams lateral mass typo."

FIX_SPEED_RAMP = True
FIX_WHEEL_RAMS_MASS = True


def apply(rom: RomImage) -> None:
    if FIX_SPEED_RAMP:
        rom.write_u16(0x02665A, 0xB287, expected=0xB247)   # cmp.w d7, d1 -> cmp.l d7, d1
        rom.write_u16(0x0266A6, 0x4481, expected=0x4441)   # neg.w d1     -> neg.l d1
        rom.write_u16(0x0266A8, 0xB287, expected=0xB247)   # cmp.w d7, d1 -> cmp.l d7, d1
    if FIX_WHEEL_RAMS_MASS:
        rom.write_u16(0x026B22, 0x266A, expected=0x253E)   # addi.w #$253E -> #$266A
