"""
patches/tighter_scroll_deadzone.py — Tighten the on-foot horizontal camera scroll deadzone,
keep the camera centered on building exits, and add smooth camera catch-up.

Vanilla behavior:
  - `$02EEF2..$02EF2C` (`onfoot_walk_update`):
    - Screen width is 320 px ($0140, exact center = 160 px). Right-facing walk sprites are
      32 px wide (center at `player_x + 16`) and left-facing walk sprites are 24 px wide
      (center at `player_x + 12`), so true visual screen center is `player_x ≈ 146` ($92).
    - Vanilla scroll thresholds are `$5A` (90 px) on the left and `$B4` (180 px) on the right
      (locking at `77` left and `192` right).
    - Vanilla caps scroll speed (`$FF2514`) at `8` px/tick (equal to walk speed), so if
      anything places Technocop further past the deadzone than the lock point (building exit,
      interior spawn `$6A`, damage knockback), the camera can never catch up while walking
      in that direction (`new_x = x - 8 + 8 = x`).
  - `$02AA9E..$02AAD8` (exiting a building back onto the street):
    - Restores the saved outdoor camera (`$FF0024`, `$FF0028`, `$FF2558`) and screen X
      (`$FF1764`), then executes `subi.w #$40, $ff1764.l` (`$02AAD0`) to step Technocop
      64 px left of the door. Because the tightened deadzone enters buildings centered at
      `player_x ≈ 158` (instead of vanilla `~192`), subtracting 64 px shoved Technocop to
      `player_x ≈ 94` near the left edge of the screen.

Patched behavior:
  1. Centered tight deadzone (`SCROLL_LEFT_EDGE = 145`, `SCROLL_RIGHT_EDGE = 147`):
     - Locks walking left at `player_x ≈ 134` and walking right at `player_x ≈ 158` (~±14 px
       ramp-in around visual screen center), with vanilla `$5A` fallback at the far-left map
       edge (`$FF25AC == 0 && $FF002A == 0 && $FF0028 == 0`, matching `$02E6F0`).
  2. Smooth camera catch-up (`SCROLL_CATCHUP_BOOST = 3`, `SCROLL_CATCHUP_DIST = 16`):
     - When Technocop is >= 16 px past the deadzone edge (and not pinned at the far-left map
       edge), `$FF2514` gently exceeds walk speed by +3 px/tick (`11` px/tick, safely below
       `$02E6F0`/`$02E776`'s 15 px/tick single-tile limit) so the camera glides back to center
       after any off-center spawn, knockback, or transition.
     - Shared via `rom.scroll_delta_fn` so `shoot_while_walking` gets the exact same deadzone,
       far-left guard, and smooth catch-up.
  3. Building-exit camera shift (`$02AAD0`):
     - Instead of `subi.w #$40, $ff1764.l`, shifts the restored outdoor camera left by up to
       4 tiles (64 px = 2 metatile columns: `$FF0028 -= 4`, `$FF0024 -= $40`, `$FF2558 -= 4`,
       clamped at the far-left map edge with any unshifted remainder subtracted from `$FF1764`).
     - Technocop spawns in the exact same world spot (64 px left of the doorway) while staying
       centered on screen with full view-ahead distance immediately on frame 1.

Cross-references: docs/MEMORY_MAP.md ($02AA9E, $02AAD0, $02E6F0, $02E776, $02EE8C, $FF0024, $FF0028, $FF002A, $FF1764, $FF2514, $FF2558).
"""

from tools.rom_lib import RomImage

NAME = "Tighter Scroll Deadzone"
DESCRIPTION = "Tightens and re-centers the on-foot camera deadzone (145..147), shifts the camera on building exits, and adds smooth camera catch-up."

# Tunable thresholds (symmetric around true visual screen center player_x = 146 = 0x0092)
# Vanilla: LEFT = 90 (0x005A), RIGHT = 180 (0x00B4)
SCROLL_LEFT_EDGE = 145   # 0x0091 -> locks walking left  at ~134 px (body center ~146)
SCROLL_RIGHT_EDGE = 147  # 0x0093 -> locks walking right at ~158 px (body center ~174)

# Smooth camera catch-up when past the deadzone edge (e.g. knockback or interior spawn)
# Keep (walk_speed + SCROLL_CATCHUP_BOOST) <= 15 so $02E6F0/$02E776 cross at most 1 tile/tick
SCROLL_CATCHUP_DIST = 16   # d2 >= 16 px past deadzone triggers catch-up
SCROLL_CATCHUP_BOOST = 3   # +3 px/tick above walk speed (8 -> 11 px/tick)

# Vanilla far-left fallback when camera cannot scroll left any further ($02E6F0)
VANILLA_LEFT_EDGE = 0x005A


