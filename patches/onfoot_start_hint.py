"""
On-Foot Stage Start & Multi-Floor Elevator Control Hints (`onfoot_start_hint.py`)

Displays two contextual 48-tile sprite-font hints during on-foot gameplay:
  1. Stage 1 start control hint (`HINT_STAGE_ONLY = 1`, 3.00 seconds / 45 ticks):
     - "A TO JUMP"
     - "B TO FIRE MAGNUM"
     - "C TO FIRE NET GUN"
  2. First 3+ floor elevator hint (`ELEV_HINT_DURATION_TICKS = 60` / 4.00 seconds,
     shown once per playthrough via `$FF004B` bit 2):
     - "HOLD L/R TO EXIT ELEVATOR"
     - Hooks elevator entry at `$0309B4` (`move.l (a3), $ff25ea.l`), walks the
       elevator shaft from `(a3)` to `$4(a3)` in `+$A0` row steps checking for any
       intermediate stop tile (`(word >> 9) == 4`, matching `$02BA18`). Only fires
       on elevators with 3+ floors (2-floor elevators have no intermediate stop).

How it works:
  - Reuses the exact same 48-tile hardware sprite font (`$07F806`, where
    `'q'`/`0x71` is `'/'`), VRAM slot (`$F120..$F71F`, tiles `$789..$7B8`,
    completely unused on-foot), and 15 FPS countdown timer (`$FF0032`) used by
    the driving sky overlay — streaming glyph longwords directly from `$07F806`
    to VDP `$C00000` with **zero RAM scratch buffer** (avoiding `$FF68F2`,
    which holds the live decompressed on-foot visual tilemap `$FF68F2..$FF8B51`).
  - On-foot Palette 0 has `$000` (black outline) at index 11 and `$EEE` (white fill)
    at index 15, so tile attribute `$8789` (priority 1, palette 0, tile `$789`)
    renders crisp white-with-black-outline text above Technocop's head.
  - Uses unused bits 2–3 of low-RAM byte `$FF004B` (cleared on boot/starfield exit
    `$03460C`, persistent across stages, bits 0–1 owned by `driving_start_polish`):
      * bit 2: `elevator_hint_shown` (1 once the 3+ floor elevator hint has fired)
      * bit 3: `onfoot_hint_layout` (0 = 3-row Stage 1 start hint, 1 = 1-row elevator hint)
  - Hooks `$033412` (`onfoot_level_init`), `$0309B4` (elevator entry), and `$0336A6`
    (`onfoot_main_loop`, right after player/world/elevator sprites and before SAT
    reversal so the hint always renders on top of every sprite).

Cross-references: docs/MEMORY_MAP.md ($00064C, $00098E, $028BE0, $02B942, $0309B4,
$0332DA, $033428, $07F806, $FF0032, $FF004A, $FF256C, $FF2794).
"""

from tools.rom_lib import RomImage

NAME = "On-Foot Start & Elevator Control Hints"
DESCRIPTION = (
    "Overlays 'A TO JUMP / B TO FIRE MAGNUM / C TO FIRE NET GUN' for 3 seconds at the "
    "start of Stage 1 on-foot, and 'HOLD L/R TO EXIT ELEVATOR' the first time you enter "
    "a 3+ floor elevator."
)

# Tunable constants
HINT_DURATION_TICKS = 45       # 45 ticks @ 15 FPS (4 VBlanks/tick) = 3.00 seconds NTSC
HINT_STAGE_ONLY = 1            # Only show on-foot start hint on Stage 1 (None = every stage)
ELEV_HINT_DURATION_TICKS = 60  # 60 ticks @ 15 FPS = 4.00 seconds NTSC
HINT_FLAGS_RAM = 0x00FF004B    # Shared low-RAM flags (bits 0-1 driving, bit 2 elev shown, bit 3 layout)

# Stage 1 start hint: 12 + 16 + 20 = 48 tiles (fits exact $F120 48-tile VRAM slot)
HINT_LINE_1 = " A TO JUMP  "          # 12 chars (3 sprites of 4x1)
HINT_LINE_2 = "B TO FIRE MAGNUM"      # 16 chars (4 sprites of 4x1)
HINT_LINE_3 = " C TO FIRE NET GUN  "  # 20 chars (5 sprites of 4x1)

# First 3+ floor elevator hint: 28 tiles (7 sprites of 4x1); 'q' (0x71) is '/' in $07F806 font
ELEV_HINT_LINE = " HOLD LqR TO EXIT ELEVATOR  "  # 28 chars (25 visible, centered @ X=$00B4)


