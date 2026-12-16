"""
On-Foot Stage Start Control Hint (`onfoot_start_hint.py`)

Displays a 3-second control hint overlay at the start of every on-foot stage:
  - "A TO JUMP"
  - "B TO FIRE MAGNUM"
  - "C TO FIRE NET GUN"

How it works:
  - Reuses the exact same 48-tile hardware sprite font (`$07F806` via `$028BE0`),
    RAM tile scratch buffer (`$FF68F2`), VRAM slot (`$F120..$F71F`, tiles `$789..$7B8`,
    completely unused on-foot), and 15 FPS countdown timer (`$FF0032`) used by the
    driving sky overlay.
  - On-foot Palette 0 has `$000` (black outline) at index 11 and `$EEE` (white fill)
    at index 15, so tile attribute `$8789` (priority 1, palette 0, tile `$789`)
    renders crisp white-with-black-outline text above Technocop's head.
  - Arranges the 48 tiles as 3 variable-width centered rows (3 + 4 + 5 = 12 sprites
    of 4×1 tiles = 12 + 16 + 20 = 48 tiles):
      * Line 1 (12 tiles, 3 sprites): " A TO JUMP  "        @ SAT ($00F4, $0098)
      * Line 2 (16 tiles, 4 sprites): "B TO FIRE MAGNUM"    @ SAT ($00E0, $00A2)
      * Line 3 (20 tiles, 5 sprites): " C TO FIRE NET GUN  " @ SAT ($00D4, $00AC)
  - Hooks `$033412` (`onfoot_level_init`, called once per on-foot stage entry from
    driving pull-over, NOT on elevator rides) to render & DMA the 48 tiles and set
    `$FF0032 = 45` (45 ticks @ 15 FPS = 3.00 seconds).
  - Hooks `$03356A` (`onfoot_main_loop`) to decrement `$FF0032` and emit the 12
    hardware sprites via `$00098E` while `$FF0032 > 0`.

Cross-references: docs/MEMORY_MAP.md ($00064C, $00098E, $028BE0, $0332DA, $033428,
$07F806, $FF0032).
"""

from tools.rom_lib import RomImage

NAME = "On-Foot Start Control Hint"
DESCRIPTION = (
    "Overlays 'A TO JUMP / B TO FIRE MAGNUM / C TO FIRE NET GUN' for 3 seconds "
    "at the start of every on-foot stage."
)

# Tunable constants
HINT_DURATION_TICKS = 45  # 45 ticks @ 15 FPS (4 VBlanks/tick) = 3.00 seconds NTSC

# 12 + 16 + 20 = 48 tiles (fits exact $F120 48-tile VRAM slot)
HINT_LINE_1 = " A TO JUMP  "          # 12 chars (3 sprites of 4x1)
HINT_LINE_2 = "B TO FIRE MAGNUM"      # 16 chars (4 sprites of 4x1)
HINT_LINE_3 = " C TO FIRE NET GUN  "  # 20 chars (5 sprites of 4x1)


def apply(rom: RomImage) -> None:
    assert len(HINT_LINE_1) == 12
    assert len(HINT_LINE_2) == 16
    assert len(HINT_LINE_3) == 20

    # 1. Render & DMA 48 tiles to VRAM $F120 and start 3.00s timer on stage entry ($033412)
    cave_onfoot_init = rom.alloc_asm(f"""
        movem.l d0-d7/a0-a6, -(a7)
        lea.l   .hint_str(pc), a6
        lea.l   0x00FF68F2.l, a0
        jsr     0x00028BE0.l
        move.w  #0xF120, d0
        lea.l   0x00FF68F2.l, a0
        move.w  #0x0300, d1
        jsr     0x0000064C.l
        move.w  #{HINT_DURATION_TICKS}, 0x00FF0032.l
        movem.l (a7)+, d0-d7/a0-a6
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

    # 2. Draw 3 centered rows in onfoot_main_loop ($03356A) while $FF0032 > 0
    cave_onfoot_draw = rom.alloc_asm("""
        jsr     0x0002578E.l
        tst.w   0x00FF0032.l
        beq.s   .done
        subq.w  #1, 0x00FF0032.l

        movem.l d0-d4/a0, -(a7)
        move.w  #0x0C00, d2
        move.w  #0x8789, d3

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

        movem.l (a7)+, d0-d4/a0
    .done:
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
    rom.patch_jsr(
        0x03356A,
        cave_onfoot_draw,
        expected=bytes.fromhex("4EB90002578E"),
    )