def apply(rom: RomImage) -> None:
    if not (VANILLA_LEFT_EDGE <= SCROLL_LEFT_EDGE <= SCROLL_RIGHT_EDGE <= 0x00B4):
        raise ValueError(
            f"Invalid scroll deadzone edges: left=0x{SCROLL_LEFT_EDGE:04X}, right=0x{SCROLL_RIGHT_EDGE:04X}"
        )
    if not (0 <= SCROLL_CATCHUP_BOOST <= 6):
        raise ValueError(f"SCROLL_CATCHUP_BOOST must be 0..6, got {SCROLL_CATCHUP_BOOST}")

    # 1. Shared helper: given d1.w (+1 right, -1 left) and d2.w (base walk speed, e.g. 8),
    #    computes scroll step into $FF2514 (clobbers d2; preserves d0, d1, d3, a0, a1).
    calc_scroll_delta = rom.alloc_asm(f"""
        movem.w d3, -(a7)
        move.w  d2, d3                  /* d3 = base walk speed */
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
        /* Far-left map edge: vanilla $5A threshold, no catch-up boost */
        subi.w  #0x{VANILLA_LEFT_EDGE:04X}, d2
        neg.w   d2
        tst.w   d2
        ble.b   .done
        cmpi.w  #10, d2
        bge.b   .use_base
        lsr.w   #1, d2
        move.w  d2, 0x00FF2514.l
        bra.b   .done
    .tight_left:
        subi.w  #0x{SCROLL_LEFT_EDGE:04X}, d2
        neg.w   d2
        bra.b   .apply_scroll
    .right_edge:
        subi.w  #0x{SCROLL_RIGHT_EDGE:04X}, d2
    .apply_scroll:
        tst.w   d2
        ble.b   .done
        cmpi.w  #10, d2
        blt.b   .ramp_in
        cmpi.w  #{SCROLL_CATCHUP_DIST}, d2
        blt.b   .use_base
        /* Smooth catch-up: exceed walk speed slightly (clamped <= 15) */
        addq.w  #{SCROLL_CATCHUP_BOOST}, d3
        cmpi.w  #15, d3
        ble.b   .use_base
        moveq   #15, d3
    .use_base:
        move.w  d3, 0x00FF2514.l
        bra.b   .done
    .ramp_in:
        lsr.w   #1, d2
        move.w  d2, 0x00FF2514.l
    .done:
        movem.w (a7)+, d3
        rts
    """)

    # Expose helper address so downstream patches (e.g. shoot_while_walking) share it cleanly
    rom.scroll_delta_fn = calc_scroll_delta  # type: ignore[attr-defined]

    # Patch $02EEF2..$02EF2C in `onfoot_walk_update` (58 bytes -> moveq #8,d2 + JSR + BRA.S + NOPs)
    expected_walk_scroll = bytes.fromhex(
        "343900FF1764"      # 02EEF2: move.w $ff1764.l, d2
        "044200B4"          # 02EEF8: subi.w #$b4, d2
        "4A41"              # 02EEFC: tst.w  d1
        "6E00000E"          # 02EEFE: bgt.w  $02EF0E
        "343900FF1764"      # 02EF02: move.w $ff1764.l, d2
        "0442005A"          # 02EF08: subi.w #$5a, d2
        "4442"              # 02EF0C: neg.w  d2
        "4A42"              # 02EF0E: tst.w  d2
        "6F00001A"          # 02EF10: ble.w  $02EF2C
        "33FC000800FF2514"  # 02EF14: move.w #$8, $ff2514.l
        "B47C000A"          # 02EF1C: cmp.w  #$a, d2
        "6C00000A"          # 02EF20: bge.w  $02EF2C
        "E24A"              # 02EF24: lsr.w  #$1, d2
        "33C200FF2514"      # 02EF26: move.w d2, $ff2514.l
    )
    rom.write_asm(
        0x02EEF2,
        f"""
        moveq   #8, d2
        jsr     0x{calc_scroll_delta:08X}.l
        bra.s   .+50
        """,
        expected=expected_walk_scroll[:10],
        max_len=10,
    )
    rom.nop_range(0x02EEFC, 0x02EF2C, expected=expected_walk_scroll[10:])

    # 2. Building-exit camera shift ($02AAD0):
    #    Shift restored outdoor camera left by 4 tiles (64 px = 2 metatiles) instead of
    #    subtracting $40 from player_x, keeping Technocop centered on screen on exit.
    exit_camera_shift = rom.alloc_asm("""
        move.w  d0, -(a7)
        moveq   #2, d0                  /* 2 metatile steps = 4 tiles = 64 px ($40) */
    .shift_loop:
        cmpi.w  #2, 0x00FF0028.l
        blt.b   .shift_rem
        cmpi.l  #0x00FF405C, 0x00FF2558.l
        blt.b   .shift_rem
        subq.w  #2, 0x00FF0028.l        /* -2 tiles (-32 px) */
        subi.w  #0x0020, 0x00FF0024.l   /* -32 px scroll X */
        subq.l  #2, 0x00FF2558.l        /* -1 metatile column (-32 px) */
        subq.w  #1, d0
        bne.b   .shift_loop
        move.w  (a7)+, d0
        rts
    .shift_rem:
        lsl.w   #5, d0                  /* remaining_steps * 32 px */
        sub.w   d0, 0x00FF1764.l
        move.w  (a7)+, d0
        rts
    """)
    expected_exit_sub = bytes.fromhex("0479004000FF1764")  # 02AAD0: subi.w #$40, $ff1764.l
    rom.patch_jsr(0x02AAD0, exit_camera_shift, expected=expected_exit_sub[:6])
    rom.nop_range(0x02AAD6, 0x02AAD8, expected=expected_exit_sub[6:])
