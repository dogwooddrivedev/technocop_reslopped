"""
patches/options_menu.py — Title-screen Options Overlay (Time Limits & Reloading).

Opens a sleek, Technocop-styled cyber-HUD overlay directly over the title screen
when the player presses Start (above the TECHNOCOP / RE-SLOPPED logo), allowing
quick selection of:
  - > START (default cursor row — pressing Start twice launches immediately)
  - TIME LIMITS: ADJUSTED | ORIGINAL | OFF
  - RELOADING:   AUTOMATIC | NONE

How it works:
  - Stores options in unused low RAM ($FF0068..$FF006B), which is cleared to 0
    (defaults) when the intro starfield exits ($03460C) before the title screen
    and is NEVER cleared by post-title init ($032E9E starts at $FF0090) or
    touched by LZW decompression ($FF2E5A..) or gameplay:
      * $FF0068 (word): opt_time_limit  (0=Adjusted, 1=Original, 2=Off)
      * $FF006A (word): opt_reload_mode (0=Automatic, 1=None)
  - Extracts the 15 needed uppercase glyphs directly from Technocop's native
    8x8 split-stencil arcade font ($07F806) in two Palette 0 styles:
      * Silver-white ($AAA with $444 shadow) for labels & unselected options
      * Bright Technocop gold ($0EE with $028 amber shadow) for active/selected
    plus a deep midnight-navy interior ($400), double-bevel cyber-blue/gold
    border, gold cursor '>', and 2px gold underline bar — 41 tiles total
    uploaded to free VRAM $F600..$FB1F (tiles $7B0..$7D8), using Palette 0
    with ZERO CRAM modifications.
  - Draws the 38x11-tile overlay on Plane A ($C000, cols 1..38, rows 5..15,
    high priority $8000) so it sits cleanly above the TECHNOCOP / RE-SLOPPED
    logo with zero sprite-limit contention and fades out naturally via $00045C.
  - Hooks $0337E4 (immediately after the title Start-wait loop exits, before
    $00045C fade-out). Keeps title audio (and RE-SLOPPED flash-on if Start was
    pressed early) running smoothly, edge-detects D-pad input, and plays crisp
    SN76489 PSG menu blips via tools/psg_sfx.py.

Cross-references: docs/MEMORY_MAP.md ($0003C2, $000402, $00045C, $000638,
$025072, $0337D2, $0337E4, $07F806, $FF0000, $FF161A, $FF2640, $FFFC00).
"""

import struct

from tools.psg_sfx import (
    RAM_PSG_SFX_PTR,
    encode_psg_script,
    ensure_psg_player,
    psg_tone,
    psg_vol,
)
from tools.rom_lib import RomImage

NAME = "Title Screen Options Overlay"
DESCRIPTION = (
    "Opens an arcade-styled options overlay on title Start press to configure "
    "Time Limits (Adjusted / Original / Off) and Reloading (Automatic / None)."
)

# Runtime option words in unused low RAM ($FF0068..$FF006B, outside $032E9E clear & LZW)
RAM_OPT_TIME_LIMIT = 0x00FF0068   # word: 0=Adjusted, 1=Original, 2=Off
RAM_OPT_RELOAD_MODE = 0x00FF006A  # word: 0=Automatic, 1=None

# Temporary overlay state in dead title scratch RAM ($FF2E5E..$FF2E63)
RAM_MENU_CURSOR = 0x00FF2E5E      # word: 0=START, 1=TIME LIMITS, 2=RELOADING
RAM_MENU_PREV_DPAD = 0x00FF2E60   # word: previous frame's D-pad bits ($0F)
RAM_MENU_DIRTY = 0x00FF2E62       # word: non-zero => redraw dynamic rows next VBlank

# Overlay geometry on Plane A ($C000, 64x32 tilemap, 40x28 visible)
BOX_COL = 1       # Leftmost border column (cols 1..38 = 38 tiles = 304 px, 8 px L/R margins)
BOX_WIDTH = 38
BOX_TOP_ROW = 5   # Rows 5..16 (Y = 40..135, cleanly above TECHNOCOP at Y = 154)

