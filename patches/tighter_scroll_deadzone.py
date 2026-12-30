"""
patches/tighter_scroll_deadzone.py — Continuous 60% directional look-ahead camera,
building-exit camera shift, and smooth turn-around panning.

Vanilla behavior:
  - Screen width is 320 px ($0140). Right-facing walk/idle sprites are 32 px wide
    (visual center at `player_x + 16`) and left-facing sprites are 24 px wide
    (visual center at `player_x + 12`).
  - `$02EEF2..$02EF2C` (`onfoot_walk_update`) only scrolls while actively walking,
    using wide deadzone thresholds `$5A` (90 px) left and `$B4` (180 px) right
    (locking at `77` left and `192` right — leaving only ~40% view ahead) and capping
    scroll speed (`$FF2514`) at `8` px/tick (equal to walk speed).
  - `$02B8C6` (`onfoot_scroll_update`) only calls `$02E6F0` (`scroll_left`) or
    `$02E776` (`scroll_right`) when Left/Right is held in `$FF2546`, so turning around
    while standing still or crouched never repositions the camera.
  - `$02AAD0` (building exit) subtracts `#$40` from `$FF1764` (`player_x`) instead of
    shifting the restored outdoor camera.

Patched behavior:
  1. Always-60% directional look-ahead (`TARGET_X_RIGHT = 112`, `TARGET_X_LEFT = 180`):
     - Facing right (`$FF254C != $04`): visual center at `112 + 16 = 128` px (40% behind,
       **60% = 192 px ahead** to the right).
     - Facing left (`$FF254C == $04`): visual center at `180 + 12 = 192` px (**60% = 192 px
       ahead** to the left, 40% behind).
     - While walking (in `$02EEF2` and shared `rom.scroll_delta_fn` for `shoot_while_walking`),
       scroll speed ramps up to `WALK_SCROLL_MAX = 15` px/tick (the safe single-tile limit of
       `$02E6F0`/`$02E776`) to glide smoothly to the 60% look-ahead point and lock there.
  2. Immediate turn-around camera slide (`$02B8DA` hook, `PAN_MAX_SPEED = 12` px/tick):
     - Whenever `$FF2514 == 0` (standing still, crouched, reloading, shooting in place, or
       against a wall) and no action lock/elevator/roll/death is active, the camera smoothly
       slides toward the current facing direction's 60% look-ahead target, updating both
       `$FF1764` (`player_x`) and `$FF0054` (queued player sprite X) in lockstep with
       `$02E6F0`/`$02E776` so Technocop stays pixel-locked to the ground with zero jitter.
     - Respects the far-left outdoor map edge (`$FF25AC == 0 && $FF002A == 0 && $FF0028 == 0`,
       preventing accidental `$02E6BE` stage exit) and indoor row bounds (`$0010..$08A0`).
  3. Building-exit camera shift (`$02AAD0`):
     - Shifts the restored outdoor camera left by 4 tiles (64 px = 2 metatile columns)
       instead of subtracting `$40` from `player_x`, keeping Technocop cleanly framed on exit.

Cross-references: docs/MEMORY_MAP.md ($02AA9E, $02AAD0, $02B8C6, $02E6F0, $02E776, $02EE8C,
$FF0024, $FF0028, $FF002A, $FF0054, $FF1764, $FF2514, $FF254C, $FF2558, $FF25AC).
"""

from tools.rom_lib import RomImage

NAME = "60% Look-Ahead Camera"
DESCRIPTION = "Keeps 60% of the screen ahead of the player (112 px facing right, 180 px facing left) with immediate smooth camera slide on turn-around and building-exit shift."

# 60% look-ahead targets on 320 px screen (192 px ahead / 128 px behind):
#   Facing Right: 32 px sprite -> center = player_x + 16 = 128 -> TARGET_X_RIGHT = 112 ($0070)
#   Facing Left:  24 px sprite -> center = player_x + 12 = 192 -> TARGET_X_LEFT  = 180 ($00B4)
TARGET_X_RIGHT = 112  # 0x0070
TARGET_X_LEFT = 180   # 0x00B4

