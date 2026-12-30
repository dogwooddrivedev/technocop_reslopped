"""
Title Screen "RE-SLOPPED" Wordmark (`title_reslopped.py`)

Repositions the vanilla `TECHNOCOP` title logo slightly up and left for better
framing, then flashes a custom 16-bit anti-aliased & dithered neon-pink
"RE-SLOPPED" wordmark onto the bottom-right of `TECHNOCOP` right after the
title screen finishes fading in.

How it works:
  - Shifts the 9 vanilla `TECHNOCOP` hardware sprites (`$0337F2` X table, `$033818`
    Y = `$0124`) by `TITLE_SHIFT_X = -8` px and `TITLE_SHIFT_Y = -10` px for better
    right-edge framing and breathing room above the RazorSoft/Sega copyright lines.
    Trims them from `4×4` (`$0F00`) to `3×4` (`$0B00`, `216` px/scanline) and emits
    the `"TM"` mark as a separate `1×1` sprite (`$8445`) on the top 8 rows.
  - Uploads 39 custom 4bpp Genesis tiles (`3 × 32×24 + 1 × 8×24` sprites = `104×24`,
    containing the `104×19` 8×-supersampled, Bayer-dithered neon-pink wordmark)
    to unused VRAM `$F120..$F5FF` (tiles `$789..$7AF`, via `$000638`), keeping total
    sprite pixels/scanline at `216 + 104 = 320` px exact (zero VDP clipping).
  - Hooks `$0338B6` (before `$0009BC` reverse-SAT upload) to emit the 4 wordmark
    sprites LAST in `$FF009E` at `Y = $0000` (off-screen/invisible during the
    fade-in). Because `$0009BC` copies `$FF009E` in reverse order into `$FF031E`,
    emitting them last gives them hardware SAT slots `0..3` (highest priority,
    drawing cleanly ON TOP of `TECHNOCOP`).
  - Hooks `$0337CC` (right after `$000520` finishes fading in Palettes 1–3) to
    record `$FF0000` (`frame_counter`) into temporary fade scratch `$FF2E5A`
    and arm `$FF2E5C = $FFFF` (hidden).
  - Hooks `$0337D2` (inside the title Start-wait loop, keeping `$025072` audio
    and `$000402` Start polling responsive at all times): after a brief 0.30s
    beat (`FLASH_DELAY_FRAMES = 18`), moves the 4 sprites to their final screen
    Y, DMAs the SAT via `$0009BC`, and runs a crisp 5-step white-to-neon-pink
    palette flash across Palette 3's 12 free CRAM slots (indices 1–10, 12–13;
    leaving index 11 `$0444` and index 15 `$0EEE` untouched so the copyright
    text never flickers). Updates both hardware CRAM `$C0600000` (synced to
    VBlank) and staging RAM `$FF20EA` so pressing Start fades "RE-SLOPPED" out
    smoothly with `$00045C`.

Cross-references: docs/MEMORY_MAP.md ($000520, $00045C, $000638, $00098E,
$0009BC, $03370C, $0337F2, $033816, $FF0000, $FF1606, $FF208A, $FF2E5A).
"""

import base64
import struct
import zlib
from tools.rom_lib import RomImage

NAME = 'Title Screen "RE-SLOPPED" Wordmark'
DESCRIPTION = (
    "Shifts TECHNOCOP slightly up/left and flashes a custom anti-aliased, "
    "dithered neon-pink RE-SLOPPED wordmark over the bottom-right after fade-in."
)

# Tunable placement & flash timing constants
TITLE_SHIFT_X = -8          # Shift TECHNOCOP + TM 8 px left (more right-edge breathing room)
TITLE_SHIFT_Y = -10         # Shift TECHNOCOP + TM 10 px up (room above copyright)
WORDMARK_SCREEN_X = 204     # Screen X of RE-SLOPPED (204..307, 13 px right margin)
WORDMARK_SCREEN_Y = 174     # Screen Y of RE-SLOPPED (174..192, overlaps bottom-right of TECHNOCOP)
FLASH_DELAY_FRAMES = 18     # 0.30s beat after title fade-in before flash-on (60 Hz)

# Vanilla TECHNOCOP 9-sprite X table at $0337F2
VANILLA_TITLE_XS = (
    0x00F9, 0x010E, 0x0120, 0x0133, 0x0149, 0x0161, 0x0175, 0x0189, 0x019E
)
VANILLA_TITLE_Y = 0x0124

