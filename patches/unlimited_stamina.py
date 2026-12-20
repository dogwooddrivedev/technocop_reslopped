"""
Unlimited Stamina (Free Dive-Rolls)
------------------------------------
Vanilla behavior:
  - $FF2576 (player_stamina) ranges from 0..$26 (0..38) and is rendered as a
    38-pixel indicator bar under the on-foot HUD timer by $02F91C
    (onfoot_stamina_update), which regenerates +1 every 2nd 15 FPS tick
    (7.5 Hz, gated by $FF1720 at $02F942).
  - The only consumer of stamina in the entire game is the A-button dive-roll
    at $02ED40..$02ED55 (onfoot_jump_roll):
        $02ED40: tst.w  $ff2576.l        ; abort if < 0
        $02ED46: blt.w  $2ee8c
        $02ED4A: subi.w #$f, $ff2576.l   ; subtracts 15 BEFORE checking!
        $02ED52: ble.w  $2ee8c           ; abort if <= 0 (leaves negative debt)
  - Pressing A when stamina is 0..15 fails the roll AND drives $FF2576 negative
    down to -15, adding up to ~2 extra seconds of invisible regen debt.

Patch:
  1. NOP $02ED40..$02ED56 so dive-roll never checks or subtracts stamina.
  2. Replace $02F942..$02F95E regen logic with `move.w #$26, $ff2576.l; rts`
     so the HUD stamina bar starts full on tick 0 and stays full.

Cross-references: docs/MEMORY_MAP.md ($02ED04, $02F91C, $FF1720, $FF2576).
"""

from tools.rom_lib import RomImage

NAME = "Unlimited Stamina"
DESCRIPTION = "Removes the stamina gate and negative-debt bug from dive-rolls while keeping the HUD stamina bar full."

MAX_STAMINA = 0x0026

VANILLA_ROLL_STAMINA_CHECK = bytes.fromhex(
    "4a7900ff2576"      # tst.w   $ff2576.l
    "6d000144"          # blt.w   $2ee8c
    "0479000f00ff2576"  # subi.w  #$f, $ff2576.l
    "6f000138"          # ble.w   $2ee8c
)

VANILLA_STAMINA_REGEN = bytes.fromhex(
    "4a7900ff1720"      # tst.w   $ff1720.l
    "66009a52"          # bne.w   $2939c (rts)
    "0c79002600ff2576"  # cmpi.w  #$26, $ff2576.l
    "6c009a46"          # bge.w   $2939c (rts)
    "527900ff2576"      # addq.w  #$1, $ff2576.l
)


def apply(rom: RomImage) -> None:
    # 1. Remove stamina check & subtraction from dive-roll ($02ED40..$02ED56)
    rom.nop_range(0x02ED40, 0x02ED56, expected=VANILLA_ROLL_STAMINA_CHECK)

    # 2. Keep $FF2576 pinned to MAX_STAMINA so the HUD bar stays full from tick 0
    keep_full = rom.write_asm(
        0x02F942,
        f"""
            move.w  #0x{MAX_STAMINA:04X}, 0x00FF2576.l
            rts
        """,
        expected=VANILLA_STAMINA_REGEN[:10],
        max_len=len(VANILLA_STAMINA_REGEN),
    )
    rom.nop_range(0x02F942 + len(keep_full), 0x02F95E, expected=VANILLA_STAMINA_REGEN[len(keep_full):])
