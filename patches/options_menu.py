"""
patches/options_menu.py — Title-screen Options Overlay (Time Limits, Gun Reload, Earn Lives & Level Select).

Opens a compact, Technocop-styled cyber-HUD overlay directly over the title screen
when the player presses Start (above the TECHNOCOP / RE-SLOPPED logo), allowing
quick selection of:
  - > START (default cursor row — pressing Start twice launches immediately)
  - TIME LIMITS: ADJUSTED | ORIGINAL | OFF
  - GUN RELOAD:  AUTOMATIC | NONE
  - EARN LIVES:  ON | OFF (default ON)
  - LEVEL:       < 1D > .. < 11F > (#D = driving stage, #F = on-foot stage)

How it works:
  - Stores options in unused low RAM ($FF002C..$FF002D, $FF0068..$FF006B, and $FF0070..$FF0071),
    which are cleared to 0 (defaults) when the intro starfield exits ($03460C)
    before the title screen and are NEVER cleared by post-title init ($032E9E
    starts at $FF0090) or touched by LZW decompression ($FF2E5A..) or gameplay:
      * $FF0068 (word): opt_time_limit  (0=Adjusted, 1=Original, 2=Off)
      * $FF006A (word): opt_reload_mode (0=Automatic, 1=None)
      * $FF002C (word): opt_earn_lives  (0=Off, 1=On)
      * $FF0070 (word): opt_start_level (0..21: stage_idx=val>>1, onfoot=val&1)
  - Uses Technocop's native 4x7 narrow HUD bitmap font ($001406, A-Z + 0-9,
    2 glyphs packed per 8x8 tile) so the overlay is crisp, compact, and centered
    in a 24x13-tile (192x104 px) cyber-terminal frame (cols 8..31, rows 4..16)
    with generous view of the title artwork around it:
      * Palette 0: deep midnight-navy interior ($400), cyber-blue double bevel
        with gold corner brackets, silver-white ($AAA) labels & unselected values
      * Palette 3: RE-SLOPPED neon pink ($C6E/$EAE) for selected values, 2px
        underline, and '>' cursor (reusing Palette 3's unused index 14 = $0400
        for a seamless midnight-navy background)
  - Deduplicates all 2-character tile pairs and uploads them into free title
    VRAM $A000..$BFFF (well within the 256-tile budget; copyright text ends at
    $98FF and Plane A begins at $C000).
  - Hooks $0337E4 (immediately after the title Start-wait loop exits, before
    $00045C fade-out) for the overlay UI, and hooks $032EFE (after shared game
    state init, right before driving setup $032F04) to apply the selected stage
    ($FF2512, $FF1734, $FF17AC, and stage-appropriate VMAX upgrades) and either
    proceed into driving (#D) or jump directly to $0332DA on-foot (#F).

Cross-references: docs/MEMORY_MAP.md ($000402, $00045C, $000638, $001406,
$025072, $032EFE, $0332DA, $0337D2, $0337E4, $FF0000, $FF002C, $FF0068,
$FF006A, $FF0070, $FF161A, $FF1734, $FF17AC, $FF2512, $FF2640).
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
    "Opens a compact arcade-styled options overlay on title Start press to configure "
    "Time Limits (Adjusted / Original / Off), Gun Reload (Automatic / None), "
    "Earn Lives (On / Off), and Level Select (1D..11F)."
)

# Runtime option words in unused low RAM ($FF002C..$FF002D, $FF0068..$FF006B, $FF0070..$FF0071)
RAM_OPT_TIME_LIMIT = 0x00FF0068   # word: 0=Adjusted, 1=Original, 2=Off
RAM_OPT_RELOAD_MODE = 0x00FF006A  # word: 0=Automatic, 1=None
RAM_OPT_EARN_LIVES = 0x00FF002C   # word: 0=Off, 1=On (default)
RAM_OPT_START_LEVEL = 0x00FF0070  # word: 0..21 (stage = (val>>1)+1, onfoot = val&1)

NUM_LEVEL_CHOICES = 22            # 11 stages x (D, F): 1D, 1F, 2D, 2F, ..., 11D, 11F

# Temporary overlay state in dead title scratch RAM ($FF2E5E..$FF2E63)
RAM_MENU_CURSOR = 0x00FF2E5E      # word: 0=START, 1=TIME LIMITS, 2=GUN RELOAD, 3=EARN LIVES, 4=LEVEL
RAM_MENU_PREV_DPAD = 0x00FF2E60   # word: previous frame's D-pad bits ($0F)
RAM_MENU_DIRTY = 0x00FF2E62       # word: non-zero => redraw dynamic rows next VBlank

# Overlay geometry on Plane A ($C000, 64x32 tilemap, 40x28 visible)
# 24x13 tiles = 192x104 px, centered horizontally (cols 8..31, 64 px L/R margins)
# and vertically above TECHNOCOP (rows 4..16, Y = 32..135; TECHNOCOP at Y = 154)
BOX_COL = 8
BOX_WIDTH = 24
BOX_TOP_ROW = 4
# Pixel row (0..7) inside BOX_TOP_ROW + 1 where ">START" begins.
# 5 gives: 9px top margin, 12px START->options gap, 9px between options, 10px bottom margin.
START_Y_OFFSET = 5

# VRAM destination for deduplicated 4bpp tiles ($A000..$BFFF = 256 free tiles: $500..$5FF)
VRAM_TILE_BASE_ADDR = 0xA000
VRAM_TILE_BASE_IDX = VRAM_TILE_BASE_ADDR // 32  # 0x0500
MAX_VRAM_TILES = 256

# Palette 0 color indices (box interior, cyber-blue border, silver labels & unselected):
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
P3_MAGENTA_HOT = 8    # $A0E electric magenta (cursor shadow)
P3_PINK_HOT = 9       # $A2E hot neon pink (underline shadow)
P3_PINK_NEON = 10     # $C6E vibrant RE-SLOPPED neon pink (selected text)
P3_PINK_BRIGHT = 12   # $EAE bright electric pink (cursor & underline highlight)
P3_BG_NAVY = 14       # $400 deep midnight navy (seamless match with Palette 0 idx 2)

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


def _extract_hud_glyph_4x8(rom: RomImage, ch: str, fg: int, bg: int) -> list[list[int]]:
    """
    Extract a 4x7 glyph from Technocop's native HUD font ($001406) and pad row 7
    with `bg` to form a 4x8 pixel half-tile. Supports 'A'-'Z', '0'-'9', '<', '>', and ' '.
    """
    if ch == " ":
        return [[bg] * 4 for _ in range(8)]
    if ch == "<":
        pats = ("....", "...#", "..#.", ".#..", "..#.", "...#", "....", "....")
        return [[fg if c == "#" else bg for c in row] for row in pats]
    if ch == ">":
        pats = ("....", ".#..", "..#.", "...#", "..#.", ".#..", "....", "....")
        return [[fg if c == "#" else bg for c in row] for row in pats]
    if "0" <= ch <= "9":
        idx = 31 + (ord(ch) - ord("0"))
    else:
        idx = ord(ch) - ord("A")
    off = 0x001406 + idx * 14
    rows: list[list[int]] = []
    for r in range(7):
        b0, b1 = rom.data[off + r * 2], rom.data[off + r * 2 + 1]
        px = [(b0 >> 4) & 0xF, b0 & 0xF, (b1 >> 4) & 0xF, b1 & 0xF]
        rows.append([fg if v == 5 else bg for v in px])
    rows.append([bg] * 4)
    return rows


def _pack_hud_pair(rom: RomImage, left_ch: str, right_ch: str, fg: int, bg: int) -> bytes:
    """Pack two 4x8 HUD font glyphs side-by-side into one 8x8 Genesis 4bpp tile."""
    lg = _extract_hud_glyph_4x8(rom, left_ch, fg, bg)
    rg = _extract_hud_glyph_4x8(rom, right_ch, fg, bg)
    return _pack_4bpp_tile([lg[r] + rg[r] for r in range(8)])


class _TileAtlas:
    """Deduplicating tile atlas for the overlay (fits within 80 VRAM tiles at $F600)."""

    def __init__(self, rom: RomImage) -> None:
        self.rom = rom
        self.tiles: list[bytes] = []
        self.key_to_idx: dict[tuple, int] = {}

    def add(self, key: tuple, tile_bytes: bytes) -> int:
        if key not in self.key_to_idx:
            idx = len(self.tiles)
            self.tiles.append(tile_bytes)
            self.key_to_idx[key] = idx
        return self.key_to_idx[key]

    def nt_word(self, rel_idx: int, pal: int = 0) -> int:
        return 0x8000 | ((pal & 3) << 13) | (VRAM_TILE_BASE_IDX + rel_idx)

    def pair_nt(self, pair: str, is_selected: bool) -> int:
        assert len(pair) == 2
        if pair == "  ":
            return self.nt_word(self.key_to_idx[("bg",)], pal=0)
        pal = 3 if is_selected else 0
        fg = P3_PINK_NEON if is_selected else COL_SILVER
        bg = P3_BG_NAVY if is_selected else COL_BG_NAVY
        key = ("pair", pair, pal)
        if key not in self.key_to_idx:
            self.add(key, _pack_hud_pair(self.rom, pair[0], pair[1], fg, bg))
        return self.nt_word(self.key_to_idx[key], pal=pal)

    def underline_nt(self, mask_bits: tuple[int, int]) -> int:
        """
        Build/reuse a 2px RE-SLOPPED pink underline tile for a 2-char cell.
        `mask_bits` = (left_mode, right_mode) where mode is:
          0 = blank, 1 = start of word (x=1..3), 2 = continuation (x=0..3).
        """
        key = ("ul", mask_bits)
        if key not in self.key_to_idx:
            PB, PK, PH = P3_BG_NAVY, P3_PINK_BRIGHT, P3_PINK_HOT
            row0, row1 = [], []
            for mode in mask_bits:
                if mode == 0:
                    row0.extend([PB, PB, PB, PB])
                    row1.extend([PB, PB, PB, PB])
                elif mode == 1:
                    row0.extend([PB, PK, PK, PK])
                    row1.extend([PB, PH, PH, PH])
                else:
                    row0.extend([PK, PK, PK, PK])
                    row1.extend([PH, PH, PH, PH])
            grid = [row0, row1] + [[PB] * 8 for _ in range(6)]
            self.add(key, _pack_4bpp_tile(grid))
        return self.nt_word(self.key_to_idx[key], pal=3)


def _init_static_tiles(atlas: _TileAtlas) -> None:
    """Register the solid interior, 8 border tiles, and compact '>' cursor."""
    B = COL_BG_NAVY
    D = COL_BLUE_MID
    M = COL_BLUE_BRIGHT
    H = COL_BLUE_CYAN
    G = COL_GOLD_BRIGHT
    Y = COL_GOLD_LIGHT
    A = COL_GOLD_DARK

    atlas.add(("bg",), _pack_4bpp_tile([[B] * 8 for _ in range(8)]))

    atlas.add(("tl",), _pack_4bpp_tile([
        [0, 0, 0, 0, 0, 0, 0, 0],
        [0, Y, Y, Y, Y, G, H, H],
        [0, Y, G, A, A, M, M, M],
        [0, Y, A, B, B, B, D, D],
        [0, Y, A, B, B, B, B, B],
        [0, G, M, B, B, B, B, B],
        [0, H, M, D, B, B, B, B],
        [0, H, M, D, B, B, B, B],
    ]))
    atlas.add(("t",), _pack_4bpp_tile([
        [0] * 8, [H] * 8, [M] * 8, [D] * 8, [B] * 8, [B] * 8, [B] * 8, [B] * 8,
    ]))
    atlas.add(("tr",), _pack_4bpp_tile([
        [0, 0, 0, 0, 0, 0, 0, 0],
        [H, H, G, Y, Y, Y, Y, 0],
        [M, M, M, A, A, G, Y, 0],
        [D, D, B, B, B, A, Y, 0],
        [B, B, B, B, B, A, Y, 0],
        [B, B, B, B, B, M, G, 0],
        [B, B, B, B, D, M, H, 0],
        [B, B, B, B, D, M, H, 0],
    ]))
    atlas.add(("l",), _pack_4bpp_tile([[0, H, M, D, B, B, B, B] for _ in range(8)]))
    atlas.add(("r",), _pack_4bpp_tile([[B, B, B, B, D, M, H, 0] for _ in range(8)]))
    atlas.add(("bl",), _pack_4bpp_tile([
        [0, H, M, D, B, B, B, B],
        [0, H, M, D, B, B, B, B],
        [0, G, M, B, B, B, B, B],
        [0, Y, A, B, B, B, B, B],
        [0, Y, A, B, B, B, D, D],
        [0, Y, G, A, A, M, M, M],
        [0, Y, Y, Y, Y, G, H, H],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]))
    atlas.add(("b",), _pack_4bpp_tile([
        [B] * 8, [B] * 8, [B] * 8, [B] * 8, [D] * 8, [M] * 8, [H] * 8, [0] * 8,
    ]))
    atlas.add(("br",), _pack_4bpp_tile([
        [B, B, B, B, D, M, H, 0],
        [B, B, B, B, D, M, H, 0],
        [B, B, B, B, B, M, G, 0],
        [B, B, B, B, B, A, Y, 0],
        [D, D, B, B, B, A, Y, 0],
        [M, M, M, A, A, G, Y, 0],
        [H, H, G, Y, Y, Y, Y, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]))

    # Compact 4x7-matched '>' cursor in right half of its 8x8 cell (x=4..6, leaving
    # x=7 blank + next glyph's x=0 blank = crisp 2 px gap before first letter!)
    PB, PK, PM = P3_BG_NAVY, P3_PINK_BRIGHT, P3_MAGENTA_HOT
    atlas.add(("cursor",), _pack_4bpp_tile([
        [PB, PB, PB, PB, PK, PB, PB, PB],
        [PB, PB, PB, PB, PM, PK, PB, PB],
        [PB, PB, PB, PB, PB, PM, PK, PB],
        [PB, PB, PB, PB, PB, PB, PK, PB],
        [PB, PB, PB, PB, PB, PM, PK, PB],
        [PB, PB, PB, PB, PM, PK, PB, PB],
        [PB, PB, PB, PB, PK, PB, PB, PB],
        [PB, PB, PB, PB, PB, PB, PB, PB],
    ]))


def _make_text_row(
    atlas: _TileAtlas,
    segments: list[tuple[int, str, bool]],
    cursor: bool = False,
) -> bytes:
    """
    Build a 24-word Plane A row using 4x7 HUD font pairs inside the 22 interior tiles
    (44 half-tile character slots 0..43).
    Content sits at slots 3..40 (cursor '>' at slot 3, text starting at slot 4,
    longest line ending at slot 40 -> exact 12 px padding on both left and right!).
    All segment start slots must be EVEN so each 8x8 tile has a single palette.
    """
    interior_chars = [" "] * ((BOX_WIDTH - 2) * 2)  # 44 half-tile slots
    interior_sel = [False] * ((BOX_WIDTH - 2) * 2)
    for slot, text, is_sel in segments:
        assert slot % 2 == 0, f"Segment {text!r} must start on even half-tile slot, got {slot}"
        for i, ch in enumerate(text):
            interior_chars[slot + i] = ch
            interior_sel[slot + i] = is_sel

    row = [atlas.nt_word(atlas.key_to_idx[("bg",)], pal=0)] * BOX_WIDTH
    row[0] = atlas.nt_word(atlas.key_to_idx[("l",)], pal=0)
    row[BOX_WIDTH - 1] = atlas.nt_word(atlas.key_to_idx[("r",)], pal=0)

    for t in range(BOX_WIDTH - 2):
        s = t * 2
        if cursor and s == 2:
            row[1 + t] = atlas.nt_word(atlas.key_to_idx[("cursor",)], pal=3)
        else:
            pair = interior_chars[s] + interior_chars[s + 1]
            sel = interior_sel[s] or interior_sel[s + 1]
            row[1 + t] = atlas.pair_nt(pair, sel)

    return b"".join(struct.pack(">H", w) for w in row)


def _make_underline_row(atlas: _TileAtlas, start_slot: int, length: int) -> bytes:
    """Build a 24-word Plane A underline row aligned pixel-for-pixel under a HUD word."""
    assert start_slot % 2 == 0
    modes = [0] * ((BOX_WIDTH - 2) * 2)
    for i in range(length):
        modes[start_slot + i] = 1 if i == 0 else 2

    row = [atlas.nt_word(atlas.key_to_idx[("bg",)], pal=0)] * BOX_WIDTH
    row[0] = atlas.nt_word(atlas.key_to_idx[("l",)], pal=0)
    row[BOX_WIDTH - 1] = atlas.nt_word(atlas.key_to_idx[("r",)], pal=0)
    for t in range(BOX_WIDTH - 2):
        m = (modes[t * 2], modes[t * 2 + 1])
        if m != (0, 0):
            row[1 + t] = atlas.underline_nt(m)
    return b"".join(struct.pack(">H", w) for w in row)


def _make_shifted_start_rows(
    atlas: _TileAtlas,
    is_selected: bool,
    y_offset: int,
) -> tuple[bytes, bytes]:
    """
    Build the two 24-word Plane A rows (BOX_TOP_ROW+1, BOX_TOP_ROW+2) for '>START'
    positioned at sub-tile vertical offset `y_offset` (0..7) so START sits as its own
    block ~12 px above the grouped options block while keeping balanced top/bottom margins.
    """
    assert 0 <= y_offset <= 7
    pal = 3 if is_selected else 0
    fg = P3_PINK_NEON if is_selected else COL_SILVER
    bg = P3_BG_NAVY if is_selected else COL_BG_NAVY

    top_row = [atlas.nt_word(atlas.key_to_idx[("bg",)], pal=0)] * BOX_WIDTH
    bot_row = [atlas.nt_word(atlas.key_to_idx[("bg",)], pal=0)] * BOX_WIDTH
    top_row[0] = bot_row[0] = atlas.nt_word(atlas.key_to_idx[("l",)], pal=0)
    top_row[BOX_WIDTH - 1] = bot_row[BOX_WIDTH - 1] = atlas.nt_word(
        atlas.key_to_idx[("r",)], pal=0
    )

    if is_selected:
        PB, PK, PM = P3_BG_NAVY, P3_PINK_BRIGHT, P3_MAGENTA_HOT
        cur_glyph = [
            [PB, PB, PB, PB, PK, PB, PB, PB],
            [PB, PB, PB, PB, PM, PK, PB, PB],
            [PB, PB, PB, PB, PB, PM, PK, PB],
            [PB, PB, PB, PB, PB, PB, PK, PB],
            [PB, PB, PB, PB, PB, PM, PK, PB],
            [PB, PB, PB, PB, PM, PK, PB, PB],
            [PB, PB, PB, PB, PK, PB, PB, PB],
        ]
        grid = [[PB] * 8 for _ in range(16)]
        for r in range(7):
            grid[y_offset + r] = cur_glyph[r]
        ti = atlas.add(("start_cur_top", y_offset), _pack_4bpp_tile(grid[:8]))
        bi = atlas.add(("start_cur_bot", y_offset), _pack_4bpp_tile(grid[8:]))
        top_row[2] = atlas.nt_word(ti, pal=3)
        bot_row[2] = atlas.nt_word(bi, pal=3)

    for idx, pair in enumerate(("ST", "AR", "T ")):
        lg = _extract_hud_glyph_4x8(atlas.rom, pair[0], fg, bg)
        rg = _extract_hud_glyph_4x8(atlas.rom, pair[1], fg, bg)
        grid = [[bg] * 8 for _ in range(16)]
        for r in range(7):
            grid[y_offset + r] = lg[r] + rg[r]
        ti = atlas.add(("pair_shift_top", pair, pal, y_offset), _pack_4bpp_tile(grid[:8]))
        bi = atlas.add(("pair_shift_bot", pair, pal, y_offset), _pack_4bpp_tile(grid[8:]))
        col = 3 + idx  # slot 4 -> tile 2 -> row[1 + 2] = row[3]
        top_row[col] = atlas.nt_word(ti, pal=pal)
        bot_row[col] = atlas.nt_word(bi, pal=pal)

    return (
        b"".join(struct.pack(">H", w) for w in top_row),
        b"".join(struct.pack(">H", w) for w in bot_row),
    )


def _build_overlay_assets(rom: RomImage) -> tuple[bytes, dict[str, bytes]]:
    """Build deduplicated 4bpp tile atlas and all static & dynamic 24-word Plane A rows."""
    atlas = _TileAtlas(rom)
    _init_static_tiles(atlas)

    top_border = (
        [atlas.nt_word(atlas.key_to_idx[("tl",)])]
        + [atlas.nt_word(atlas.key_to_idx[("t",)])] * (BOX_WIDTH - 2)
        + [atlas.nt_word(atlas.key_to_idx[("tr",)])]
    )
    bot_border = (
        [atlas.nt_word(atlas.key_to_idx[("bl",)])]
        + [atlas.nt_word(atlas.key_to_idx[("b",)])] * (BOX_WIDTH - 2)
        + [atlas.nt_word(atlas.key_to_idx[("br",)])]
    )
    blank = _make_text_row(atlas, [])

    # Rows +1..+2: START (sub-tile shifted for 9px top margin & 12px gap to options)
    st_unsel_top, st_unsel_bot = _make_shifted_start_rows(atlas, False, START_Y_OFFSET)
    st_sel_top, st_sel_bot = _make_shifted_start_rows(atlas, True, START_Y_OFFSET)
    rows_start_top = st_unsel_top + st_sel_top
    rows_start_bot = st_unsel_bot + st_sel_bot

    # Row +4: TIME LIMITS
    # Half-tile slots (0..43):
    #   > @ 3 | "TIME LIMITS" @ 4..14 | 3 spaces | "ADJUSTED" @ 18..25 |
    #   2 spaces | "ORIGINAL" @ 28..35 | 2 spaces | "OFF" @ 38..40
    # Left padding = 3 half-tiles (12 px), Right padding = 3 half-tiles (12 px).
    rows_time = b"".join([
        _make_text_row(
            atlas,
            [
                (4, "TIME LIMITS", False),
                (18, "ADJUSTED", opt == 0),
                (28, "ORIGINAL", opt == 1),
                (38, "OFF", opt == 2),
            ],
            cursor=bool(cur),
        )
        for cur in (0, 1)
        for opt in (0, 1, 2)
    ])

    rows_time_ul = b"".join([
        _make_underline_row(atlas, 18, 8),
        _make_underline_row(atlas, 28, 8),
        _make_underline_row(atlas, 38, 3),
    ])

    # Row +6: GUN RELOAD
    # Half-tile slots (0..43):
    #   > @ 3 | "GUN RELOAD" @ 4..13 | "AUTOMATIC" @ 18..26 | "NONE" @ 30..33
    rows_reload = b"".join([
        _make_text_row(
            atlas,
            [
                (4, "GUN RELOAD", False),
                (18, "AUTOMATIC", opt == 0),
                (30, "NONE", opt == 1),
            ],
            cursor=bool(cur),
        )
        for cur in (0, 1)
        for opt in (0, 1)
    ])

    rows_reload_ul = b"".join([
        _make_underline_row(atlas, 18, 9),
        _make_underline_row(atlas, 30, 4),
    ])

    # Row +8: EARN LIVES
    # Half-tile slots (0..43):
    #   > @ 3 | "EARN LIVES" @ 4..13 | "ON" @ 18..19 | "OFF" @ 24..26
    rows_lives = b"".join([
        _make_text_row(
            atlas,
            [
                (4, "EARN LIVES", False),
                (18, "ON", opt == 1),
                (24, "OFF", opt == 0),
            ],
            cursor=bool(cur),
        )
        for cur in (0, 1)
        for opt in (0, 1)
    ])

    rows_lives_ul = b"".join([
        _make_underline_row(atlas, 24, 3),  # opt == 0 (OFF)
        _make_underline_row(atlas, 18, 2),  # opt == 1 (ON)
    ])

    # Row +10: LEVEL (< 1D > .. < 11F >, #D = driving, #F = on-foot)
    # Half-tile slots (0..43):
    #   > @ 3 | "LEVEL" @ 4..8 | "< " @ 16..17 | "1D" @ 18..19 | " >" @ 20..21
    #   (for 3-char "10D".."11F": "10D" @ 18..20 | "> " @ 22..23)
    level_labels = [
        f"{(i >> 1) + 1}{'F' if (i & 1) else 'D'}"
        for i in range(NUM_LEVEL_CHOICES)
    ]
    rows_level = b"".join([
        _make_text_row(
            atlas,
            [
                (4, "LEVEL", False),
                (16, "< ", False),
                (18, lbl, True),
                (20 if len(lbl) == 2 else 22, " >" if len(lbl) == 2 else "> ", False),
            ],
            cursor=bool(cur),
        )
        for cur in (0, 1)
        for lbl in level_labels
    ])

    rows_level_ul = b"".join([
        _make_underline_row(atlas, 18, 2),  # 1D..9F
        _make_underline_row(atlas, 18, 3),  # 10D..11F
    ])

    assert len(atlas.tiles) <= MAX_VRAM_TILES, (
        f"Overlay used {len(atlas.tiles)} tiles, exceeds free VRAM budget ({MAX_VRAM_TILES})"
    )

    tables = {
        "top": b"".join(struct.pack(">H", w) for w in top_border),
        "bot": b"".join(struct.pack(">H", w) for w in bot_border),
        "blank": blank,
        "start_top": rows_start_top,
        "start_bot": rows_start_bot,
        "time": rows_time,
        "time_ul": rows_time_ul,
        "reload": rows_reload,
        "reload_ul": rows_reload_ul,
        "lives": rows_lives,
        "lives_ul": rows_lives_ul,
        "level": rows_level,
        "level_ul": rows_level_ul,
    }
    return b"".join(atlas.tiles), tables


def _build_psg_sfx() -> tuple[bytes, bytes, bytes]:
    """Build subtle, crisp 60 Hz SN76489 PSG blips for cursor move, option toggle, and confirm."""
    def v(ch: int, atten: int) -> list[int]:
        return psg_vol(ch, atten, MENU_SFX_ATTEN)

    sfx_move = encode_psg_script([
        v(1, 15) + v(2, 15) + v(3, 15) + psg_tone(0, 140) + v(0, 2),
        psg_tone(0, 118) + v(0, 5),
        v(0, 10),
    ])
    sfx_toggle = encode_psg_script([
        v(1, 15) + v(2, 15) + v(3, 15) + psg_tone(0, 128) + v(0, 2),
        psg_tone(0, 96) + v(0, 2),
        psg_tone(0, 86) + v(0, 6),
        v(0, 11),
    ])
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

    # 2. Build & allocate deduplicated 4bpp tiles and prebuilt 24-word Plane A row tables
    tiles_bytes, tables = _build_overlay_assets(rom)
    tiles_addr = rom.alloc(len(tiles_bytes), align=2)
    rom.write_bytes(tiles_addr, tiles_bytes)
    tile_longs_m1 = (len(tiles_bytes) // 4) - 1

    tbl_addrs: dict[str, int] = {}
    for k, data in tables.items():
        addr = rom.alloc(len(data), align=2)
        rom.write_bytes(addr, data)
        tbl_addrs[k] = addr

    # Read current title-loop tick target at $0337D4 (points to title_reslopped's flash_tick_cave
    # if enabled, or vanilla $025072 otherwise) so title audio stays live while the menu is open.
    title_tick_target = struct.unpack_from(">I", rom.data, 0x0337D4)[0]
    snap_wordmark_fn = getattr(rom, "title_reslopped_snap_fn", None)
    snap_wordmark_asm = (
        f"        jsr     0x{snap_wordmark_fn:08X}.l\n"
        if snap_wordmark_fn is not None
        else ""
    )

    def row_cmd(r: int) -> int:
        return _vdp_vram_write_cmd(0xC000 + (r * 64 + BOX_COL) * 2)

    vram_tiles_cmd = _vdp_vram_write_cmd(VRAM_TILE_BASE_ADDR)
    row_stride = BOX_WIDTH * 2  # 48 bytes per row

    # 3. Options overlay main routine hooked at $0337E4 (replaces `move.w #$80, d3; moveq #0, d4`)
    overlay_cave = rom.alloc_asm(f"""
        movem.l d0-d4/a0-a1, -(sp)

        /* Initialize options to defaults (Adjusted, Automatic, Earn Lives On, 1D) and reset cursor to > START */
        clr.w   0x{RAM_OPT_TIME_LIMIT:08X}.l
        clr.w   0x{RAM_OPT_RELOAD_MODE:08X}.l
        move.w  #1, 0x{RAM_OPT_EARN_LIVES:08X}.l
        clr.w   0x{RAM_OPT_START_LEVEL:08X}.l
        clr.w   0x{RAM_MENU_CURSOR:08X}.l
        move.w  0x00FF161A.l, d0
        andi.w  #0x000F, d0
        move.w  d0, 0x{RAM_MENU_PREV_DPAD:08X}.l
        move.w  #1, 0x{RAM_MENU_DIRTY:08X}.l

        /* Sync to VBlank, snap RE-SLOPPED wordmark & FINAL_PAL3 immediately if opened
           before the title flash settled, ensure Palette 3 idx 14 = $0400 (navy bg) in
           CRAM + staging, upload overlay tiles to VRAM $A000, and draw static frame rows */
        bsr.w   .wait_vblank
{snap_wordmark_asm}        move.w  #0x0400, 0x00FF2106.l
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
        move.l  #0x{row_cmd(BOX_TOP_ROW + 3):08X}, d0
        bsr.w   .write_row
        lea.l   0x{tbl_addrs['bot']:08X}.l, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 12):08X}, d0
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
        moveq   #4, d2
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
        cmpi.w  #5, d2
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
        beq.w   .reload_toggle
        cmpi.w  #3, d2
        beq.w   .lives_toggle
        cmpi.w  #4, d2
        beq.b   .level_left
        bra.w   .menu_loop
    .time_left:
        move.w  0x{RAM_OPT_TIME_LIMIT:08X}.l, d3
        subq.w  #1, d3
        bpl.w   .store_time
        moveq   #2, d3
        bra.w   .store_time
    .level_left:
        move.w  0x{RAM_OPT_START_LEVEL:08X}.l, d3
        subq.w  #1, d3
        bpl.w   .store_level
        moveq   #{NUM_LEVEL_CHOICES - 1}, d3
        bra.w   .store_level

    .check_right:
        /* Right (bit 3) */
        btst    #3, d1
        beq.w   .menu_loop
        move.w  0x{RAM_MENU_CURSOR:08X}.l, d2
        cmpi.w  #1, d2
        beq.b   .time_right
        cmpi.w  #2, d2
        beq.w   .reload_toggle
        cmpi.w  #3, d2
        beq.w   .lives_toggle
        cmpi.w  #4, d2
        beq.b   .level_right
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

    .level_right:
        move.w  0x{RAM_OPT_START_LEVEL:08X}.l, d3
        addq.w  #1, d3
        cmpi.w  #{NUM_LEVEL_CHOICES}, d3
        blt.b   .store_level
        moveq   #0, d3
    .store_level:
        move.w  d3, 0x{RAM_OPT_START_LEVEL:08X}.l
        move.w  #1, 0x{RAM_MENU_DIRTY:08X}.l
        move.l  #0x{sfx_toggle_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l
        bra.w   .menu_loop

    .reload_toggle:
        eori.w  #1, 0x{RAM_OPT_RELOAD_MODE:08X}.l
        move.w  #1, 0x{RAM_MENU_DIRTY:08X}.l
        move.l  #0x{sfx_toggle_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l
        bra.w   .menu_loop

    .lives_toggle:
        eori.w  #1, 0x{RAM_OPT_EARN_LIVES:08X}.l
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

    /* Helper: copy 24 nametable words from (a0) to VDP VRAM cmd d0 */
    .write_row:
        move.w  #0x8F02, 0x00C00004.l
        move.l  d0, 0x00C00004.l
        moveq   #{BOX_WIDTH - 1}, d1
    .wr_loop:
        move.w  (a0)+, 0x00C00000.l
        dbra    d1, .wr_loop
        rts

    /* Helper: redraw the 6 dynamic rows (START top/bot, TIME LIMITS + ul, GUN RELOAD + ul) */
    .draw_dynamic_rows:
        /* Rows +1..+2: START (sub-tile shifted) */
        lea.l   0x{tbl_addrs['start_top']:08X}.l, a0
        tst.w   0x{RAM_MENU_CURSOR:08X}.l
        bne.b   .start_top_go
        adda.w  #{row_stride}, a0
    .start_top_go:
        move.l  #0x{row_cmd(BOX_TOP_ROW + 1):08X}, d0
        bsr.w   .write_row

        lea.l   0x{tbl_addrs['start_bot']:08X}.l, a0
        tst.w   0x{RAM_MENU_CURSOR:08X}.l
        bne.b   .start_bot_go
        adda.w  #{row_stride}, a0
    .start_bot_go:
        move.l  #0x{row_cmd(BOX_TOP_ROW + 2):08X}, d0
        bsr.w   .write_row

        /* Row +4: TIME LIMITS (index = (cursor == 1 ? 3 : 0) + opt_time) */
        move.w  0x{RAM_OPT_TIME_LIMIT:08X}.l, d2
        cmpi.w  #1, 0x{RAM_MENU_CURSOR:08X}.l
        bne.b   .time_row_idx
        addq.w  #3, d2
    .time_row_idx:
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['time']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 4):08X}, d0
        bsr.w   .write_row

        /* Row +5: TIME LIMITS underline */
        move.w  0x{RAM_OPT_TIME_LIMIT:08X}.l, d2
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['time_ul']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 5):08X}, d0
        bsr.w   .write_row

        /* Row +6: GUN RELOAD (index = (cursor == 2 ? 2 : 0) + opt_reload) */
        move.w  0x{RAM_OPT_RELOAD_MODE:08X}.l, d2
        cmpi.w  #2, 0x{RAM_MENU_CURSOR:08X}.l
        bne.b   .reload_row_idx
        addq.w  #2, d2
    .reload_row_idx:
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['reload']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 6):08X}, d0
        bsr.w   .write_row

        /* Row +7: GUN RELOAD underline */
        move.w  0x{RAM_OPT_RELOAD_MODE:08X}.l, d2
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['reload_ul']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 7):08X}, d0
        bsr.w   .write_row

        /* Row +8: EARN LIVES (index = (cursor == 3 ? 2 : 0) + opt_earn_lives) */
        move.w  0x{RAM_OPT_EARN_LIVES:08X}.l, d2
        cmpi.w  #3, 0x{RAM_MENU_CURSOR:08X}.l
        bne.b   .lives_row_idx
        addq.w  #2, d2
    .lives_row_idx:
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['lives']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 8):08X}, d0
        bsr.w   .write_row

        /* Row +9: EARN LIVES underline */
        move.w  0x{RAM_OPT_EARN_LIVES:08X}.l, d2
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['lives_ul']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 9):08X}, d0
        bsr.w   .write_row

        /* Row +10: LEVEL (index = (cursor == 4 ? 22 : 0) + opt_start_level) */
        move.w  0x{RAM_OPT_START_LEVEL:08X}.l, d2
        cmpi.w  #4, 0x{RAM_MENU_CURSOR:08X}.l
        bne.b   .level_row_idx
        addi.w  #{NUM_LEVEL_CHOICES}, d2
    .level_row_idx:
        mulu.w  #{row_stride}, d2
        lea.l   0x{tbl_addrs['level']:08X}.l, a0
        adda.w  d2, a0
        move.l  #0x{row_cmd(BOX_TOP_ROW + 10):08X}, d0
        bsr.w   .write_row

        /* Row +11: LEVEL underline (width 2 for 1D..9F, width 3 for 10D..11F) */
        lea.l   0x{tbl_addrs['level_ul']:08X}.l, a0
        cmpi.w  #18, 0x{RAM_OPT_START_LEVEL:08X}.l
        blt.b   .level_ul_go
        adda.w  #{row_stride}, a0
    .level_ul_go:
        move.l  #0x{row_cmd(BOX_TOP_ROW + 11):08X}, d0
        bsr.w   .write_row
        rts
    """)

    rom.patch_jsr(
        0x0337E4,
        overlay_cave,
        expected=bytes.fromhex("363C00807800"),
    )

    # 4. Level-select launch hook at $032EFE (replaces `clr.w $ff0082.l` right after
    #    shared game state init and right before driving setup at $032F04).
    launch_cave = rom.alloc_asm(f"""
        /* Replaced vanilla instruction at $032EFE */
        clr.w   0x00FF0082.l

        move.w  0x{RAM_OPT_START_LEVEL:08X}.l, d0
        beq.w   .default_1d

        /* stage_idx (0..10) in d1, is_onfoot (0/1) in d0 */
        move.w  d0, d1
        lsr.w   #1, d1
        andi.w  #1, d0

        /* Set 0-indexed stage ($FF2512), 1-indexed mission ($FF1734), and
           suspect briefing pointer ($FF17AC = $032652 + stage_idx * 4) */
        move.w  d1, 0x00FF2512.l
        move.w  d1, d2
        addq.w  #1, d2
        move.w  d2, 0x00FF1734.l

        moveq   #0, d2
        move.w  d1, d2
        lsl.l   #2, d2
        addi.l  #0x00032652, d2
        move.l  d2, 0x00FF17AC.l

        /* Grant stage-appropriate VMAX driving upgrades for Stage 3+ and align $FF17A2
           (vanilla increments $FF17A2 at $027B24 during driving arrival, so 1F/2D/3F/4D/
            5F/6D/7F/8D have $FF17A2 = 1 and 2F/4F/6F/8F have $FF17A2 = 2). */
        cmpi.w  #2, d1
        blt.b   .upg_rem
        ori.w   #4, 0x00FF1670.l        /* Stage 3+: Dual Stage Turbo */
        move.w  #1, 0x00FF17A4.l
        cmpi.w  #4, d1
        blt.b   .upg_rem
        move.w  #1, 0x00FF1684.l        /* Stage 5+: Hydraulic Wheel Rams */
        move.w  #2, 0x00FF17A4.l
        cmpi.w  #6, d1
        blt.b   .upg_rem
        move.w  #1, 0x00FF162E.l        /* Stage 7+: Rapid Fire 20mm Cannon */
        move.w  #3, 0x00FF17A4.l
        cmpi.w  #8, d1
        blt.b   .upg_rem
        move.w  #5, 0x00FF1760.l        /* Stage 9+: Five Nuke'Em Explosives */
        move.w  #4, 0x00FF17A4.l
        bra.b   .upg_done
    .upg_rem:
        move.w  d1, d2
        andi.w  #1, d2
        add.w   d0, d2                  /* +1 if starting on-foot (driving arrival already done) */
        move.w  d2, 0x00FF17A2.l        /* keep next upgrade schedule aligned */
    .upg_done:

        /* #D -> return to $032F04 (driving stage setup) */
        tst.w   d0
        beq.b   .default_1d

        /* #F -> discard $032F04 return address and jump straight to $0332DA (on-foot) */
        addq.l  #4, sp
        jmp     0x000332DA.l

    .default_1d:
        rts
    """)

    rom.patch_jsr(
        0x032EFE,
        launch_cave,
        expected=bytes.fromhex("427900FF0082"),
    )
