"""
patches/tighter_scroll_deadzone.py — Tighten the on-foot horizontal camera scroll deadzone.

Vanilla behavior ($02EEF2..$02EF0E in `onfoot_walk_update`):
  - Screen width is 320 px ($0140, exact center = 160 px). Right-facing walk sprites are
    32 px wide (center at `player_x + 16`) and left-facing walk sprites are 24 px wide
    (center at `player_x + 12`), so true visual screen center is `player_x ≈ 146` ($92).
  - Vanilla scroll thresholds are `$5A` (90 px) on the left and `$B4` (180 px) on the right
    (90 px between thresholds, skewed ~11 px left of true center). Because the smooth ramp-in
    (`d2 < 10 -> d2 >> 1`) settles 12 px past each threshold, the player locks at
    `player_x = 77` ($4D) walking left and `player_x = 192` ($C0) walking right — a 115 px
    origin span (~47% of the screen including sprite width), leaving only ~96 px ahead when
    walking right and ~77 px ahead when walking left.

Patched behavior:
  - Tightens and re-centers the scroll thresholds symmetrically around true visual center
    `146` ($92):
      SCROLL_LEFT_EDGE  = $91 (145 px) -> locks walking left  at `player_x ≈ 134` (body center ~146)
      SCROLL_RIGHT_EDGE = $93 (147 px) -> locks walking right at `player_x ≈ 158` (body center ~174)
    This gives a super-tight, visually symmetric ~±14 px deadzone around screen center
    (ramp-in only), maximizing forward reaction space in both directions.
  - Far-left edge safety: when the camera is already pinned at the leftmost edge of a map
    (`$FF25AC == 0 && $FF002A == 0 && $FF0028 == 0`, matching `$02E6F0`'s scroll-left guard),
    walking left falls back to vanilla `$5A` so doors/elevators near the far-left edge of
    any floor remain reachable.
  - Stores the allocated helper address on `rom.scroll_deadzone_fn` so `shoot_while_walking`
    automatically shares the exact same tightened deadzone and far-left fallback.

Cross-references: docs/MEMORY_MAP.md ($02E6F0, $02EE8C, $FF0028, $FF002A, $FF1764, $FF2514).
"""

from tools.rom_lib import RomImage

NAME = "Tighter Scroll Deadzone"
DESCRIPTION = "Tightens and re-centers the on-foot horizontal camera deadzone to 145..147 (~±14 px around screen center) with a far-left edge fallback."

# Tunable thresholds (symmetric around true visual screen center player_x = 146 = 0x0092)
# Vanilla: LEFT = 90 (0x005A), RIGHT = 180 (0x00B4)
SCROLL_LEFT_EDGE = 145   # 0x0091 -> locks walking left  at ~134 px (body center ~146)
SCROLL_RIGHT_EDGE = 147  # 0x0093 -> locks walking right at ~158 px (body center ~174)

# Vanilla far-left fallback when camera cannot scroll left any further ($02E6F0)
VANILLA_LEFT_EDGE = 0x005A


def apply(rom: RomImage) -> None:
    if not (VANILLA_LEFT_EDGE <= SCROLL_LEFT_EDGE <= SCROLL_RIGHT_EDGE <= 0x00B4):
        raise ValueError(
            f"Invalid scroll deadzone edges: left=0x{SCROLL_LEFT_EDGE:04X}, right=0x{SCROLL_RIGHT_EDGE:04X}"
        )

    # Shared helper: given d1.w (+1 right, -1 left), returns d2.w = signed distance past edge
    calc_deadzone_d2 = rom.alloc_asm(f"""
        move.w  0x00FF1764.l, d2
        tst.w   d1
        bgt.b   .right_edge
        /* Walking Left: use tight threshold unless camera is pinned at far-left map edge */
        tst.w   0x00FF25AC.l
        bne.b   .tight_left
        tst.w   0x00FF002A.l
        bne.b   .tight_left
        tst.w   0x00FF0028.l
        bne.b   .tight_left
        subi.w  #0x{VANILLA_LEFT_EDGE:04X}, d2
        neg.w   d2
        rts
    .tight_left:
        subi.w  #0x{SCROLL_LEFT_EDGE:04X}, d2
        neg.w   d2
        rts
    .right_edge:
        subi.w  #0x{SCROLL_RIGHT_EDGE:04X}, d2
        rts
    """)

    # Expose helper address so downstream patches (e.g. shoot_while_walking) share it cleanly
    rom.scroll_deadzone_fn = calc_deadzone_d2  # type: ignore[attr-defined]

    # Patch $02EEF2..$02EF0E in `onfoot_walk_update` (28 bytes -> 6-byte JSR + 2-byte BRA.S + NOPs)
    expected_walk_deadzone = bytes.fromhex(
        "343900FF1764"  # 02EEF2: move.w $ff1764.l, d2
        "044200B4"      # 02EEF8: subi.w #$b4, d2
        "4A41"          # 02EEFC: tst.w  d1
        "6E00000E"      # 02EEFE: bgt.w  $02EF0E
        "343900FF1764"  # 02EF02: move.w $ff1764.l, d2
        "0442005A"      # 02EF08: subi.w #$5a, d2
        "4442"          # 02EF0C: neg.w  d2
    )
    rom.patch_jsr(0x02EEF2, calc_deadzone_d2, expected=expected_walk_deadzone[:6])
    rom.write_asm(0x02EEF8, "bra.s .+22", expected=expected_walk_deadzone[6:8], max_len=2)
    rom.nop_range(0x02EEFA, 0x02EF0E, expected=expected_walk_deadzone[8:])
