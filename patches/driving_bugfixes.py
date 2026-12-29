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

3. FIX_STAGE_INIT_SPEED ($0255BE):
   `driving_init` ($02552E) resets `driving_car_z` ($FF1638) and `driving_gear`
   ($FF1630), but never clears `driving_rpm` ($FF163C), `driving_target_z_speed`
   ($FF1644), `driving_z_speed` ($FF1648), or steering/lateral velocity ($FF1650/
   $FF1654). If any forward velocity remained at the end of the previous stage's
   pull-over, the next driving stage starts with the road scrolling forward while
   the car is still reversing off the shoulder ($0290D6). Fix: clear all five
   velocity/RPM variables at $0255BE before calling `driving_mission_init` ($0256E0).

Cross-references: docs/MEMORY_MAP.md ($0255BE, $026644, $026A44, $FF163C, $FF1644,
$FF1648, $FF1650, $FF1654, $FF1684).
"""

from tools.rom_lib import RomImage

NAME = "Driving Stock Bugfixes"
DESCRIPTION = (
    "Fixes 16-bit speed-ramp compare (1-frame speed snapping), the Wheel Rams "
    "lateral mass typo, and residual speed leaking into driving stage start/pull-out."
)

FIX_SPEED_RAMP = True
FIX_WHEEL_RAMS_MASS = True
FIX_STAGE_INIT_SPEED = True


def apply(rom: RomImage) -> None:
    if FIX_SPEED_RAMP:
        rom.write_u16(0x02665A, 0xB287, expected=0xB247)   # cmp.w d7, d1 -> cmp.l d7, d1
        rom.write_u16(0x0266A6, 0x4481, expected=0x4441)   # neg.w d1     -> neg.l d1
        rom.write_u16(0x0266A8, 0xB287, expected=0xB247)   # cmp.w d7, d1 -> cmp.l d7, d1
    if FIX_WHEEL_RAMS_MASS:
        rom.write_u16(0x026B22, 0x266A, expected=0x253E)   # addi.w #$253E -> #$266A
    if FIX_STAGE_INIT_SPEED:
        cave_init_speed = rom.alloc_asm("""
            clr.w   0x00FF163C.l
            clr.l   0x00FF1644.l
            clr.l   0x00FF1648.l
            clr.w   0x00FF1650.l
            clr.l   0x00FF1654.l
            jmp     0x000256E0.l
        """)
        rom.patch_jsr(
            0x0255BE,
            cave_init_speed,
            expected=bytes.fromhex("4EB9000256E0"),
        )
