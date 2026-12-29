"""
patches/duck_under_throws.py — Make non-explosive thrown objects reliably duckable.

Vanilla behavior:
  1. In `enemy_spawn_projectile` ($02DEBA), after clearing `+$12(a1)` (dy) and `+$14(a1)`
     (accumulated Y drop), lines $02DF28-$02DF3B test bit 3 of the RNG (`$FF261A & $08`).
     On ~50% of throws, it sets `+$12(a1) = 1`, making the thrown object drift downward
     by 1 px every 2 ticks.
  2. In `enemy_projectiles_update` ($02E070), the crouch-dodge check at $02E1C2 is
     `cmpi.w #$2, $14(a1); bge $02E190`. Once a drifting throw drops just 2 pixels
     (after 4 ticks / ~0.27s of flight), ducking is completely ignored and the player
     takes full standing damage.
  3. Both $02E17C (thrown objects) and $02D09A (enemy gunshots) require `$FF2542 != 0`
     to recognize crouch-shooting (`$FF253E != 0`), so during crouched ready-stance
     (after a Down+Fire shot from standing, when `$FF251A == 0` and `$FF2542 == 0`),
     the player is treated as standing even though they are visually crouched.

Patched behavior:
  1. NOPs the 50% RNG downward-drift assignment at $02DF28-$02DF3B so non-explosive
     thrown objects (`+$1E == 0`) always fly flat and pass cleanly over a ducking player.
     (Lobbed grenades, type 3 / `+$1E == 1`, still arc and explode normally.)
  2. Replaces `tst.w $ff2542.l` with `tst.w $ff2544.l` (`shoot_holster_step`, which stays
     non-zero `5` throughout crouched aim/fire/ready-stance and clears to `0` at `$02F58A`
     once `$FF251A = 4` takes over) in both $02E17C (thrown objects) and $02D09A (enemy
     gunshots), so crouched ready-stance (`$FF253E != 0`, `$FF2542 == 0`, `$FF2544 != 0`)
     consistently counts as crouched while standing (`$FF2544 == 0`) can never falsely dodge.
  3. Raises the spawn Y of flat thrown objects (types 0/1 at $02D2BA and type 2 at
     $02D456) by `THROWN_PROJ_Y_SHIFT` (`-10` px, changing `addi.w #$000F, d2` to
     `addi.w #$0005, d2`) so projectiles sail cleanly over crouched Technocop's head
     (top of hair at `player_y + 8`) while still lining up with standing Technocop's
     head (`player_y + 0..11`). Lobbed grenades ($02D48C) and landmines ($030016)
     are untouched.

Cross-references: docs/MEMORY_MAP.md ($02D084, $02D2A6, $02D442, $02DEBA, $02E070, $FF251A, $FF253E, $FF261A).
"""

from tools.rom_lib import RomImage

NAME = "Duck Under Thrown Objects"
DESCRIPTION = "Removes random downward drift on thrown objects, raises their flight height to clear a ducking player's head visually, and fixes crouched ready-stance hurtbox."

# Vertical spawn-offset adjustment (px, negative = higher) for flat thrown objects
# (types 0/1 at $02D2BC and type 2 at $02D458). Vanilla applies -6 then +15 (+9 net -> Y=81),
# intersecting crouched Technocop's forehead (Y=76..86). -10 px (+5 -> -1 net -> Y=71) clears
# crouched hair cleanly while hitting standing Technocop squarely in the head (Y=68..79).
THROWN_PROJ_Y_SHIFT = -10


def apply(rom: RomImage) -> None:
    # 1. Remove 50% RNG downward drift (`+$12(a1) = 1`) at $02DF28..$02DF3B
    rom.nop_range(
        0x02DF28,
        0x02DF3C,
        expected=bytes.fromhex(
            "3E3900FF261A"  # move.w $ff261a.l, d7
            "02470008"      # andi.w #$8, d7
            "67000008"      # beq.w  $2df3c
            "337C00010012"  # move.w #$1, $12(a1)
        ),
    )

    # 2. Treat crouched ready-stance ($FF253E != 0, $FF2540 == 0, $FF2544 != 0) as crouched
    #    for both thrown objects ($02E17C) and enemy gunshots ($02D09A) by testing
    #    $FF2544 (`shoot_holster_step`, stays non-zero through ready-stance and clears at
    #    $02F58A) instead of $FF2542 (`shoot_fire_step`, which hits 0 at ready-stance end).
    rom.write_u16(0x02E180, 0x2544, expected=0x2542)
    rom.write_u16(0x02D09E, 0x2544, expected=0x2542)

    # 3. Raise spawn Y of flat thrown objects (types 0/1 at $02D2BA, type 2 at $02D456)
    if THROWN_PROJ_Y_SHIFT != 0:
        new_add_y = (0x000F + THROWN_PROJ_Y_SHIFT) & 0xFFFF
        rom.write_u16(0x02D2BC, new_add_y, expected=0x000F)
        rom.write_u16(0x02D458, new_add_y, expected=0x000F)