def apply(rom: RomImage) -> None:
    assert len(HINT_LINE_1) == 12
    assert len(HINT_LINE_2) == 16
    assert len(HINT_LINE_3) == 20
    assert len(ELEV_HINT_LINE) == 28

    # 0. Shared direct-to-VDP sprite-font uploader (a6 = NUL-terminated string -> VRAM $F120).
    #    Streams 4bpp glyph longwords directly from $07F806 to VDP $C00000 with zero RAM
    #    scratch buffer so we NEVER clobber $FF68F2 (live on-foot visual tilemap!).
    upload_hint_vram = rom.alloc_asm("""
        lea.l   0x00C00004.l, a5
        lea.l   0x00C00000.l, a0
        move.w  #0x8F02, (a5)
        move.l  #0x71200003, (a5)       /* VRAM write @ $F120 */
    .ch_loop:
        moveq   #0, d0
        move.b  (a6)+, d0
        beq.s   .ch_done
        cmpi.b  #0x20, d0
        beq.s   .ch_space
        subi.b  #0x41, d0
        lsl.w   #5, d0
        lea.l   0x0007F806.l, a1
        adda.w  d0, a1
        moveq   #7, d1
    .copy_tile:
        move.l  (a1)+, (a0)
        dbra    d1, .copy_tile
        bra.s   .ch_loop
    .ch_space:
        moveq   #0, d0
        moveq   #7, d1
    .zero_tile:
        move.l  d0, (a0)                /* pure write (no 68000 clr.l dummy read!) */
        dbra    d1, .zero_tile
        bra.s   .ch_loop
    .ch_done:
        rts
    """)

    # 1. Render 48 tiles directly to VRAM $F120 and start 3.00s timer on Stage 1 entry ($033412)
    stage_guard_asm = (
        f"""
        cmpi.w  #{HINT_STAGE_ONLY}, 0x00FF1734.l
        bne.s   .skip_hint
        """
        if HINT_STAGE_ONLY is not None
        else ""
    )
    cave_onfoot_init = rom.alloc_asm(f"""
        clr.w   0x00FF0032.l
        bclr    #3, 0x{HINT_FLAGS_RAM:08X}.l{stage_guard_asm}
        movem.l d0-d1/a0-a1/a5-a6, -(a7)
        lea.l   .hint_str(pc), a6
        jsr     0x{upload_hint_vram:08X}.l
        move.w  #{HINT_DURATION_TICKS}, 0x00FF0032.l
        movem.l (a7)+, d0-d1/a0-a1/a5-a6
    .skip_hint:
        jmp     0x0002AF00.l

    .hint_str:
        .ascii  "{HINT_LINE_1}"
        .ascii  "{HINT_LINE_2}"
        .ascii  "{HINT_LINE_3}"
        .byte   0
        .even
    """)
    rom.patch_jsr(
        0x033412,
        cave_onfoot_init,
        expected=bytes.fromhex("4EB90002AF00"),
    )

    # 2. Detect first entry into a 3+ floor elevator ($0309B4: `move.l (a3), $ff25ea.l`)
    #    a3 points to the 18-byte elevator descriptor in $FF2794:
    #      +$00(a3) = top map ptr, +$04(a3) = bottom map ptr (always > top, +$A0 per row).
    #    An intermediate stop exists iff any row strictly between top and bottom has
    #    (word >> 9) == 4 (matching $02BA18).
    cave_elev_enter = rom.alloc_asm(f"""
        move.l  (a3), 0x00FF25EA.l
        btst    #2, 0x{HINT_FLAGS_RAM:08X}.l
        bne.s   .done
        movem.l d0/d6/a5-a6, -(a7)
        movea.l (a3), a6
        movea.l 4(a3), a5
        moveq   #9, d6
    .scan_row:
        adda.w  #0x00A0, a6
        cmpa.l  a5, a6
        bge.s   .no_mid
        move.w  (a6), d0
        lsr.w   d6, d0
        cmpi.w  #4, d0
        bne.s   .scan_row

        /* Found an intermediate floor (3+ floor elevator)! Show hint once. */
        bset    #2, 0x{HINT_FLAGS_RAM:08X}.l
        bset    #3, 0x{HINT_FLAGS_RAM:08X}.l
        movem.l d0-d1/a0-a1/a5-a6, -(a7)
        lea.l   .elev_str(pc), a6
        jsr     0x{upload_hint_vram:08X}.l
        move.w  #{ELEV_HINT_DURATION_TICKS}, 0x00FF0032.l
        movem.l (a7)+, d0-d1/a0-a1/a5-a6

    .no_mid:
        movem.l (a7)+, d0/d6/a5-a6
    .done:
        rts

    .elev_str:
        .ascii  "{ELEV_HINT_LINE}"
        .byte   0
        .even
    """)
    rom.patch_jsr(
        0x0309B4,
        cave_elev_enter,
        expected=bytes.fromhex("23D300FF25EA"),
    )

    # 3. Draw active on-foot hint overlay in onfoot_main_loop ($0336A6, after all
    #    world/elevator/enemy/player sprites so SAT reversal puts the hint on top)
    cave_onfoot_draw = rom.alloc_asm(f"""
        tst.w   0x00FF0032.l
        beq.s   .done
        subq.w  #1, 0x00FF0032.l

        movem.l d0-d4/a0, -(a7)
        move.w  #0x0C00, d2
        move.w  #0x8789, d3
        btst    #3, 0x{HINT_FLAGS_RAM:08X}.l
        bne.s   .draw_elev

        move.w  #0x00F4, d0
        move.w  #0x0098, d1
        moveq   #2, d4
        bsr.s   .draw_row

        move.w  #0x00E0, d0
        move.w  #0x00A2, d1
        moveq   #3, d4
        bsr.s   .draw_row

        move.w  #0x00D4, d0
        move.w  #0x00AC, d1
        moveq   #4, d4
        bsr.s   .draw_row
        bra.s   .draw_end

    .draw_elev:
        move.w  #0x00B4, d0
        move.w  #0x00A2, d1
        moveq   #6, d4
        bsr.s   .draw_row

    .draw_end:
        movem.l (a7)+, d0-d4/a0
    .done:
        jmp     0x0002AFDA.l

    .draw_row:
        movem.l d0-d4, -(a7)
        jsr     0x0000098E.l
        movem.l (a7)+, d0-d4
        addi.w  #0x0020, d0
        addq.w  #4, d3
        dbra    d4, .draw_row
        rts
    """)
    rom.patch_jsr(
        0x0336A6,
        cave_onfoot_draw,
        expected=bytes.fromhex("4EB90002AFDA"),
    )