# Max scroll speeds in pixels per 15 FPS tick (must stay <= 15 for $02E6F0/$02E776 single-tile math)
WALK_SCROLL_MAX = 15  # max scroll while walking/turning (15 px/tick = 225 px/s)
PAN_MAX_SPEED = 12    # standing/crouched turn-around slide speed (12 px/tick = 180 px/s, ~0.40s for 68 px)

# Vanilla far-left fallback when camera cannot scroll left any further ($02E6F0)
VANILLA_LEFT_EDGE = 0x005A

# $FF0024 safe horizontal row bounds (each 80-col map row in $FF405A is $A0 bytes = 2560 px)
INDOOR_MIN_SCROLL_X = 0x0010
MAX_SCROLL_X = 0x08A0


def apply(rom: RomImage) -> None:
    if not (0x0040 <= TARGET_X_RIGHT <= TARGET_X_LEFT <= 0x00D0):
        raise ValueError(
            f"Invalid look-ahead targets: right={TARGET_X_RIGHT}, left={TARGET_X_LEFT}"
        )
    if not (1 <= WALK_SCROLL_MAX <= 15) or not (1 <= PAN_MAX_SPEED <= 15):
        raise ValueError(
            f"Scroll/pan speeds must be 1..15, got walk={WALK_SCROLL_MAX}, pan={PAN_MAX_SPEED}"
        )

    # 1. Shared walk scroll helper: given d1.w (+1 right, -1 left) and d2.w (walk speed, e.g. 8),
    #    computes scroll step into $FF2514 (clobbers d2; preserves d0, d1, d3, a0, a1).
    calc_scroll_delta = rom.alloc_asm(f"""
        movem.w d3, -(a7)
        move.w  d2, d3                  /* d3 = base walk speed (e.g. 8) */
        move.w  0x00FF1764.l, d2        /* d2 = current player_x */
        tst.w   d1
        bgt.b   .walk_right

        /* Walking Left: use vanilla $5A fallback at far-left outdoor map edge */
        tst.w   0x00FF25AC.l
        bne.b   .walk_left_target
        tst.w   0x00FF002A.l
        bne.b   .walk_left_target
        tst.w   0x00FF0028.l
        bne.b   .walk_left_target
        /* Far-left outdoor edge: vanilla $5A threshold so $02E6BE stage exit still triggers */
        subi.w  #0x{VANILLA_LEFT_EDGE:04X}, d2
        neg.w   d2
        tst.w   d2
        ble.b   .done
        cmpi.w  #10, d2
        bge.b   .store_base
        lsr.w   #1, d2
        move.w  d2, 0x00FF2514.l
        bra.b   .done

    .walk_left_target:
        /* Indoor left row-wrap guard */
        tst.w   0x00FF25AC.l
        beq.b   .calc_left
        cmpi.w  #0x{INDOOR_MIN_SCROLL_X:04X}, 0x00FF0024.l
        blt.b   .done
    .calc_left:
        /* excess = TARGET_X_LEFT - (player_x - walk_speed) */
        sub.w   d3, d2                  /* d2 = post_x = player_x - walk_speed */
        subi.w  #0x{TARGET_X_LEFT:04X}, d2
        neg.w   d2                      /* d2 = TARGET_X_LEFT - post_x */
        bra.b   .clamp_and_store

    .walk_right:
        /* Universal right-edge guard (indoor & outdoor; widest outdoor Stage 11 maxes ~$0750) */
        cmpi.w  #0x{MAX_SCROLL_X:04X}, 0x00FF0024.l
        bge.b   .done
    .calc_right:
        /* excess = (player_x + walk_speed) - TARGET_X_RIGHT */
        add.w   d3, d2                  /* d2 = post_x = player_x + walk_speed */
        subi.w  #0x{TARGET_X_RIGHT:04X}, d2

    .clamp_and_store:
        tst.w   d2
        ble.b   .done
        cmpi.w  #{WALK_SCROLL_MAX}, d2
        ble.b   .store_d2
        moveq   #{WALK_SCROLL_MAX}, d2
    .store_d2:
        move.w  d2, 0x00FF2514.l
        bra.b   .done
    .store_base:
        move.w  d3, 0x00FF2514.l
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

    # 2. Immediate standing/crouched look-ahead pan hook at $02B8DA (`onfoot_scroll_update`):
    #    Already past $02B8C6 ($FF0022 == 0) and $02B8D0 ($FF0038 == 0).
    #    - If $FF2514 != 0, walking already requested a scroll -> run vanilla $02B8DA dispatch.
    #    - If $FF2514 == 0, smoothly slide camera toward TARGET_X_LEFT / TARGET_X_RIGHT based on
    #      $FF254C (`player_facing`), updating $FF1764 & $FF0054 in lockstep with $02E6F0/$02E776.
    lookahead_scroll_hook = rom.alloc_asm(f"""
        tst.w   0x00FF2514.l
        beq.b   .idle_pan
        move.w  0x00FF2546.l, d0
        jmp     0x0002B8E0.l

    .idle_pan:
        /* Skip auto-pan during elevator, dive-roll, or death */
        tst.w   0x00FF256C.l
        bne.w   .pan_ret
        tst.w   0x00FF251E.l
        bne.w   .pan_ret
        tst.w   0x00FF2552.l
        bne.w   .pan_ret

        /* Select 60% look-ahead target from $FF254C (bit 2 = $04 Left; else Right) */
        move.w  #0x{TARGET_X_RIGHT:04X}, d0
        btst    #2, 0x00FF254D.l
        beq.b   .have_target
        move.w  #0x{TARGET_X_LEFT:04X}, d0
    .have_target:
        sub.w   0x00FF1764.l, d0        /* d0 = target_x - player_x */
        beq.w   .pan_ret
        blt.b   .pan_right

        /* d0 > 0: scroll LEFT so player_x moves right toward target */
        tst.w   0x00FF25AC.l
        bne.b   .pan_left_indoor
        tst.w   0x00FF002A.l
        bne.b   .pan_left_do
        tst.w   0x00FF0028.l
        beq.b   .pan_ret                /* far-left outdoor map edge: cannot pan left */
        bra.b   .pan_left_do
    .pan_left_indoor:
        cmpi.w  #0x{INDOOR_MIN_SCROLL_X:04X}, 0x00FF0024.l
        blt.b   .pan_ret
    .pan_left_do:
        cmpi.w  #{PAN_MAX_SPEED}, d0
        ble.b   .pan_left_step
        moveq   #{PAN_MAX_SPEED}, d0
    .pan_left_step:
        move.w  d0, 0x00FF2514.l
        add.w   d0, 0x00FF1764.l
        add.w   d0, 0x00FF0054.l
        jmp     0x0002E6F0.l

    .pan_right:
        /* d0 < 0: scroll RIGHT so player_x moves left toward target (clamped at $08A0 everywhere) */
        cmpi.w  #0x{MAX_SCROLL_X:04X}, 0x00FF0024.l
        bge.b   .pan_ret
    .pan_right_do:
        neg.w   d0
        cmpi.w  #{PAN_MAX_SPEED}, d0
        ble.b   .pan_right_step
        moveq   #{PAN_MAX_SPEED}, d0
    .pan_right_step:
        move.w  d0, 0x00FF2514.l
        sub.w   d0, 0x00FF1764.l
        sub.w   d0, 0x00FF0054.l
        jmp     0x0002E776.l

    .pan_ret:
        rts
    """)
    rom.patch_jmp(0x02B8DA, lookahead_scroll_hook, expected=bytes.fromhex("303900FF2546"))

    # 3. Building-exit camera shift ($02AAD0):
    #    Shift restored outdoor camera left by 4 tiles (64 px = 2 metatiles) instead of
    #    subtracting $40 from player_x, keeping Technocop cleanly framed on exit.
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

    # 3b. Building-exit facing ($02AAD8: move.w #$1, $ff254c.l -> #$4 Left):
    #     Face left toward the VMAX escape direction so the 60% look-ahead camera
    #     smoothly frames the escape path instead of panning right away from the car.
    rom.write_u16(0x02AADA, 0x0004, expected=0x0001)
