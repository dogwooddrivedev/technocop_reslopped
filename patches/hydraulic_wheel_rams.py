"""
patches/hydraulic_wheel_rams.py — Punchier side-ramming for Hydraulic Wheel Rams (Stage 5+ driving).

Vanilla behavior:
  - Completing 4 stages awards the 2nd car upgrade, Hydraulic Wheel Rams ($FF1684 != 0,
    set at $028E36), which draws spinning spiked wheels ($028750) and quadruples the
    player's car mass ($0CCE -> $3338) in the 1D elastic collision math ($026A16..$026B66).
  - Because player steering velocity ($FF1654) is modest (~7–12 units/tick) and enemy cars
    recover laterally at +-8 units/tick ($026356/$026366), even with 4x mass a side-ram
    only nudges traffic ~20–30 units before it snaps right back into its lane.

Patched behavior:
  - Hooks $026B78 (`move.l d5, $ff1654.l`) at the end of `driving_car_collision`:
    When Hydraulic Wheel Rams are equipped ($FF1684 != 0) AND the hit is a side collision
    ($15(a1) != 0: <0 enemy on left, >0 enemy on right):
      1. Enforces a strong minimum outward lateral velocity (`SIDE_SHOVE_MIN_VEL`) on the
         struck car ($a(a1)) away from the V-Max, shoving traffic across lanes and off the
         shoulder (where vanilla's $025F1C off-road damage counter $18(a1) wrecks them).
      2. Dampens player post-collision lateral bounceback (`d5 >> PLAYER_BOUNCE_SHIFT`)
         written to $FF1654 so the V-Max stays planted instead of bouncing away.

Cross-references: docs/MEMORY_MAP.md ($026A44, $FF1634, $FF1654, $FF1684).
"""

from tools.rom_lib import RomImage

NAME = "Hydraulic Wheel Rams Side-Shove"
DESCRIPTION = "Gives Hydraulic Wheel Rams a strong outward side-shove impulse against traffic and reduces player lateral bounceback on side collisions."

# Tunable constants:
# Instant outward X knock-away (16.16 fixed point) applied to the struck car ($2(a1)) on
# side impact. Must be > $120000 (18 units) so enemy lane-snap ($02632A) cannot swallow the shove.
SIDE_SHOVE_INSTANT_DX = 0x00180000

# Minimum outward lateral velocity (16.16 fixed point) imparted to a side-rammed car ($a(a1)).
# Enemy cars recover at 8 units/tick ($026356/$026366); 44 units/tick ($002C0000) + 24 instant
# slides a rammed car ~168 units over ~6 ticks (~0.40s) — easily across lanes or off the shoulder.
SIDE_SHOVE_MIN_VEL = 0x002C0000

# Arithmetic right-shift applied to player post-collision lateral velocity ($FF1654) on side rams:
# 0 = vanilla (100%), 1 = 50% bounceback, 2 = 25% bounceback (planted tank feel).
PLAYER_BOUNCE_SHIFT = 2


def apply(rom: RomImage) -> None:
    if not (0 < SIDE_SHOVE_MIN_VEL <= 0x00FF0000):
        raise ValueError(f"SIDE_SHOVE_MIN_VEL out of range: 0x{SIDE_SHOVE_MIN_VEL:08X}")
    if not (0 <= PLAYER_BOUNCE_SHIFT <= 4):
        raise ValueError(f"PLAYER_BOUNCE_SHIFT out of range: {PLAYER_BOUNCE_SHIFT}")

    bounce_asm = (
        f"asr.l   #{PLAYER_BOUNCE_SHIFT}, d5"
        if PLAYER_BOUNCE_SHIFT > 0
        else "nop"
    )

    # Hook $026B78 (`move.l d5, $ff1654.l`, 6 bytes: 23C5 00FF 1654).
    # On entry:
    #   a1 = enemy car struct ($a(a1) = lateral velocity, $15(a1) = side direction byte)
    #   d0 = elastic enemy car lateral velocity (just stored to $a(a1) at $026B74)
    #   d5 = elastic player lateral velocity (to store to $FF1654)
    # Free to clobber: d0 (dead after $026B74), d5 (stored to $FF1654).
    wheel_ram_hook = rom.alloc_asm(f"""
        tst.w   0x00FF1684.l
        beq.b   .done
        tst.b   0x15(a1)
        beq.b   .done
        blt.b   .push_left

    .push_right:
        addi.l  #0x{SIDE_SHOVE_INSTANT_DX:08X}, 0x02(a1)
        cmpi.l  #0x{SIDE_SHOVE_MIN_VEL:08X}, d0
        bge.b   .apply_vel
        move.l  #0x{SIDE_SHOVE_MIN_VEL:08X}, d0
        bra.b   .apply_vel

    .push_left:
        subi.l  #0x{SIDE_SHOVE_INSTANT_DX:08X}, 0x02(a1)
        cmpi.l  #-0x{SIDE_SHOVE_MIN_VEL:08X}, d0
        ble.b   .apply_vel
        move.l  #-0x{SIDE_SHOVE_MIN_VEL:08X}, d0

    .apply_vel:
        move.l  d0, 0x0A(a1)
        {bounce_asm}

    .done:
        move.l  d5, 0x00FF1654.l
        rts
    """)
    rom.patch_jsr(0x026B78, wheel_ram_hook, expected=bytes.fromhex("23C500FF1654"))