# Final Palette 3 (Genesis 9-bit BGR words):
#   idx  0: $0000 transparent
#   idx  1: $0000 black outer contour & drop shadow
#   idx  2..10, 12..13: 11-step neon-pink / magenta ramp
#   idx 11: $0444 (vanilla copyright drop-shadow — preserved!)
#   idx 14: $0400 deep midnight navy (shared bg for options_menu Palette 3 tiles; unused by wordmark)
#   idx 15: $0EEE (vanilla copyright white — preserved & shared for top specular!)
FINAL_PAL3 = (
    0x0000, 0x0000, 0x0202, 0x0404, 0x0606, 0x0608, 0x080A, 0x080C,
    0x0A0E, 0x0A2E, 0x0C6E, 0x0444, 0x0EAE, 0x0ECE, 0x0400, 0x0EEE,
)


def _blend_toward_white(word: int, boost_steps: int) -> int:
    """Shift a 9-bit Genesis BGR color toward white ($0EEE) by boost_steps (0..7)."""
    r = min(7, ((word >> 1) & 7) + boost_steps)
    g = min(7, ((word >> 5) & 7) + boost_steps)
    b = min(7, ((word >> 9) & 7) + boost_steps)
    return (b << 9) | (g << 5) | (r << 1)


def _build_flash_palettes() -> bytes:
    """Build 5 × 16-word Palette 3 frames for the white-to-neon-pink flash-on."""
    steps = []
    # Step 0 (4f): blazing white flash (outline = soft pink-white $0EAE, fill = pure white $0EEE)
    p0 = list(FINAL_PAL3)
    p0[1] = 0x0EAE
    for i in (2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13):
        p0[i] = 0x0EEE
    steps.append(p0)

    # Step 1 (3f): bright white-pink glow, outline snaps to dark plum $0404
    p1 = list(FINAL_PAL3)
    p1[1] = 0x0404
    for i in (2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13):
        p1[i] = _blend_toward_white(FINAL_PAL3[i], 4)
    steps.append(p1)

    # Step 2 (3f): hot pink glow, outline tightens to $0202
    p2 = list(FINAL_PAL3)
    p2[1] = 0x0202
    for i in (2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13):
        p2[i] = _blend_toward_white(FINAL_PAL3[i], 2)
    steps.append(p2)

    # Step 3 (3f): near-final electric pink, crisp black outline $0000
    p3 = list(FINAL_PAL3)
    for i in (2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13):
        p3[i] = _blend_toward_white(FINAL_PAL3[i], 1)
    steps.append(p3)

    # Step 4 (settled): exact final 12-color neon pink palette
    steps.append(list(FINAL_PAL3))

    out = bytearray()
    for pal in steps:
        for w in pal:
            out.extend(struct.pack(">H", w))
    return bytes(out)


# 39 Genesis 4bpp tiles (3× 4×3 sprites + 1× 1×3 sprite = 104×24 = 1,248 bytes),
# keeping total sprite pixels/scanline at 216 (TECHNOCOP 9×24) + 104 = 320 px exact!
WORDMARK_TILES_ZLIB_B64 = (
    "eNp9VMFu20YUXP4BZ0kKEOHLMmgBG7kwblWYKFDQdQMol0CNyyC5yRY3TW+1GxHyXzixTC2Ri6wo"
    "BR/0E6lzIgQYSc8Gv6RQH2MferC6wAMI7O7M7Lx5FAIQVkTCuqqFRZWQNBdOOROeeS1aphDt0W9W"
    "R+9ZneSelWjXejFsyfys7ZRvIjc96MhABeBlcYk7VoNOsW3V/yiHFrEbUehHpfKfnWPrz0Ps5CG6"
    "wykS/Rpa9+Qwi90sC73cKL9I8VUaQH7BbxjuxodNRGpVr1RFc9BsG3QKmD4weTu1s6KHdE/dTyW2"
    "BkBwzBfG74C3FUR6CBEoNBhctvifZfFuc8Lnzw2uiKvL9R3fdZcV8OyQwZW7BHwCWplg84SQCV8L"
    "+Fyjfa1+Z1mpq+v6c/Wu+ki7NKMH+z+bC4l8ofDy5BLf6gIySdSHRKv+0yF6+RkW5QFoEMqADbrx"
    "Z41+3rC2KMTjOgb7xAWU7+GYMdz8DbzREVq6h6+T2O7o0O5mCnn+XJXFUo3TFEFwa/+a/t4QuEtb"
    "Xl1jo5rje/oGVHqWMb7Mx20nP950h0cdT/ceMo/ezOJ8Z7Sdb5qFcXT5hAkUbhpwtz+2QAXLrz/g"
    "h+qS1c8Y/QKlOZXG9J18FHsjrTyt0UpSdPQf6GZHeJrHfETJ8QCNQ1bjzrp8QhDtoq5XIT1fTGmL"
    "4vdtCse+UWfdMU44pIP9UO4GcELuNYttKVu0+dERR7vDFeAmG9adwWECyar91XXtV3OGP6CIYuqa"
    "e+bXPJqYrBqep/u7+jCAPgAyzm3egyh6tkhCWwRflK9TL4TdEOARfeIXXMqqunBpPvXKi75vTuP2"
    "pFA7oxM81HtcTJBC5q/g5OfkFcXSTdOBvG3w+vkFKHSojjdWpHzaRkQNH/DS/IXJ+ZQBQ2d4DJfV"
    "e7qPdtZTm9kT9cgs8FM6/m+A1qRH0EyJ6/pvzKsKP/IMb5cz8O8HrcnvaI84m5qzmSg7SZX9Ygib"
    "4y94W/wS8vzezu46f/4FXxQRDw=="
)


