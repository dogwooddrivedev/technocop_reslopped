"""
patches/shoot_while_walking.py — Run-and-gun: fire while walking with animated walking legs.

Vanilla behavior:
  - Starting any shot sets $FF2570 = 1 (`shoot_move_lock`), which causes $0303F6
    (`onfoot_latch_input`) to strip Left/Right from $FF2546 (`andi.w #$80, d1`), disabling
    horizontal map scrolling in $02B8C6.
  - While $FF2542 (fire), $FF253C (ready-stance cooldown), or $FF2544 (holster) is active,
    $02E7CC dispatches to $02F478 / $02F562 and returns immediately before $02EE8C (walk),
    freezing the player completely in place for 6+ ticks per standing shot.

Patched behavior (standing run-and-gun + crouched turn-around while firing; elevators untouched):
  1. $030412 (`latch_input_hook`): When standing ($FF253E == 0) and not on an elevator
     ($FF256C == 0), keeps Left/Right bits in $FF2546 (`andi.w #$8C, d1`) so $02B8C6 scrolls
     the camera smoothly while firing, while still masking Up so doors/elevators don't trigger.
  2. $02F478 (`shoot_fire_walk_hook`):
     - When crouched-shooting ($FF253E != 0, $FF0022 == 0): allows turning Left/Right in place
       during aim, fire, and ready-stance cooldown by syncing $FF2528/$FF2582 and swapping the
       L/R shoot/holster/muzzle tables ($FF2592/$FF2596, $FF259A/$FF259E, $FF2584/$FF2588) to
       match $FF254C (`player_facing`).
     - During standing aim/fire/ready-stance ($FF253E == 0, $FF0022 == 0):
       * If bullet already fired ($FF2542 <= 0) and Down or A is pressed, cancels ready-stance
         immediately and jumps to $02EAD0 so the player can duck or dive-roll without waiting.
       * Otherwise, if an unblocked Left/Right direction is held (wall-checked via $031014 and
         $FF257A | $FF257C), syncs facing & L/R shoot pointers ($FF254C/$FF2528), updates
         $FF2514 (scroll delta) and $FF1764 (player_x) using `tighter_scroll_deadzone`'s
         shared helper (or vanilla $5A/$B4 if disabled), advances walk cycle $FF253A +
         footstep SFX #$14, and tags `d5` with `$8000 | (walk_sid << 8)`.
  3. $02F4C0 (`queue_shoot_sprite_hook`): ORs `d5` into `d0` before $030DFE so $FF0052 carries
     the composite tag `$8000 | (walk_sid << 8) | shoot_sid` (zero extra RAM needed).
  4. $02F5A6 (`stand_holster_hook`): If Left/Right/Down/A is held when entering standing
     holster, skips the 1-tick static holster and jumps straight to $02EAD0 (seamless walk).
  5. $0336A0 (`draw_player_composite_hook`): When bit 15 of $FF0052 is set, renders a
     seamless two-layer composite using existing VRAM-cached sprites (zero extra tiles):
     - Layer 1 (on top): Pieces 1..2 of the shooting sprite ($14/$15/$1C/$1D = torso + gun arm,
       skipping Piece 0's static planted legs).
     - Layer 2 (underneath): Piece 1 of the current walk sprite ($00..$0F = walking legs,
       skipping Piece 0's walking torso).

Cross-references: docs/MEMORY_MAP.md ($00083C, $02B8C6, $02EE8C, $02F478, $02F5A6, $0303F6, $0336A0).
"""

from tools.rom_lib import RomImage

NAME = "Shoot While Walking"
DESCRIPTION = "Allows walking, turning, and scrolling while firing standing shots with composited walking-leg sprites."

# Tunable: horizontal walk speed while firing in pixels per 15 FPS tick (vanilla walk speed = 8)
WALK_SHOOT_SPEED = 8


