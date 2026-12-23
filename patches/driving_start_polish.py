"""
Driving Stage Start Polish (`driving_start_polish.py`)

Fixes two clarity issues at the start of every driving stage:
  1. Auto-accelerate to 30 MPH:
     - Vanilla leaves the car sitting dead still at 000 MPH after "STAGE #" appears.
     - On stage start (`$028D4C`, tick 1 of `$FF1782 = $1E`), sets bit 0 of scratch
       byte `$FF004B` (and clears stale bit 1).
     - In `$0292C2` (`driving_read_input`), while bit 0 of `$FF004B` is set, simulates
       holding Up (bit 0 of `d1`) until `$FF1648` (`driving_z_speed`) reaches
       `TARGET_MPH * $08F2` (30 MPH = `$00010C5C`, snapping final tick to `$0EEC` RPM
       = exact `030 MPH`), then clears bit 0 of `$FF004B`.
     - Immediately yields if the player presses Down (bit 1) to brake, and seamlessly
       hands off if the player holds Up to accelerate past 30 MPH.
  2. 3-second control hint overlay ("UP/DOWN TO ACCELERATE/BRAKE" /
     "B TO FIRE CANNON") on Stage 1 only (`HINT_STAGE_ONLY = 1`):
     - Reuses the game's native 48-tile hardware sprite overlay buffer & VRAM slot
       (`$FF68F2` -> DMA `$300` words to VRAM `$F120` / tiles `$E789..$E7B8`, timer
       `$FF0032`) arranged as **2 variable-width centered rows** (28 + 16 = 44 tiles,
       7 + 4 = 11 sprites — leaving room for a 3rd line later if needed).
     - Note: in the `$07F806` sprite font, byte `0x71` (`'q'`) is the `'/'` glyph.
     - Hooks `$028DA4` (final tick of `"STAGE #"`, `$FF1782 == 1`): preserves vanilla's
       car upgrade award banners (`$028DC2`) on later stages, and on Stage 1
       (`$FF1734 == 1`) renders the 2-line hint, sets bit 1 of `$FF004B` (custom hint
       layout flag), and sets `$FF0032 = 45` (45 ticks @ 15 FPS = 3.00 seconds),
       transitioning seamlessly right after `"STAGE #"` disappears with zero overlap.
     - Hooks `$028C86` (`driving_overlay_draw`) to emit the 7+4 centered sprite rows
       when bit 1 of `$FF004B` is set, while preserving vanilla's 2×6 layout for
       upgrade banners.

Cross-references: docs/MEMORY_MAP.md ($025A16, $028BE0, $028C78, $028CE0, $028DA4,
$0292BC, $FF0032, $FF004A, $FF1648, $FF1782).
"""

from tools.rom_lib import RomImage

NAME = "Driving Start Auto-Accel & Control Hint"
DESCRIPTION = (
    "Smoothly auto-accelerates the car to 30 MPH at the start of each driving stage "
    "and overlays 'UP/DOWN TO ACCELERATE/BRAKE' / 'B TO FIRE CANNON' for 3 seconds on Stage 1."
)

# Tunable constants
TARGET_MPH = 30
Z_SPEED_PER_MPH = 0x08F2  # Exact divisor in speedometer routine ($025AB2: divu.w #$8f2, d2)
TARGET_Z_SPEED = TARGET_MPH * Z_SPEED_PER_MPH  # 0x00010C5C
TARGET_RPM_1ST = 0x0EEC   # 0x0EEC * 18 = 0x00010C98 -> 0x00010C98 / 0x08F2 = 30 MPH exact
RPM_SNAP_THRESH = 0x0DC0  # Within 1 tick (~$012C RPM) of TARGET_RPM_1ST

HINT_DURATION_TICKS = 45  # 45 ticks @ 15 FPS (4 VBlanks/tick) = 3.00 seconds NTSC
HINT_STAGE_ONLY = 1       # Only show driving control hint on Stage 1 (None = every stage)
START_FLAGS_RAM = 0x00FF004B  # Verified unused low-RAM byte (bit 0=auto-accel, bit 1=custom hint)

# 28 + 16 = 44 tiles (<= 48-tile $F120 VRAM slot); 'q' (0x71) is '/' in $07F806 font
HINT_LINE_1 = "UPqDOWN TO ACCELERATEqBRAKE "  # 28 chars (27 visible, 7 sprites of 4x1)
HINT_LINE_2 = "B TO FIRE CANNON"              # 16 chars (16 visible, 4 sprites of 4x1)