# VRAM destination for our 41 custom 4bpp tiles ($F600..$FB1F = tiles $7B0..$7D8)
VRAM_TILE_BASE_ADDR = 0xF600
VRAM_TILE_BASE_IDX = VRAM_TILE_BASE_ADDR // 32  # 0x07B0

# Palette 0 color indices (box interior, cyber-blue border, silver labels & unselected):
COL_SHADOW_DARK = 1   # $444 steel gray (silver text drop shadow)
COL_BG_NAVY = 2       # $400 deep midnight navy (panel interior)
COL_BLUE_MID = 3      # $800 royal blue (border shadow bevel)
COL_BLUE_BRIGHT = 4   # $A02 electric blue (border body)
COL_BLUE_CYAN = 5     # $E24 bright cyber-blue (border highlight bevel)
COL_SILVER = 9        # $AAA crisp silver-white (labels & unselected options)
COL_GOLD_DARK = 12    # $04A deep gold (corner shadow)
COL_GOLD_BRIGHT = 14  # $0AE bright gold (corner highlight)
COL_GOLD_LIGHT = 15   # $0EE bright yellow-gold (corner specular)

# Palette 3 color indices (RE-SLOPPED neon pink for selected options, underline & cursor):
# Index 14 is unused by RE-SLOPPED/copyright and set to $0400 (matching Palette 0 navy bg).
P3_SHADOW_PLUM = 5    # $608 deep magenta-plum (selected text drop shadow)
P3_MAGENTA_HOT = 8    # $A0E electric magenta (cursor shadow)
P3_PINK_HOT = 9       # $A2E hot neon pink (underline shadow)
P3_PINK_NEON = 10     # $C6E vibrant RE-SLOPPED neon pink (selected text)
P3_PINK_BRIGHT = 12   # $EAE bright electric pink (cursor & underline highlight)
P3_BG_NAVY = 14       # $400 deep midnight navy (seamless match with Palette 0 idx 2)

# Unique uppercase letters used across all overlay text (16 glyphs)
USED_LETTERS = "ACDEFGIJLMNORSTU"

# Tile index offsets relative to VRAM_TILE_BASE_IDX
T_BG = 0
T_TL = 1
T_T = 2
T_TR = 3
T_L = 4
T_R = 5
T_BL = 6
T_B = 7
T_BR = 8
T_CURSOR = 9
T_UNDERLINE = 10
T_SILVER_BASE = 11
T_GOLD_BASE = 11 + len(USED_LETTERS)  # 26
TOTAL_TILES = T_GOLD_BASE + len(USED_LETTERS)  # 41

# PSG SFX attenuation offset (gentle, crisp menu blips)
MENU_SFX_ATTEN = 7


def _vdp_vram_write_cmd(vram_addr: int) -> int:
    """Encode a 32-bit Genesis VDP VRAM write command word."""
    return ((0x4000 | (vram_addr & 0x3FFF)) << 16) | ((vram_addr >> 14) & 0x0003)


def _pack_4bpp_tile(rows: list[list[int]]) -> bytes:
    """Pack an 8x8 matrix of 4-bit palette indices into 32 Genesis 4bpp bytes."""
    assert len(rows) == 8
    out = bytearray()
    for row in rows:
        assert len(row) == 8
        for x in range(0, 8, 2):
            out.append(((row[x] & 0xF) << 4) | (row[x + 1] & 0xF))
    return bytes(out)


def _recolor_native_glyph(rom: RomImage, letter: str, fg: int, shadow: int, bg: int) -> bytes:
    """Extract an 8x8 glyph from Technocop's $07F806 font and recolor its 4bpp pixels."""
    idx = ord(letter) - ord("A")
    src = rom.data[0x07F806 + idx * 32 : 0x07F806 + (idx + 1) * 32]
    out = bytearray(32)
    for i, b in enumerate(src):
        hi = (b >> 4) & 0xF
        lo = b & 0xF
        nhi = fg if hi == 15 else (shadow if hi == 11 else bg)
        nlo = fg if lo == 15 else (shadow if lo == 11 else bg)
        out[i] = (nhi << 4) | nlo
    return bytes(out)