def apply(rom: RomImage) -> None:
    tile_bytes = zlib.decompress(base64.b64decode(WORDMARK_TILES_ZLIB_B64))
    assert len(tile_bytes) == 39 * 32

    # 1. Shift TECHNOCOP + TM sprites left by TITLE_SHIFT_X and up by TITLE_SHIFT_Y,
    #    and trim their unused 4th tile column (4×4 $0F00 -> 3×4 $0B00 = 216 px/scanline)
    #    so 216 + 104 (RE-SLOPPED) = 320 px exact (zero VDP per-scanline sprite clipping!).
    for i, old_x in enumerate(VANILLA_TITLE_XS):
        rom.write_u16(0x0337F2 + i * 2, old_x + TITLE_SHIFT_X, expected=old_x)
    rom.write_u16(0x033818, VANILLA_TITLE_Y + TITLE_SHIFT_Y, expected=VANILLA_TITLE_Y)
    rom.write_u16(0x03381E, 0x0B00, expected=0x0F00)

    # 2. Allocate 4bpp tile data (1,248 bytes) and 5-step Palette 3 flash table (160 bytes)
    tile_addr = rom.alloc(len(tile_bytes), align=2)
    rom.write_bytes(tile_addr, tile_bytes)

    pal_table = _build_flash_palettes()
    pal_table_addr = rom.alloc(len(pal_table), align=2)
    rom.write_bytes(pal_table_addr, pal_table)

    spr_x = 0x0080 + WORDMARK_SCREEN_X
    spr_y = 0x0080 + WORDMARK_SCREEN_Y
    tm_spr_x = VANILLA_TITLE_XS[8] + TITLE_SHIFT_X + 24
    tm_spr_y = VANILLA_TITLE_Y + TITLE_SHIFT_Y

    # 3. Hook $0338B6 (jmp $0009BC):
    #    - Emit the tiny 1×1 "TM" sprite ($8445) at top-right of "P" (only on top 8 rows,
    #      so it adds 0 sprite pixels on the RE-SLOPPED scanlines!).
    #    - Upload 39 tiles (312 longwords) to VRAM $F120.
    #    - Emit 4 hidden RE-SLOPPED sprites (3× 32×24 + 1× 8×24 = 104 px) LAST in $FF009E
    #      so $0009BC's reverse-copy places them in SAT[0..3] (ON TOP of TECHNOCOP).
    init_sprites_cave = rom.alloc_asm(f"""
        move.w  #0x{tm_spr_x:04X}, d0
        move.w  #0x{tm_spr_y:04X}, d1
        moveq   #0, d2
        move.w  #0x8445, d3
        jsr     0x00098E.l

        lea.l   0x{tile_addr:08X}.l, a0
        move.l  #0x71200003, d0
        move.w  #311, d1
        jsr     0x000638.l

        move.w  #0x{spr_x:04X}, d0
        moveq   #0, d1
        move.w  #0x0E00, d2
        move.w  #0xE789, d3
        moveq   #2, d4
    .emit_loop:
        movem.l d0-d4, -(sp)
        jsr     0x00098E.l
        movem.l (sp)+, d0-d4
        addi.w  #12, d3
        addi.w  #32, d0
        dbra    d4, .emit_loop

        move.w  #0x0200, d2
        jsr     0x00098E.l

        jmp     0x0009BC.l
    """)
    rom.patch_jmp(
        0x0338B6,
        init_sprites_cave,
        expected=bytes([0x4E, 0xF9, 0x00, 0x00, 0x09, 0xBC]),
    )

    # 4. Hook $0337CC (jsr $000520): after Palettes 1..3 finish fading in, arm the
    #    flash-on timer using dead CRAM fade scratch RAM ($FF2E5A/$FF2E5C).
    after_fade_cave = rom.alloc_asm("""
        jsr     0x000520.l
        move.w  0x00FF0000.l, 0x00FF2E5A.l
        move.w  #0xFFFF, 0x00FF2E5C.l
        rts
    """)
    rom.patch_jsr(
        0x0337CC,
        after_fade_cave,
        expected=bytes([0x4E, 0xB9, 0x00, 0x00, 0x05, 0x20]),
    )

    # 5. Hook $0337D2 (jsr $025072): keep audio running, wait FLASH_DELAY_FRAMES,
    #    then reveal the 4 sprites and step through the 5-frame white->pink flash.
    flash_tick_cave = rom.alloc_asm(f"""
        jsr     0x00025072.l
        cmpi.w  #4, 0x00FF2E5C.l
        beq.w   .ret

        movem.l d0-d2/a0-a1, -(sp)
        move.w  0x00FF0000.l, d0
        sub.w   0x00FF2E5A.l, d0
        cmpi.w  #{FLASH_DELAY_FRAMES}, d0
        blt.w   .pop_ret

        subi.w  #{FLASH_DELAY_FRAMES}, d0
        moveq   #0, d1
        cmpi.w  #4, d0
        blt.s   .have_step
        moveq   #1, d1
        cmpi.w  #7, d0
        blt.s   .have_step
        moveq   #2, d1
        cmpi.w  #10, d0
        blt.s   .have_step
        moveq   #3, d1
        cmpi.w  #13, d0
        blt.s   .have_step
        moveq   #4, d1

    .have_step:
        cmp.w   0x00FF2E5C.l, d1
        beq.s   .pop_ret

        /* Sync to start of next VBlank so CRAM/SAT updates have zero artifacts */
        move.w  0x00FF0000.l, d0
    .wait_vb:
        cmp.w   0x00FF0000.l, d0
        beq.s   .wait_vb

        /* First reveal: move the 4 wordmark sprites (last 4 entries in $FF009E) on-screen */
        tst.w   0x00FF2E5C.l
        bpl.s   .already_visible
        movea.l 0x00FF1606.l, a0
        suba.w  #32, a0
        move.w  #0x{spr_y:04X}, (a0)
        move.w  #0x{spr_y:04X}, 8(a0)
        move.w  #0x{spr_y:04X}, 16(a0)
        move.w  #0x{spr_y:04X}, 24(a0)
        movem.l d1, -(sp)
        jsr     0x0009BC.l
        movem.l (sp)+, d1

    .already_visible:
        move.w  d1, 0x00FF2E5C.l
        lsl.w   #5, d1
        lea.l   0x{pal_table_addr:08X}.l, a0
        adda.w  d1, a0
        lea.l   0x00FF20EA.l, a1
        move.w  #0x8F02, 0x00C00004.l
        move.l  #0xC0600000, 0x00C00004.l
        moveq   #15, d2
    .pal_loop:
        move.w  (a0)+, d0
        move.w  d0, (a1)+
        move.w  d0, 0x00C00000.l
        dbra    d2, .pal_loop

    .pop_ret:
        movem.l (sp)+, d0-d2/a0-a1
    .ret:
        rts
    """)
    rom.patch_jsr(
        0x0337D2,
        flash_tick_cave,
        expected=bytes([0x4E, 0xB9, 0x00, 0x02, 0x50, 0x72]),
    )

    # 6. Register-safe helper exposed for downstream title overlays (options_menu.py):
    #    If the player opens the Options Menu before RE-SLOPPED finishes flashing in
    #    ($FF2E5C != 4), immediately snap the 4 wordmark sprites on-screen via $0009BC
    #    and load full FINAL_PAL3 into CRAM $C0600000 + $FF20EA staging so Palette 3
    #    menu highlights never render black or flash white.
    snap_wordmark_cave = rom.alloc_asm(f"""
        cmpi.w  #4, 0x00FF2E5C.l
        beq.s   .snap_done

        movem.l d0-d7/a0-a6, -(sp)
        tst.w   0x00FF2E5C.l
        bpl.s   .snap_pal
        movea.l 0x00FF1606.l, a0
        suba.w  #32, a0
        move.w  #0x{spr_y:04X}, (a0)
        move.w  #0x{spr_y:04X}, 8(a0)
        move.w  #0x{spr_y:04X}, 16(a0)
        move.w  #0x{spr_y:04X}, 24(a0)
        jsr     0x0009BC.l

    .snap_pal:
        move.w  #4, 0x00FF2E5C.l
        lea.l   0x{pal_table_addr + 4 * 32:08X}.l, a0
        lea.l   0x00FF20EA.l, a1
        move.w  #0x8F02, 0x00C00004.l
        move.l  #0xC0600000, 0x00C00004.l
        moveq   #15, d2
    .snap_pal_loop:
        move.w  (a0)+, d0
        move.w  d0, (a1)+
        move.w  d0, 0x00C00000.l
        dbra    d2, .snap_pal_loop
        movem.l (sp)+, d0-d7/a0-a6

    .snap_done:
        rts
    """)
    rom.title_reslopped_snap_fn = snap_wordmark_cave  # type: ignore[attr-defined]