def apply(rom: RomImage) -> None:
    assert len(HINT_LINE_1) == 28 and len(HINT_LINE_2) == 16

    # 1. Enable start auto-accel & clear stale hint-layout flag on tick 1 of every driving stage ($028D4C)
    cave_stage_start = rom.alloc_asm(f"""
        bset    #0, 0x{START_FLAGS_RAM:08X}.l
        bclr    #1, 0x{START_FLAGS_RAM:08X}.l
        jmp     0x000256E0.l
    """)
    rom.patch_jsr(
        0x028D4C,
        cave_stage_start,
        expected=bytes.fromhex("4EB9000256E0"),
    )

    # 2. Simulate holding Up in driving_read_input ($0292C2) until 30 MPH or Down pressed
    cave_auto_accel = rom.alloc_asm(f"""
        move.w  0x00FF161A.l, d1
        btst    #0, 0x{START_FLAGS_RAM:08X}.l
        beq.s   .done
        btst    #1, d1
        bne.s   .stop
        cmpi.l  #0x{TARGET_Z_SPEED:08X}, 0x00FF1648.l
        bge.s   .stop
        btst    #0, d1
        bne.s   .done
        cmpi.w  #0x{RPM_SNAP_THRESH:04X}, 0x00FF163C.l
        blt.s   .accel
        move.w  #0x{TARGET_RPM_1ST:04X}, 0x00FF163C.l
        bra.s   .stop
    .accel:
        bset    #0, d1
        rts
    .stop:
        bclr    #0, 0x{START_FLAGS_RAM:08X}.l
    .done:
        rts
    """)
    rom.patch_jsr(
        0x0292C2,
        cave_auto_accel,
        expected=bytes.fromhex("323900FF161A"),
    )

    # 3. Display 3-second 2-line control hint overlay right as "STAGE #" finishes ($028DA4)
    stage_guard_asm = (
        f"""
        cmpi.w  #{HINT_STAGE_ONLY}, 0x00FF1734.l
        bne.s   .exit
        """
        if HINT_STAGE_ONLY is not None
        else ""
    )
    cave_hint_overlay = rom.alloc_asm(f"""
        cmpi.w  #2, 0x00FF17A2.l
        blt.s   .show_hint
        cmpi.w  #4, 0x00FF17A4.l
        bge.s   .show_hint
        bclr    #1, 0x{START_FLAGS_RAM:08X}.l
        clr.w   0x00FF17A2.l
        jmp     0x00028DC2.l

    .show_hint:{stage_guard_asm}
        tst.w   0x00FF0032.l
        bne.s   .exit
        lea.l   .hint_str(pc), a6
        lea.l   0x00FF68F2.l, a0
        jsr     0x00028BE0.l
        move.w  #0xF120, d0
        lea.l   0x00FF68F2.l, a0
        move.w  #0x0300, d1
        jsr     0x0000064C.l
        bset    #1, 0x{START_FLAGS_RAM:08X}.l
        move.w  #{HINT_DURATION_TICKS}, 0x00FF0032.l
    .exit:
        jmp     0x00028D2A.l

    .hint_str:
        .ascii  "{HINT_LINE_1}"
        .ascii  "{HINT_LINE_2}"
        .byte   0
        .even
    """)
    rom.patch_jmp(
        0x028DA4,
        cave_hint_overlay,
        expected=bytes.fromhex("0C79000200FF"),
    )
    rom.nop_range(
        0x028DAA,
        0x028DB6,
        expected=bytes.fromhex("17A26D00FF7C427900FF17A2"),
    )

    # 4. Render 2 centered sprite rows (7 + 4 = 11 sprites) in driving_overlay_draw ($028C86)
    cave_overlay_draw = rom.alloc_asm(f"""
        btst    #1, 0x{START_FLAGS_RAM:08X}.l
        bne.s   .custom_hint
        move.w  #0x00C4, d0
        cmpi.w  #4, 0x00FF17A4.l
        jmp     0x00028C92.l

    .custom_hint:
        tst.w   0x00FF0032.l
        bne.s   .keep_flag
        bclr    #1, 0x{START_FLAGS_RAM:08X}.l
    .keep_flag:
        move.w  #0x0C00, d2
        move.w  #0xE789, d3

        move.w  #0x00B4, d0
        move.w  #0x00B0, d1
        moveq   #6, d4
        bsr.s   .draw_row

        move.w  #0x00E0, d0
        move.w  #0x00BA, d1
        moveq   #3, d4
        bsr.s   .draw_row
        rts

    .draw_row:
        movem.l d0-d4, -(a7)
        jsr     0x0000098E.l
        movem.l (a7)+, d0-d4
        addi.w  #0x0020, d0
        addq.w  #4, d3
        dbra    d4, .draw_row
        rts
    """)
    rom.patch_jmp(
        0x028C86,
        cave_overlay_draw,
        expected=bytes.fromhex("303C00C40C79"),
    )
    rom.nop_range(
        0x028C8C,
        0x028C92,
        expected=bytes.fromhex("000400FF17A4"),
    )