def _build_overlay_tiles(rom: RomImage) -> bytes:
    """Build all 41 4bpp tiles (interior, double-bevel cyber border, cursor, underline, fonts)."""
    B = COL_BG_NAVY
    D = COL_BLUE_MID
    M = COL_BLUE_BRIGHT
    H = COL_BLUE_CYAN
    G = COL_GOLD_BRIGHT
    Y = COL_GOLD_LIGHT
    A = COL_GOLD_DARK

    tiles: list[bytes] = []

    # 0: Solid midnight-navy interior
    tiles.append(_pack_4bpp_tile([[B] * 8 for _ in range(8)]))

    # 1: Top-left corner (gold cyber bracket + blue bevel)
    tiles.append(_pack_4bpp_tile([
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, Y, Y, Y, Y, G, H, H],
        [0, Y, G, A, A, M, M, M],
        [0, Y, A, B, B, B, D, D],
        [0, Y, A, B, B, B, B, B],
        [0, G, M, B, B, B, B, B],
        [0, H, M, D, B, B, B, B],
        [0, H, M, D, B, B, B, B],
    ]))

    # 2: Top horizontal border
    tiles.append(_pack_4bpp_tile([
        [0] * 8,
        [H] * 8,
        [M] * 8,
        [D] * 8,
        [B] * 8,
        [B] * 8,
        [B] * 8,
        [B] * 8,
    ]))

    # 3: Top-right corner
    tiles.append(_pack_4bpp_tile([
        [0, 0, 0, 0, 0, 0, 0, 0],
        [H, H, G, Y, Y, Y, Y, 0],
        [M, M, M, A, A, G, Y, 0],
        [D, D, B, B, B, A, Y, 0],
        [B, B, B, B, B, A, Y, 0],
        [B, B, B, B, B, M, G, 0],
        [B, B, B, B, D, M, H, 0],
        [B, B, B, B, D, M, H, 0],
    ]))

    # 4: Left vertical border
    tiles.append(_pack_4bpp_tile([[0, H, M, D, B, B, B, B] for _ in range(8)]))

    # 5: Right vertical border
    tiles.append(_pack_4bpp_tile([[B, B, B, B, D, M, H, 0] for _ in range(8)]))

    # 6: Bottom-left corner
    tiles.append(_pack_4bpp_tile([
        [0, H, M, D, B, B, B, B],
        [0, H, M, D, B, B, B, B],
        [0, G, M, B, B, B, B, B],
        [0, Y, A, B, B, B, B, B],
        [0, Y, A, B, B, B, D, D],
        [0, Y, G, A, A, M, M, M],
        [0, Y, Y, Y, Y, G, H, H],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]))

    # 7: Bottom horizontal border
    tiles.append(_pack_4bpp_tile([
        [B] * 8,
        [B] * 8,
        [B] * 8,
        [B] * 8,
        [D] * 8,
        [M] * 8,
        [H] * 8,
        [0] * 8,
    ]))

    # 8: Bottom-right corner
    tiles.append(_pack_4bpp_tile([
        [B, B, B, B, D, M, H, 0],
        [B, B, B, B, D, M, H, 0],
        [B, B, B, B, B, M, G, 0],
        [B, B, B, B, B, A, Y, 0],
        [D, D, B, B, B, A, Y, 0],
        [M, M, M, A, A, G, Y, 0],
        [H, H, G, Y, Y, Y, Y, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]))

    # 9: Crisp arcade cursor '>' in RE-SLOPPED neon pink (Palette 3), 3 px gap before text
    PB = P3_BG_NAVY
    PK = P3_PINK_BRIGHT
    PM = P3_MAGENTA_HOT
    PH = P3_PINK_HOT
    tiles.append(_pack_4bpp_tile([
        [PK, PK, PB, PB, PB, PB, PB, PB],
        [PM, PK, PK, PB, PB, PB, PB, PB],
        [PB, PM, PK, PK, PB, PB, PB, PB],
        [PB, PB, PM, PK, PK, PB, PB, PB],
        [PB, PM, PK, PK, PM, PB, PB, PB],
        [PM, PK, PK, PM, PB, PB, PB, PB],
        [PK, PK, PM, PB, PB, PB, PB, PB],
        [PM, PM, PB, PB, PB, PB, PB, PB],
    ]))

    # 10: Crisp 2px RE-SLOPPED neon-pink underline bar (Palette 3)
    tiles.append(_pack_4bpp_tile([
        [PK] * 8,
        [PH] * 8,
        [PB] * 8,
        [PB] * 8,
        [PB] * 8,
        [PB] * 8,
        [PB] * 8,
        [PB] * 8,
    ]))

    # 11..26: Silver-white font glyphs (Palette 0 — labels & unselected options)
    for ch in USED_LETTERS:
        tiles.append(_recolor_native_glyph(rom, ch, COL_SILVER, COL_SHADOW_DARK, COL_BG_NAVY))

    # 27..42: RE-SLOPPED neon-pink font glyphs (Palette 3 — selected option & active START)
    for ch in USED_LETTERS:
        tiles.append(_recolor_native_glyph(rom, ch, P3_PINK_NEON, P3_SHADOW_PLUM, P3_BG_NAVY))

    assert len(tiles) == TOTAL_TILES
    return b"".join(tiles)


def _nt_word(rel_tile: int, pal: int = 0) -> int:
    """Plane A nametable word: high priority ($8000), palette `pal` (0..3), no flip."""
    return 0x8000 | ((pal & 3) << 13) | (VRAM_TILE_BASE_IDX + rel_tile)


def _make_interior_row(segments: list[tuple[int, str, bool]], cursor: bool = False) -> bytes:
    """
    Build a 38-word Plane A row (left border + 36 interior tiles + right border).
    `segments` is a list of `(col_offset_from_box_left, text, is_selected)`.
    Content is horizontally centered inside cols 1..36 (cursor at col 2, text starting at col 3,
    longest line ending at col 35 -> exact 1-tile padding on both left and right).
    """
    row = [_nt_word(T_BG, pal=0)] * BOX_WIDTH
    row[0] = _nt_word(T_L, pal=0)
    row[BOX_WIDTH - 1] = _nt_word(T_R, pal=0)
    if cursor:
        row[2] = _nt_word(T_CURSOR, pal=3)
    for col, text, is_selected in segments:
        base = T_GOLD_BASE if is_selected else T_SILVER_BASE
        pal = 3 if is_selected else 0
        for i, ch in enumerate(text):
            if ch == " ":
                row[col + i] = _nt_word(T_BG, pal=0)
            elif ch == "_":
                row[col + i] = _nt_word(T_UNDERLINE, pal=3)
            else:
                row[col + i] = _nt_word(base + USED_LETTERS.index(ch), pal=pal)
    return b"".join(struct.pack(">H", w) for w in row)


def _build_row_tables() -> dict[str, bytes]:
    """Precompute all static & dynamic 38-word Plane A rows for zero-bug 68k rendering."""
    top_border = (
        [_nt_word(T_TL)] + [_nt_word(T_T)] * (BOX_WIDTH - 2) + [_nt_word(T_TR)]
    )
    bot_border = (
        [_nt_word(T_BL)] + [_nt_word(T_B)] * (BOX_WIDTH - 2) + [_nt_word(T_BR)]
    )
    blank = _make_interior_row([])

    # Row 7: START (indexed by active: 0=inactive, 1=cursor here)
    rows_start = b"".join([
        _make_interior_row([(3, "START", False)], cursor=False),
        _make_interior_row([(3, "START", True)], cursor=True),
    ])

    # Row 10: TIME LIMITS (indexed by cursor_on_row * 3 + opt_time_limit)
    # Columns: >@2, "TIME LIMITS"@3..13, "ADJUSTED"@15..22, "ORIGINAL"@24..31, "OFF"@33..35
    rows_time = b"".join([
        _make_interior_row(
            [
                (3, "TIME LIMITS", False),
                (15, "ADJUSTED", opt == 0),
                (24, "ORIGINAL", opt == 1),
                (33, "OFF", opt == 2),
            ],
            cursor=bool(cur),
        )
        for cur in (0, 1)
        for opt in (0, 1, 2)
    ])

    # Row 11: TIME LIMITS underline (indexed by opt_time_limit = 0..2)
    rows_time_ul = b"".join([
        _make_interior_row([(15, "_" * 8, True)]),
        _make_interior_row([(24, "_" * 8, True)]),
        _make_interior_row([(33, "_" * 3, True)]),
    ])

    # Row 13: GUN RELOAD (indexed by cursor_on_row * 2 + opt_reload_mode)
    # Columns: >@2, "GUN RELOAD"@3..12, "AUTOMATIC"@15..23, "NONE"@25..28
    rows_reload = b"".join([
        _make_interior_row(
            [
                (3, "GUN RELOAD", False),
                (15, "AUTOMATIC", opt == 0),
                (25, "NONE", opt == 1),
            ],
            cursor=bool(cur),
        )
        for cur in (0, 1)
        for opt in (0, 1)
    ])

    # Row 14: GUN RELOAD underline (indexed by opt_reload_mode = 0..1)
    rows_reload_ul = b"".join([
        _make_interior_row([(15, "_" * 9, True)]),
        _make_interior_row([(25, "_" * 4, True)]),
    ])

    return {
        "top": b"".join(struct.pack(">H", w) for w in top_border),
        "bot": b"".join(struct.pack(">H", w) for w in bot_border),
        "blank": blank,
        "start": rows_start,
        "time": rows_time,
        "time_ul": rows_time_ul,
        "reload": rows_reload,
        "reload_ul": rows_reload_ul,
    }


def _build_psg_sfx() -> tuple[bytes, bytes, bytes]:
    """Build subtle, crisp 60 Hz SN76489 PSG blips for cursor move, option toggle, and confirm."""
    def v(ch: int, atten: int) -> list[int]:
        return psg_vol(ch, atten, MENU_SFX_ATTEN)

    # Short clean high-tech blip for Up/Down cursor move (3 frames = 50 ms)
    sfx_move = encode_psg_script([
        v(1, 15) + v(2, 15) + v(3, 15) + psg_tone(0, 140) + v(0, 2),
        psg_tone(0, 118) + v(0, 5),
        v(0, 10),
    ])

    # Crisp 2-step pitch blip for Left/Right option toggle (4 frames = 67 ms)
    sfx_toggle = encode_psg_script([
        v(1, 15) + v(2, 15) + v(3, 15) + psg_tone(0, 128) + v(0, 2),
        psg_tone(0, 96) + v(0, 2),
        psg_tone(0, 86) + v(0, 6),
        v(0, 11),
    ])

    # Clean 2-note cyber confirm chime for Start (7 frames = 117 ms)
    sfx_confirm = encode_psg_script([
        v(1, 15) + v(2, 15) + v(3, 15) + psg_tone(0, 112) + v(0, 1),
        psg_tone(0, 112) + v(0, 4),
        psg_tone(0, 84) + v(0, 1),
        psg_tone(0, 84) + v(0, 3),
        psg_tone(0, 74) + v(0, 5),
        v(0, 9),
        v(0, 13),
    ])
    return sfx_move, sfx_toggle, sfx_confirm


def apply(rom: RomImage) -> None:
    # 1. Ensure shared 60 Hz SN76489 PSG SFX player is installed
    ensure_psg_player(rom)
    sfx_move, sfx_toggle, sfx_confirm = _build_psg_sfx()
    sfx_move_addr = rom.alloc(len(sfx_move), align=2)
    rom.write_bytes(sfx_move_addr, sfx_move)
    sfx_toggle_addr = rom.alloc(len(sfx_toggle), align=2)
    rom.write_bytes(sfx_toggle_addr, sfx_toggle)
    sfx_confirm_addr = rom.alloc(len(sfx_confirm), align=2)
    rom.write_bytes(sfx_confirm_addr, sfx_confirm)

    # 3. Allocate 41 custom 4bpp tiles (1,312 bytes) and prebuilt Plane A row tables
    tiles_bytes = _build_overlay_tiles(rom)
    tiles_addr = rom.alloc(len(tiles_bytes), align=2)
    rom.write_bytes(tiles_addr, tiles_bytes)
    tile_longs_m1 = (len(tiles_bytes) // 4) - 1

    tables = _build_row_tables()
    tbl_addrs: dict[str, int] = {}
    for k, data in tables.items():
        addr = rom.alloc(len(data), align=2)
        rom.write_bytes(addr, data)
        tbl_addrs[k] = addr

    # Read current title-loop tick target at $0337D4 (points to title_reslopped's flash_tick_cave
    # if enabled, or vanilla $025072 otherwise) so RE-SLOPPED finishes flashing cleanly.
    title_tick_target = struct.unpack_from(">I", rom.data, 0x0337D4)[0]

    # Precompute Plane A VDP write commands for rows 5..15 at col BOX_COL
    def row_cmd(r: int) -> int:
        return _vdp_vram_write_cmd(0xC000 + (r * 64 + BOX_COL) * 2)

    vram_tiles_cmd = _vdp_vram_write_cmd(VRAM_TILE_BASE_ADDR)
    row_stride = BOX_WIDTH * 2  # 76 bytes per row

    # 4. Options overlay main routine hooked at $0337E4 (replaces `move.w #$80, d3; moveq #0, d4`)
    overlay_cave = rom.alloc_asm(f"""
        movem.l d0-d4/a0-a1, -(sp)

        /* Initialize options to defaults (0=Adjusted, 0=Automatic) and reset cursor to > START */
        clr.w   0x{RAM_OPT_TIME_LIMIT:08X}.l
        clr.w   0x{RAM_OPT_RELOAD_MODE:08X}.l
        clr.w   0x{RAM_MENU_CURSOR:08X}.l
        move.w  0x00FF161A.l, d0
        andi.w  #0x000F, d0
        move.w  d0, 0x{RAM_MENU_PREV_DPAD:08X}.l
        move.w  #1, 0x{RAM_MENU_DIRTY:08X}.l

        /* Sync to VBlank, set Palette 3 idx 14 = $0400 (navy bg) in CRAM + staging,
           upload 43 overlay tiles to VRAM $F600, and draw static frame rows */
        bsr.w   .wait_vblank
        move.w  #0x0400, 0x00FF2106.l
        move.w  #0x8F02, 0x00C00004.l
        move.l  #0xC07C0000, 0x00C00004.l
        move.w  #0x0400, 0x00C00000.l

        lea.l   0x{tiles_addr:08X}.l, a0
        move.l  #0x{vram_tiles_cmd:08X}, d0
        move.w  #{tile_longs_m1}, d1
        jsr     0x00000638.l

        lea.l   0x{tbl_addrs['top']:08X}.l, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 0):08X}, d0
        bsr.w   .write_row
        lea.l   0x{tbl_addrs['blank']:08X}.l, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 1):08X}, d0
        bsr.w   .write_row
        lea.l   0x{tbl_addrs['blank']:08X}.l, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 3):08X}, d0
        bsr.w   .write_row
        lea.l   0x{tbl_addrs['blank']:08X}.l, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 4):08X}, d0
        bsr.w   .write_row
        lea.l   0x{tbl_addrs['blank']:08X}.l, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 7):08X}, d0
        bsr.w   .write_row
        lea.l   0x{tbl_addrs['blank']:08X}.l, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 10):08X}, d0
        bsr.w   .write_row
        lea.l   0x{tbl_addrs['bot']:08X}.l, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 11):08X}, d0
        bsr.w   .write_row

        /* Play crisp open blip */
        move.l  #0x{sfx_move_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l

        /* Main overlay loop (60 Hz VBlank synced) */
    .menu_loop:
        bsr.w   .wait_vblank

        /* Redraw the 5 dynamic rows if dirty */
        tst.w   0x{RAM_MENU_DIRTY:08X}.l
        beq.b   .no_redraw
        clr.w   0x{RAM_MENU_DIRTY:08X}.l
        bsr.w   .draw_dynamic_rows
    .no_redraw:

        /* Keep title audio + RE-SLOPPED flash-on ticking */
        jsr     0x{title_tick_target:08X}.l

        /* Poll controller ($000402 -> d0: bits 0..3 held D-pad, bits 4..7 new B/C/A/Start) */
        jsr     0x00000402.l

        /* Edge-detect D-pad bits 0..3 into d1; keep button bits 4..7 in d0 */
        move.w  d0, d1
        andi.w  #0x000F, d1
        move.w  0x{RAM_MENU_PREV_DPAD:08X}.l, d2
        move.w  d1, 0x{RAM_MENU_PREV_DPAD:08X}.l
        not.w   d2
        and.w   d2, d1

        /* Start (bit 7) on any row launches the game immediately */
        btst    #7, d0
        bne.w   .confirm_start

        /* A (bit 6), B (bit 4), or C (bit 5) */
        move.w  d0, d2
        andi.w  #0x0070, d2
        beq.b   .check_dpad
        tst.w   0x{RAM_MENU_CURSOR:08X}.l
        beq.w   .confirm_start
        /* On row 1 or 2, A/B/C cycles the option forward (same as Right) */
        ori.w   #0x0008, d1

    .check_dpad:
        /* Up (bit 0) */
        btst    #0, d1
        beq.b   .check_down
        move.w  0x{RAM_MENU_CURSOR:08X}.l, d2
        subq.w  #1, d2
        bpl.b   .set_cur_up
        moveq   #2, d2
    .set_cur_up:
        move.w  d2, 0x{RAM_MENU_CURSOR:08X}.l
        move.w  #1, 0x{RAM_MENU_DIRTY:08X}.l
        move.l  #0x{sfx_move_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l
        bra.w   .menu_loop

    .check_down:
        /* Down (bit 1) */
        btst    #1, d1
        beq.b   .check_left
        move.w  0x{RAM_MENU_CURSOR:08X}.l, d2
        addq.w  #1, d2
        cmpi.w  #3, d2
        blt.b   .set_cur_dn
        moveq   #0, d2
    .set_cur_dn:
        move.w  d2, 0x{RAM_MENU_CURSOR:08X}.l
        move.w  #1, 0x{RAM_MENU_DIRTY:08X}.l
        move.l  #0x{sfx_move_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l
        bra.w   .menu_loop

    .check_left:
        /* Left (bit 2) */
        btst    #2, d1
        beq.b   .check_right
        move.w  0x{RAM_MENU_CURSOR:08X}.l, d2
        cmpi.w  #1, d2
        beq.b   .time_left
        cmpi.w  #2, d2
        beq.b   .reload_toggle
        bra.w   .menu_loop
    .time_left:
        move.w  0x{RAM_OPT_TIME_LIMIT:08X}.l, d3
        subq.w  #1, d3
        bpl.b   .store_time
        moveq   #2, d3
        bra.b   .store_time

    .check_right:
        /* Right (bit 3) */
        btst    #3, d1
        beq.w   .menu_loop
        move.w  0x{RAM_MENU_CURSOR:08X}.l, d2
        cmpi.w  #1, d2
        beq.b   .time_right
        cmpi.w  #2, d2
        beq.b   .reload_toggle
        bra.w   .menu_loop
    .time_right:
        move.w  0x{RAM_OPT_TIME_LIMIT:08X}.l, d3
        addq.w  #1, d3
        cmpi.w  #3, d3
        blt.b   .store_time
        moveq   #0, d3
    .store_time:
        move.w  d3, 0x{RAM_OPT_TIME_LIMIT:08X}.l
        move.w  #1, 0x{RAM_MENU_DIRTY:08X}.l
        move.l  #0x{sfx_toggle_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l
        bra.w   .menu_loop

    .reload_toggle:
        eori.w  #1, 0x{RAM_OPT_RELOAD_MODE:08X}.l
        move.w  #1, 0x{RAM_MENU_DIRTY:08X}.l
        move.l  #0x{sfx_toggle_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l
        bra.w   .menu_loop

    .confirm_start:
        move.l  #0x{sfx_confirm_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l
        /* Let confirm chime play briefly (6 frames = 0.10s) before fading out */
        moveq   #5, d2
    .confirm_wait:
        bsr.b   .wait_vblank
        jsr     0x{title_tick_target:08X}.l
        dbra    d2, .confirm_wait

        movem.l (sp)+, d0-d4/a0-a1
        /* Replaced vanilla instructions at $0337E4..$0337E9 before `jsr $00045C` */
        move.w  #0x0080, d3
        moveq   #0, d4
        rts

    /* Helper: spin until 60 Hz VBlank frame_counter ($FF0000) advances */
    .wait_vblank:
        move.w  0x00FF0000.l, d4
    .vb_spin:
        cmp.w   0x00FF0000.l, d4
        beq.b   .vb_spin
        rts

    /* Helper: copy 38 nametable words from (a0) to VDP VRAM cmd d0 */
    .write_row:
        move.w  #0x8F02, 0x00C00004.l
        move.l  d0, 0x00C00004.l
        moveq   #{BOX_WIDTH - 1}, d1
    .wr_loop:
        move.w  (a0)+, 0x00C00000.l
        dbra    d1, .wr_loop
        rts

    /* Helper: redraw the 5 dynamic rows (START, TIME LIMITS + ul, RELOADING + ul) */
    .draw_dynamic_rows:
        /* Row 7: START */
        lea.l   0x{tbl_addrs['start']:08X}.l, a0
        tst.w   0x{RAM_MENU_CURSOR:08X}.l
        bne.b   .start_row_go
        adda.w  #{row_stride}, a0
    .start_row_go:
        move.l  #0x{row_cmd(BOX_TOP_ROW + 2):08X}, d0
        bsr.b   .write_row

        /* Row 10: TIME LIMITS (index = (cursor == 1 ? 3 : 0) + opt_time) */
        move.w  0x{RAM_OPT_TIME_LIMIT:08X}.l, d2
        cmpi.w  #1, 0x{RAM_MENU_CURSOR:08X}.l
        bne.b   .time_row_idx
        addq.w  #3, d2
    .time_row_idx:
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['time']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 5):08X}, d0
        bsr.w   .write_row

        /* Row 11: TIME LIMITS underline */
        move.w  0x{RAM_OPT_TIME_LIMIT:08X}.l, d2
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['time_ul']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 6):08X}, d0
        bsr.w   .write_row

        /* Row 13: RELOADING (index = (cursor == 2 ? 2 : 0) + opt_reload) */
        move.w  0x{RAM_OPT_RELOAD_MODE:08X}.l, d2
        cmpi.w  #2, 0x{RAM_MENU_CURSOR:08X}.l
        bne.b   .reload_row_idx
        addq.w  #2, d2
    .reload_row_idx:
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['reload']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 8):08X}, d0
        bsr.w   .write_row

        /* Row 14: RELOADING underline */
        move.w  0x{RAM_OPT_RELOAD_MODE:08X}.l, d2
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['reload_ul']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 9):08X}, d0
        bsr.w   .write_row
        rts
    """)

    rom.patch_jsr(
        0x0337E4,
        overlay_cave,
        expected=bytes.fromhex("363C00807800"),
    )