def apply(rom: RomImage) -> None:
    if not (1 <= WALK_SHOOT_SPEED <= 12):
        raise ValueError(f"WALK_SHOOT_SPEED must be 1..12, got {WALK_SHOOT_SPEED}")

    # 1. Input latch hook ($030412): preserve Left/Right in $FF2546 during standing shots
    latch_input_hook = rom.alloc_asm("""
        tst.w   0x00FF253E.l
        bne.b   .lock_dpad
        tst.w   0x00FF256C.l
        bne.b   .lock_dpad
        andi.w  #0x008C, d1
        move.w  d1, 0x00FF2546.l
        rts
    .lock_dpad:
        andi.w  #0x0080, d1
        move.w  d1, 0x00FF2546.l
        rts
    """)

    # Use tighter_scroll_deadzone's shared scroll-delta helper if that patch ran earlier; else vanilla $5A/$B4
    scroll_delta_fn = getattr(rom, "scroll_delta_fn", None)
    if scroll_delta_fn is not None:
        scroll_update_asm = f"""
        moveq   #{WALK_SHOOT_SPEED}, d2
        jsr     0x{scroll_delta_fn:08X}.l"""
    else:
        scroll_update_asm = f"""
        move.w  0x00FF1764.l, d2
        tst.w   d1
        bgt.b   .chk_right_edge
        subi.w  #0x005A, d2
        neg.w   d2
        bra.b   .chk_scroll
    .chk_right_edge:
        subi.w  #0x00B4, d2
    .chk_scroll:
        tst.w   d2
        ble.b   .no_scroll
        move.w  #{WALK_SHOOT_SPEED}, 0x00FF2514.l
        cmpi.w  #10, d2
        bge.b   .no_scroll
        lsr.w   #1, d2
        move.w  d2, 0x00FF2514.l
    .no_scroll:"""

    # 2. Shoot-fire hook ($02F478): crouched turn-around + standing walk movement & Down/A cancel
    shoot_fire_walk_hook = rom.alloc_asm(f"""
        moveq   #0, d5
        tst.w   0x00FF0022.l
        bne.w   .ret_no_walk
        tst.w   0x00FF253E.l
        beq.b   .standing_shoot

        /* Crouched shooting: if shot already fired ($FF2542 <= 0) and Down is released,
           cancel crouched ready-stance immediately and jump to $02EAD0 so snappy_hold_duck
           steps $FF251A 4 -> 2 on this very tick (eliminating ~350 ms stand-up stickiness). */
        tst.w   0x00FF2542.l
        bgt.b   .crouch_turn_only
        btst    #1, 0x00FF161B.l
        bne.b   .crouch_turn_only
        clr.w   0x00FF253C.l
        clr.w   0x00FF2542.l
        clr.w   0x00FF2544.l
        clr.w   0x00FF2570.l
        clr.w   0x00FF253E.l
        move.w  #4, 0x00FF251A.l
        addq.l  #4, a7
        move.w  0x00FF161A.l, d0
        jmp     0x0002EAD0.l

    .crouch_turn_only:
        /* Crouched shooting: sync sprite/muzzle/projectile facing with $FF254C (Left/Right) */
        move.w  0x00FF254C.l, d3
        beq.w   .ret_no_walk
        /* Canonical check against $FF2582 (0 = Right, 1 = Left) to handle initial $FF2528 == 0 */
        moveq   #0, d4
        btst    #2, d3
        beq.b   .crouch_want_right
        moveq   #1, d4
    .crouch_want_right:
        move.w  d3, 0x00FF2528.l
        cmp.w   0x00FF2582.l, d4
        beq.w   .ret_no_walk
        bsr.w   .swap_shoot_tables
        bra.w   .ret_no_walk

    .standing_shoot:
        /* Ready-stance cancel: if shot already fired ($FF2542 <= 0) and Down/A pressed, bail to $02EAD0 */
        tst.w   0x00FF2542.l
        bgt.b   .no_cancel
        move.w  0x00FF161A.l, d0
        andi.w  #0x0042, d0
        beq.b   .no_cancel
        clr.w   0x00FF253C.l
        clr.w   0x00FF2542.l
        clr.w   0x00FF2544.l
        clr.w   0x00FF2570.l
        addq.l  #4, a7
        move.w  0x00FF161A.l, d0
        jmp     0x0002EAD0.l

    .no_cancel:
        /* Wall-masked Left/Right check (mirrors $02EE8C..$02EEB6) */
        move.w  0x00FF161A.l, d0
        moveq   #0, d2
        move.b  0x00FF257A.l, d2
        or.b    0x00FF257C.l, d2
        andi.w  #3, d2
        add.w   d2, d2
        lea     0x00031014.l, a0
        and.w   (a0, d2.w), d0
        andi.w  #0x000C, d0
        beq.w   .ret_no_walk

        /* Determine direction: Left ($04, d1=-1) vs Right ($08, d1=+1) */
        moveq   #8, d3
        moveq   #1, d1
        btst    #2, d0
        beq.b   .dir_right
        moveq   #4, d3
        moveq   #-1, d1
    .dir_right:
        /* Sync facing & swap L/R shoot tables if player turned around mid-stance */
        move.w  d3, 0x00FF254C.l
        moveq   #0, d4
        btst    #2, d3
        beq.b   .stand_want_right
        moveq   #1, d4
    .stand_want_right:
        move.w  d3, 0x00FF2528.l
        cmp.w   0x00FF2582.l, d4
        beq.b   .facing_ok
        bsr.b   .swap_shoot_tables
    .facing_ok:

        /* Camera scroll deadzone + player_x update (mirrors $02EEF2..$02EF60) */
        {scroll_update_asm}
        move.w  0x00FF1764.l, d2
        tst.w   d1
        bgt.b   .move_right
        subi.w  #{WALK_SHOOT_SPEED}, d2
        add.w   0x00FF2514.l, d2
        bra.b   .store_px
    .move_right:
        addi.w  #{WALK_SHOOT_SPEED}, d2
        sub.w   0x00FF2514.l, d2
    .store_px:
        move.w  d2, 0x00FF1764.l

        /* Advance walk cycle $FF253A (0..7) and encode composite tag in d5 */
        add.w   d1, 0x00FF253A.l
        andi.w  #7, 0x00FF253A.l
        move.w  0x00FF253A.l, d5
        tst.w   d1
        bgt.b   .wsid_right
        addq.w  #8, d5
    .wsid_right:
        ori.w   #0x0080, d5
        lsl.w   #8, d5

        /* Footstep SFX #$14 on every 4th walk frame (preserve d5) */
        move.w  0x00FF253A.l, d0
        andi.w  #3, d0
        cmpi.w  #3, d0
        bne.b   .ret_no_walk
        move.w  d5, -(a7)
        move.w  #0x0014, d0
        jsr     0x0002A960.l
        move.w  (a7)+, d5

    .ret_no_walk:
        move.w  0x00FF1764.l, d1
        rts

    .swap_shoot_tables:
        eori.w  #1, 0x00FF2582.l
        move.l  0x00FF2592.l, d4
        move.l  0x00FF2596.l, 0x00FF2592.l
        move.l  d4, 0x00FF2596.l
        move.l  0x00FF259A.l, d4
        move.l  0x00FF259E.l, 0x00FF259A.l
        move.l  d4, 0x00FF259E.l
        move.l  0x00FF2584.l, d4
        move.l  0x00FF2588.l, 0x00FF2584.l
        move.l  d4, 0x00FF2588.l
        rts
    """)

    # 3. Queue-sprite tagger ($02F4C0): attach composite tag from d5 before $030DFE
    queue_shoot_sprite_hook = rom.alloc_asm("""
        or.w    d5, d0
        jmp     0x00030DFE.l
    """)

    # 4. Standing holster skip when moving/ducking/jumping ($02F5A6)
    stand_holster_hook = rom.alloc_asm("""
        tst.w   0x00FF0022.l
        bne.b   .do_holster
        move.w  0x00FF161A.l, d0
        andi.w  #0x004E, d0
        beq.b   .do_holster
        clr.w   0x00FF2544.l
        clr.w   0x00FF2570.l
        addq.l  #4, a7
        move.w  0x00FF161A.l, d0
        jmp     0x0002EAD0.l
    .do_holster:
        move.w  0x00FF1764.l, d1
        rts
    """)

    # 5. Composite player metasprite renderer ($0336A0)
    draw_player_composite_hook = rom.alloc_asm("""
        tst.w   d0
        bpl.b   .normal_draw

        movem.l d0-d7/a0-a6, -(a7)

        /* Layer 1 (on top): shoot torso + gun arm (skip Piece 0 static legs) */
        andi.w  #0x00FF, d0
        bsr.b   .draw_skip_piece0

        /* Layer 2 (underneath): walking legs (skip Piece 0 walk torso) */
        move.l  (a7), d0
        lsr.w   #8, d0
        andi.w  #0x000F, d0
        move.w  d0, d6
        andi.w  #7, d6
        lea     0x00030E20.l, a0
        lea     0x00030E40.l, a1
        cmpi.w  #8, d0
        blt.b   .legs_right
        lea     0x00030E50.l, a0
        lea     0x00030E70.l, a1
    .legs_right:
        move.w  d6, d5
        add.w   d5, d5
        move.w  0x00FF1764.l, d1
        add.w   (a1, d5.w), d1
        add.w   d5, d5
        move.w  0x00FF1766.l, d2
        add.w   2(a0, d5.w), d2
        bsr.b   .draw_skip_piece0

        movem.l (a7)+, d0-d7/a0-a6
        rts

    .normal_draw:
        jmp     0x00030DDA.l

    .draw_skip_piece0:
        st.b    0x00FF0074.l
        cmpi.w  #0x0140, d1
        bgt.b   .skip_ret
        cmpi.w  #0xFFBA, d1
        blt.b   .skip_ret
        cmpi.w  #0x008C, d2
        bgt.b   .skip_ret
        cmpi.w  #0xFFBA, d2
        blt.b   .skip_ret
        clr.w   0x00FF0072.l
        addi.w  #0x0080, d1
        addi.w  #0x0080, d2
        movea.l 0x00FF0084.l, a6
        move.w  d0, d3
        lsl.w   #2, d0
        move.l  (a6, d0.w), d0
        add.w   d3, d3
        lea     0x00FF0DD2.l, a6
        move.w  (a6, d3.w), d7
        bne.b   .cached
        jsr     0x000007A8.l
        bne.b   .skip_ret
        move.w  d7, (a6, d3.w)
    .cached:
        subq.w  #1, d7
        move.l  d0, d4
        lsr.l   #8, d4
        lsr.l   #8, d4
        andi.w  #0xFF00, d4
        andi.l  #0x00FFFFFF, d0
        movea.l d0, a1
        addq.l  #4, a1
        move.w  (a1), d3
        clr.b   d3
        lsr.w   #7, d3
        lea     0x0000096E.l, a0
        move.w  (a0, d3.w), d6
        lsr.w   #5, d6
        add.w   d6, d7
        addq.l  #4, a1
        jmp     0x000008B8.l
    .skip_ret:
        rts
    """)

    # Patch the 5 hook sites
    rom.patch_jmp(0x030412, latch_input_hook, expected=bytes.fromhex("0241008033C1"))
    rom.nop_range(0x030418, 0x03041C, expected=bytes.fromhex("00FF2546"))
    rom.patch_jsr(0x02F478, shoot_fire_walk_hook, expected=bytes.fromhex("323900FF1764"))
    rom.patch_jsr(0x02F4C0, queue_shoot_sprite_hook, expected=bytes.fromhex("4EB900030DFE"))
    rom.patch_jsr(0x02F5A6, stand_holster_hook, expected=bytes.fromhex("323900FF1764"))
    rom.patch_jsr(0x0336A0, draw_player_composite_hook, expected=bytes.fromhex("4EB900030DDA"))
