"""
patches/pause_minimap.py — On-Foot Pause Mini-Map (Neon Cyber-Blueprint + Fog-of-War).

Displays a clean, frameless neon cyber-blueprint floorplan across the top
320x120 playfield viewport whenever the player pauses during an on-foot stage
(Start button at $033450), leaving the Wrist HUD (rows 15..27) intact and
restoring the playfield & CRAM with zero redraw lag or corruption on unpause.

Visual style (temporary Palette 1 loaded during pause, restored from $FF20AA on unpause;
Wrist HUD uses Palette 0 and suspect portrait uses Palette 3, so both stay 100% untouched):
  - Pure black void ($000), no border frame, no header title, no bottom legend
  - Deep midnight-navy room interiors ($400)
  - Crisp 1px electric violet-blue ceilings, floors, and dividing walls ($C24)
  - Open floor holes, wide chasms, half-open drops, and open ledges (navy flows
    seamlessly through open pits; walls are ONLY drawn where real solid walls exist)
  - Solid bright emerald-green vertical bar for the EXIT / ENTRY door ($0C0)
  - Solid warm golden-yellow vertical bars for elevator stops ($4CE, with
    centered shafts connecting distant floors across empty void)
  - Blinking neon-pink diamond marker for Technocop's position ($C6E)
  - Automatic scale: <= 6 floors (Stages 1-4, 6-7, 10) render at tall 16px/floor;
    7..12 floors (Stages 5, 8-9, 11) render at compact 8px/floor so the entire
    building always fits at once with zero scrolling.
  - Fog-of-War (FOG_OF_WAR = True by default; flip to False for always-visible
    blueprints): tracks visited cells in a 130-byte bitfield at $FF1900..$FF1981,
    stopping sightlines at solid walls so rooms behind walls stay hidden until reached.
  - Preserves the stock pause cheat-code listener ($03341E) and keeps Z80
    audio ($025072) running smoothly while paused.

Hardware / VDP architecture:
  - Dynamic sprite cache spans VRAM $4AA0..$BFFF and is reset/refilled on
    demand every gameplay tick ($033536/$0007A8). During pause, SAT[0] link=0
    hides gameplay sprites, freeing $7000..$BFFF completely:
      * $7000..$ADBF (494 tiles, $380..$56D): live-composed 38x13 neon
        blueprint canvas (Palette 1, streamed directly to VDP on pause entry).
      * $B000..$B03F (2 tiles, $580..$581): solid black void tile + neon-pink
        diamond player marker sprite (Palette 1).
  - Uses VDP Reg 18 ($8F -> $80 -> $8F) to overlay Window Plane rows 0..14
    while preserving HScroll ($F000..$F003), Palette 1 CRAM ($FF20AA), and
    leaving Plane A/B and the Palette 0 Wrist HUD untouched.

Cross-references: docs/MEMORY_MAP.md ($000402, $000638, $001652, $025072,
$02AA10, $02AC94, $02AE00, $02BD1C, $02DDF4, $02FE30, $033428, $033450,
$0336C0, $FF0000, $FF0032, $FF008E, $FF161A, $FF1764, $FF1842, $FF208A,
$FF2558, $FF255C, $FF256A, $FF25AC, $FF25B6, $FF2794, $FF405A).
"""

import struct

from tools.rom_lib import RomImage

NAME = "Pause Mini-Map (Neon Cyber-Blueprint + Fog-of-War)"
DESCRIPTION = (
    "Displays a frameless neon cyber-blueprint floorplan mini-map with fog-of-war, "
    "navy rooms, violet-blue walls, floor holes, gold elevator bars, green exit/entry "
    "door, and blinking neon-pink player diamond when paused on-foot."
)

# ---------------------------------------------------------------------------
# Tunable constants
# ---------------------------------------------------------------------------
FOG_OF_WAR = True               # True = reveal as you explore; False = full blueprint always visible
FOG_REVEAL_RADIUS_COLS = 5      # Horizontal reveal radius in map columns (~160 px each way)

# ---------------------------------------------------------------------------
# VRAM & RAM layout (verified 100% safe during on-foot pause)
# ---------------------------------------------------------------------------
VRAM_CANVAS_BASE = 0x7000       # 38x13 = 494 live-composed tiles ($7000..$ADBF, tile $380..$56D)
VRAM_CANVAS_IDX = VRAM_CANVAS_BASE // 32    # 0x0380

VRAM_HUD_BASE = 0xB000          # 2 static tiles: solid black void ($580) + pink diamond ($581)
VRAM_HUD_IDX = VRAM_HUD_BASE // 32          # 0x0580

VRAM_WINDOW_BASE = 0xF000       # Window Plane nametable (64x28, rows 0..14 hidden by Reg 18=$8F)
VRAM_SAT_BASE = 0xD000          # Sprite Attribute Table

# Scratch RAM inside driving-only buffer $FF1842..$FF2089 (0 references in
# on-foot code $02AA00..$03370C; completely unused during on-foot gameplay).
RAM_FOG_BITS = 0x00FF1900       # 13 tile-rows x 10 bytes (80 bits) = 130 bytes ($FF1900..$FF1981)
RAM_SAVED_HSCROLL = 0x00FF19FC  # 4 bytes: saved VRAM $F000..$F003 HScroll entry
RAM_SCAN_GRID = 0x00FF1A00      # 13 tile-rows x 80 bytes = 1,040 bytes ($FF1A00..$FF1E0F)
RAM_HALF_L = 0x00FF1E20         # 16 bytes: 8 scanline words for left 4px half-column
RAM_HALF_R = 0x00FF1E30         # 16 bytes: 8 scanline words for right 4px half-column
RAM_TALL_MODE = 0x00FF1E40      # word: 1 = 16px tall floors (<=6 floors), 0 = 8px compact floors
RAM_Y_OFF = 0x00FF1E42          # word: vertical tile-row offset (0..6) for centering
RAM_N_TROWS = 0x00FF1E44        # word: active building floor rows (1..13)
RAM_VIS_ROWS = 0x00FF1E46       # word: rendered tile rows (n_trows * 2 if tall else n_trows)
RAM_PLAYER_COL = 0x00FF1E48     # word: Technocop map col (0..79)
RAM_PLAYER_SY = 0x00FF1E4A      # word: Technocop marker SAT Y
RAM_HUD_LINK = 0x00FF1E4C       # word: SAT[0] size/link word (0x0001 if Wrist HUD sprites kept, else 0x0000)
RAM_HUD_COUNT = 0x00FF1E4E      # word: count of preserved Wrist HUD SAT entries in RAM_HUD_SAT_BUF
RAM_HUD_SAT_BUF = 0x00FF1E50    # 32 x 8 = 256 bytes ($FF1E50..$FF1F4F): preserved Wrist HUD SAT entries
RAM_UNPAUSE_PENDING = 0x00FF1F50  # word: 1 = holding solid-black cover until $03039A SAT DMA completes
HUD_SAT_MAX_KEEP = 32           # Cap kept Wrist HUD sprites (normal on-foot HUD uses ~5)
HUD_SAT_MIN_Y = 248             # SAT Y >= 248 (screen Y >= 120 = Wrist HUD rows 15..27)
HUD_SAT_MIN_TILE = 0x0600       # Tile >= $600 (VRAM >= $C000, strictly outside $7000..$BFFF map VRAM)

# Cell feature bitmask in RAM_SCAN_GRID:
BIT_ROOM = 0x01                 # Inside room (walkable, wall, door, elev stop, or floor hole)
BIT_FLOOR = 0x02                # Solid floor on bottom edge (0 inside room => HOLE IN FLOOR!)
BIT_WALL = 0x04                 # Vertical solid wall (left/right edge or interior divider)
BIT_ELEV_STOP = 0x08            # Elevator doorway stops on this floor (2=top, 3=bot, 4=mid)
BIT_ELEV_SHAFT = 0x10           # Elevator shaft passes through (draws shaft across empty void)
BIT_DOOR = 0x20                 # Building exit/entry door

# Custom Palette 1 (Genesis 0BGR) loaded into CRAM $20..$2F during pause and
# restored from $FF20AA (`cram_palette_staging + $20`) on unpause:
# (Wrist HUD uses Palette 0; suspect portrait uses Palette 3; Palette 1 is playfield-only.)
#   idx 0 = $000 (transparent)
#   idx 1 = $000 (pure black void / fog)
#   idx 2 = $400 (deep midnight-navy room interior, #000053)
#   idx 3 = $C24 (electric royal-violet-blue walls/floors/ceilings, #4828E0)
#   idx 4 = $0C0 (vivid emerald-green EXIT/ENTRY doorway bar)
#   idx 5 = $4CE (warm golden-yellow elevator bar, #F7D054)
#   idx 6 = $C6E (vibrant neon-pink Technocop diamond marker)
#   idx 7 = $EAE (bright neon-pink diamond center highlight)
MAP_PALETTE_1 = (0x0000, 0x0000, 0x0400, 0x0C24, 0x00C0, 0x04CE, 0x0C6E, 0x0EAE)


def _vdp_vram_write_cmd(vram_addr: int) -> int:
    return ((0x4000 | (vram_addr & 0x3FFF)) << 16) | ((vram_addr >> 14) & 0x0003)


def _vdp_vram_read_cmd(vram_addr: int) -> int:
    return ((vram_addr & 0x3FFF) << 16) | ((vram_addr >> 14) & 0x0003)


def _pack_4bpp_tile(rows: list[list[int]]) -> bytes:
    assert len(rows) == 8
    out = bytearray()
    for row in rows:
        assert len(row) == 8
        for x in range(0, 8, 2):
            out.append(((row[x] & 0xF) << 4) | (row[x + 1] & 0xF))
    return bytes(out)


def _build_static_tiles() -> bytes:
    """
    Build the 2 static Palette 1 tiles for VRAM $B000:
      Tile 0 ($580): solid black void (idx 1 = $000) for outer margin rows/cols
      Tile 1 ($581): crisp 7x7 neon-pink diamond sprite (idx 6 = $C6E)
    """
    black_tile = _pack_4bpp_tile([[1] * 8 for _ in range(8)])

    # Crisp 7x7 neon-pink diamond (matches mockup)
    # fmt: off
    diamond_px = [
        [0, 0, 0, 6, 0, 0, 0, 0],
        [0, 0, 6, 6, 6, 0, 0, 0],
        [0, 6, 6, 6, 6, 6, 0, 0],
        [6, 6, 6, 6, 6, 6, 6, 0],
        [0, 6, 6, 6, 6, 6, 0, 0],
        [0, 0, 6, 6, 6, 0, 0, 0],
        [0, 0, 0, 6, 0, 0, 0, 0],
        [0, 0, 0, 0, 0, 0, 0, 0],
    ]
    # fmt: on
    marker_tile = _pack_4bpp_tile(diamond_px)
    return black_tile + marker_tile


def apply(rom: RomImage) -> None:
    static_tiles = _build_static_tiles()
    static_tiles_addr = rom.alloc(len(static_tiles), align=2)
    rom.write_bytes(static_tiles_addr, static_tiles)
    static_longs_m1 = (len(static_tiles) // 4) - 1

    pal1_bytes = b"".join(struct.pack(">H", c) for c in MAP_PALETTE_1)
    pal1_addr = rom.alloc(len(pal1_bytes), align=2)
    rom.write_bytes(pal1_addr, pal1_bytes)

    # High-priority + Palette 1 ($A000) nametable bases
    nt_black = 0xA000 | VRAM_HUD_IDX                # $A580: solid black margin tile
    nt_marker = 0xA000 | (VRAM_HUD_IDX + 1)         # $A581: neon-pink diamond sprite
    nt_canvas_base = 0xA000 | VRAM_CANVAS_IDX       # $A380..$A56D: 38x13 canvas tiles
    fog_flag = 1 if FOG_OF_WAR else 0

    # -----------------------------------------------------------------------
    # 1. Shared helpers: player position, Fog-of-War reveal, Fog-of-War clear
    # -----------------------------------------------------------------------
    calc_player_pos_addr = rom.alloc_asm("""
        /* Compute Technocop's (player_col, player_tr, feet_row) matching $02FEF4..$02FF2E.
         * Out: d0.w = player_col (0..79), d1.w = player_tr (0..12), d2.w = feet_row
         * Clobbers: d0-d3
         */
        move.l  0x00FF2558.l, d0
        sub.l   #0x00FF405A, d0
        bge.s   .pos_nonneg
        moveq   #0, d0
    .pos_nonneg:
        add.l   #0x00000280, d0         /* +4 rows -> feet row */
        divu.w  #0x00A0, d0             /* d0.w = feet_row, high word = cam col_byte_off */
        move.w  d0, d1                  /* d1 = feet_row */
        swap    d0
        lsr.w   #1, d0                  /* d0 = camera_col (0..79) */
        move.w  0x00FF1764.l, d2        /* player_x */
        move.w  0x00FF255C.l, d3        /* half_metatile */
        add.w   d3, d3
        sub.w   0x00FF256A.l, d3        /* - fine_scroll */
        add.w   d3, d2
        add.w   #0x001B, d2             /* +$10+$0A+$01 */
        asr.w   #5, d2                  /* / 32 -> col delta */
        add.w   d2, d0                  /* d0 = player_col */
        tst.w   d0
        bge.s   .col_min_ok
        moveq   #0, d0
    .col_min_ok:
        cmp.w   #79, d0
        ble.s   .col_max_ok
        moveq   #79, d0
    .col_max_ok:
        move.w  d1, d2                  /* d2 = raw feet_row for wall-stopped fog sightline */
        subq.w  #4, d1
        bge.s   .tr_min_ok
        moveq   #0, d1
    .tr_min_ok:
        lsr.w   #2, d1                  /* tile_row = (feet_row - 4) >> 2 (exact on all 11 stages!) */
        cmp.w   #12, d1
        ble.s   .tr_max_ok
        moveq   #12, d1
    .tr_max_ok:
        rts
    """)

    fog_reveal_addr = rom.alloc_asm(f"""
        /* Mark visited cells in RAM_FOG_BITS on tile_row d1 within ±R cols of d0,
         * stopping left/right sightlines after marking the first solid wall (obj==2)
         * on feet_row d2 so rooms behind solid walls stay hidden until visited.
         * In: d0.w = col (0..79), d1.w = tr (0..12), d2.w = feet_row. Preserves all regs.
         */
        movem.l d0-d7/a0-a1, -(a7)
        mulu.w  #10, d1
        lea     0x{RAM_FOG_BITS:08X}.l, a0
        adda.w  d1, a0

        /* Always mark current column visited */
        move.w  d0, d4
        lsr.w   #3, d4
        move.w  d0, d5
        and.w   #7, d5
        bset    d5, (a0, d4.w)

        /* Compute a1 = &$FF405A[feet_row * $A0] if 0 <= feet_row < total_rows, else NULL */
        suba.l  a1, a1
        moveq   #0, d6
        move.w  0x00FF008E.l, d6
        divu.w  #0x00A0, d6
        tst.w   d2
        blt.s   .obj_row_done
        cmp.w   d6, d2
        bge.s   .obj_row_done
        move.w  d2, d6
        mulu.w  #0x00A0, d6
        lea     0x00FF405A.l, a1
        adda.l  d6, a1
    .obj_row_done:

        /* Scan right: col + 1 .. min(79, col + R), stopping after first obj==2 wall */
        move.w  d0, d3
        moveq   #{FOG_REVEAL_RADIUS_COLS - 1}, d7
    .rev_right:
        addq.w  #1, d3
        cmp.w   #79, d3
        bgt.s   .rev_right_done
        move.w  d3, d4
        lsr.w   #3, d4
        move.w  d3, d5
        and.w   #7, d5
        bset    d5, (a0, d4.w)
        move.l  a1, d4
        beq.s   .rev_right_next
        move.w  d3, d4
        add.w   d4, d4
        move.w  (a1, d4.w), d4
        lsr.w   #8, d4
        lsr.w   #1, d4
        cmp.w   #2, d4
        beq.s   .rev_right_done
    .rev_right_next:
        dbra    d7, .rev_right
    .rev_right_done:

        /* Scan left: col - 1 .. max(0, col - R), stopping after first obj==2 wall */
        move.w  d0, d3
        moveq   #{FOG_REVEAL_RADIUS_COLS - 1}, d7
    .rev_left:
        subq.w  #1, d3
        blt.s   .rev_left_done
        move.w  d3, d4
        lsr.w   #3, d4
        move.w  d3, d5
        and.w   #7, d5
        bset    d5, (a0, d4.w)
        move.l  a1, d4
        beq.s   .rev_left_next
        move.w  d3, d4
        add.w   d4, d4
        move.w  (a1, d4.w), d4
        lsr.w   #8, d4
        lsr.w   #1, d4
        cmp.w   #2, d4
        beq.s   .rev_left_done
    .rev_left_next:
        dbra    d7, .rev_left
    .rev_left_done:

        movem.l (a7)+, d0-d7/a0-a1
        rts
    """)

    fog_clear_addr = rom.alloc_asm(f"""
        movem.l d0/a0, -(a7)
        lea     0x{RAM_FOG_BITS:08X}.l, a0
        moveq   #32, d0                 /* 33 longs = 132 bytes */
    .clr_loop:
        clr.l   (a0)+
        dbra    d0, .clr_loop
        movem.l (a7)+, d0/a0
        rts
    """)

    # -----------------------------------------------------------------------
    # 2. Neon blueprint half-column composer (writes 8 words for 4x8 px half-tile)
    # -----------------------------------------------------------------------
    # Palette 1 indices: 1=black void, 2=navy room, 3=violet-blue line,
    #                    4=emerald green door, 5=gold elevator
    # In:
    #   d0.w = map col c (2..77)
    #   d1.w = building floor row tr (0..12)
    #   d2.w = half_mode: 0=compact 8px, 1=tall-top (dy 0..7), 2=tall-bot (dy 8..15)
    #   d3.w = check_fog (1=apply FOG_OF_WAR bitfield, 0=always visible)
    #   a4   = dest ptr for 8 words (RAM_HALF_L or RAM_HALF_R)
    # Preserves all registers.
    compose_half_addr = rom.alloc_asm(f"""
        movem.l d0-d7/a0-a4, -(a7)

        /* 1. Fog-of-War check (if d3 != 0) */
        tst.w   d3
        beq.s   .vis_ok
        move.w  d1, d4
        mulu.w  #10, d4
        lea     0x{RAM_FOG_BITS:08X}.l, a0
        adda.w  d4, a0
        move.w  d0, d4
        lsr.w   #3, d4
        move.w  d0, d5
        and.w   #7, d5
        btst    d5, (a0, d4.w)
        bne.s   .vis_ok
        /* Unexplored fog -> pure black ($1111) */
        move.w  #0x1111, d6
        bra.w   .fill_solid

    .vis_ok:
        /* a0 = &grid[tr * 80 + c] */
        move.w  d1, d4
        mulu.w  #80, d4
        add.w   d0, d4
        lea     0x{RAM_SCAN_GRID:08X}.l, a0
        adda.w  d4, a0

        moveq   #0, d4
        move.b  (a0), d4                /* d4 = cell bitmask */

        /* 2. Outside room? Check elevator shaft through void vs pure black void */
        btst    #0, d4                  /* BIT_ROOM */
        bne.s   .is_room
        btst    #4, d4                  /* BIT_ELEV_SHAFT */
        beq.s   .is_void
        move.w  #0x1551, d6             /* centered 2px gold shaft through black void */
        bra.w   .fill_solid
    .is_void:
        move.w  #0x1111, d6             /* pure black exterior void */
        bra.w   .fill_solid

    .is_room:
        /* Read above cell (d7 = grid[(tr-1)*80 + c] if tr > 0 and above is revealed in fog) */
        moveq   #0, d7                  /* above = 0 if tr == 0 */
        tst.w   d1
        beq.s   .above_ready
        move.b  -80(a0), d7             /* grid[(tr-1)*80 + c] */
        tst.w   d3                      /* check_fog? */
        beq.s   .above_ready
        /* If above cell is still hidden in Fog-of-War, treat above as void so this
         * explored floor still draws its crisp 1px top ceiling line against black fog! */
        move.w  d1, d5
        subq.w  #1, d5
        mulu.w  #10, d5
        lea     0x{RAM_FOG_BITS:08X}.l, a1
        adda.w  d5, a1
        move.w  d0, d5
        lsr.w   #3, d5
        move.w  d0, d6
        and.w   #7, d6
        btst    d6, (a1, d5.w)
        bne.s   .above_ready
        moveq   #0, d7
    .above_ready:

        /* Read horizontal neighbor room bits (left_c in d5, right_c in d6) */
        moveq   #0, d5
        move.b  -1(a0), d5              /* left_c */
        moveq   #0, d6
        move.b  1(a0), d6               /* right_c */

        /* Determine body_w (d3) for deep navy room interior + optional 1px violet-blue wall.
         * ONLY draw vertical walls when BIT_WALL is set (never fake outer walls on open pits/ledges!).
         */
        move.w  #0x2222, d3             /* default: deep midnight-navy room fill */
        btst    #2, d4                  /* BIT_WALL */
        beq.s   .body_ready
        /* Solid wall cell: outer-left ($3222), outer-right ($2223), or interior ($2322) */
        btst    #0, d5                  /* left_c has BIT_ROOM? */
        beq.s   .wall_left
        btst    #0, d6                  /* right_c has BIT_ROOM? */
        beq.s   .wall_right
        move.w  #0x2322, d3             /* 1px electric violet-blue interior dividing wall */
        bra.s   .body_ready
    .wall_right:
        move.w  #0x2223, d3             /* 1px violet-blue right outer wall */
        bra.s   .body_ready
    .wall_left:
        move.w  #0x3222, d3             /* 1px violet-blue left outer wall */

    .body_ready:
        /* Fill all 8 scanline words out[0..7] with body_w (d3) */
        movea.l a4, a1
        moveq   #7, d0
    .fill_body:
        move.w  d3, (a1)+
        dbra    d0, .fill_body

        /* Overlay solid vertical bar if BIT_DOOR (green $4444) or BIT_ELEV_STOP (gold $5555) */
        btst    #5, d4                  /* BIT_DOOR */
        beq.s   .chk_elev_stop
        move.w  #0x4444, d6             /* vivid emerald-green EXIT/ENTRY doorway bar */
        bra.s   .draw_bar
    .chk_elev_stop:
        btst    #3, d4                  /* BIT_ELEV_STOP */
        beq.s   .bar_done
        move.w  #0x5555, d6             /* warm golden-yellow elevator bar */

    .draw_bar:
        /* Apply solid vertical bar inside the floor according to half_mode (d2):
         *   0 (compact 8px): out[1..6]
         *   1 (tall top):    out[2..7]
         *   2 (tall bot):    out[0..6]
         */
        cmp.w   #1, d2
        beq.s   .bar_tall_top
        cmp.w   #2, d2
        beq.s   .bar_tall_bot
        /* Compact 8px: out[1..6] */
        lea     2(a4), a1
        moveq   #5, d0
    .bar_cmp_loop:
        move.w  d6, (a1)+
        dbra    d0, .bar_cmp_loop
        bra.s   .bar_done
    .bar_tall_top:
        /* Tall top: out[2..7] */
        lea     4(a4), a1
        moveq   #5, d0
    .bar_top_loop:
        move.w  d6, (a1)+
        dbra    d0, .bar_top_loop
        bra.s   .bar_done
    .bar_tall_bot:
        /* Tall bot: out[0..6] */
        movea.l a4, a1
        moveq   #6, d0
    .bar_bot_loop:
        move.w  d6, (a1)+
        dbra    d0, .bar_bot_loop

    .bar_done:
        /* Ceiling line (out[0] = $3333): if half_mode != 2 AND above has no BIT_ROOM */
        cmp.w   #2, d2
        beq.s   .ceil_done
        btst    #0, d7                  /* above & BIT_ROOM */
        bne.s   .ceil_done
        move.w  #0x3333, (a4)
    .ceil_done:

        /* Floor line (out[7] = $3333): if half_mode != 1 AND cell has BIT_FLOOR */
        cmp.w   #1, d2
        beq.s   .done
        btst    #1, d4                  /* BIT_FLOOR (0 => OPEN HOLE IN FLOOR!) */
        beq.s   .done
        move.w  #0x3333, 14(a4)
        bra.s   .done

    .fill_solid:
        movea.l a4, a1
        moveq   #7, d0
    .solid_loop:
        move.w  d6, (a1)+
        dbra    d0, .solid_loop

    .done:
        movem.l (a7)+, d0-d7/a0-a4
        rts
    """)

    # -----------------------------------------------------------------------
    # 3. Clear Fog-of-War & unpause state on building entry ($02AC94) & stage init ($02AA16)
    # -----------------------------------------------------------------------
    clear_indoor_hook = rom.alloc_asm(f"""
        tst.w   0x{RAM_UNPAUSE_PENDING:08X}.l
        beq.s   .in_no_unp
        movem.l d0/a0, -(a7)
        move.w  #0x8F02, 0x00C00004.l
        move.l  #0xC0200000, 0x00C00004.l
        lea     0x00FF20AA.l, a0
        moveq   #7, d0
    .in_pal_loop:
        move.w  (a0)+, 0x00C00000.l
        dbra    d0, .in_pal_loop
        move.w  #0x928F, 0x00C00004.l
        clr.w   0x{RAM_UNPAUSE_PENDING:08X}.l
        movem.l (a7)+, d0/a0
    .in_no_unp:
        jsr     0x{fog_clear_addr:08X}.l
        clr.w   0x00FF0024.l
        rts
    """)
    rom.patch_jsr(
        0x02AC94,
        clear_indoor_hook,
        expected=bytes.fromhex("427900FF0024"),
    )

    clear_outdoor_hook = rom.alloc_asm(f"""
        clr.w   0x{RAM_UNPAUSE_PENDING:08X}.l
        jsr     0x{fog_clear_addr:08X}.l
        clr.w   0x00FF0026.l
        rts
    """)
    rom.patch_jsr(
        0x02AA16,
        clear_outdoor_hook,
        expected=bytes.fromhex("427900FF0026"),
    )

    # Also guard building exit ($02AAE8: clr.w $ff0026.l) in case unpause immediately triggers exit door
    clear_exit_hook = rom.alloc_asm(f"""
        tst.w   0x{RAM_UNPAUSE_PENDING:08X}.l
        beq.s   .ex_no_unp
        movem.l d0/a0, -(a7)
        move.w  #0x8F02, 0x00C00004.l
        move.l  #0xC0200000, 0x00C00004.l
        lea     0x00FF20AA.l, a0
        moveq   #7, d0
    .ex_pal_loop:
        move.w  (a0)+, 0x00C00000.l
        dbra    d0, .ex_pal_loop
        move.w  #0x928F, 0x00C00004.l
        clr.w   0x{RAM_UNPAUSE_PENDING:08X}.l
        movem.l (a7)+, d0/a0
    .ex_no_unp:
        clr.w   0x00FF0026.l
        rts
    """)
    rom.patch_jsr(
        0x02AAE8,
        clear_exit_hook,
        expected=bytes.fromhex("427900FF0026"),
    )

    # -----------------------------------------------------------------------
    # 4. Reveal Fog-of-War each 15 FPS tick ($0336C0: jsr $02DDF4)
    # -----------------------------------------------------------------------
    fog_tick_hook = rom.alloc_asm(f"""
        jsr     0x0002DDF4.l            /* stock onfoot_tick_counters */
        tst.w   0x00FF25AC.l            /* indoor building? */
        beq.s   .done
        movem.l d0-d3, -(a7)
        jsr     0x{calc_player_pos_addr:08X}.l
        jsr     0x{fog_reveal_addr:08X}.l
        movem.l (a7)+, d0-d3
    .done:
        rts
    """)
    rom.patch_jsr(
        0x0336C0,
        fog_tick_hook,
        expected=bytes.fromhex("4EB90002DDF4"),
    )

    # -----------------------------------------------------------------------
    # 5. Main Pause Mini-Map Routine (replaces $033450..$0334D7)
    # -----------------------------------------------------------------------
    vdp_hud_cmd = _vdp_vram_write_cmd(VRAM_HUD_BASE)
    vdp_canvas_cmd = _vdp_vram_write_cmd(VRAM_CANVAS_BASE)
    vdp_win_read_cmd = _vdp_vram_read_cmd(VRAM_WINDOW_BASE)
    vdp_win_write_cmd = _vdp_vram_write_cmd(VRAM_WINDOW_BASE)
    vdp_win_row0_c2_cmd = _vdp_vram_write_cmd(VRAM_WINDOW_BASE + 4)
    vdp_sat_write_cmd = _vdp_vram_write_cmd(VRAM_SAT_BASE)
    vdp_sat1_write_cmd = _vdp_vram_write_cmd(VRAM_SAT_BASE + 8)

    pause_cave = rom.alloc_asm(f"""
    pause_minimap_entry:
        movem.l d0-d7/a0-a6, -(a7)

        /* Dismiss any active on-foot hint overlay so its VRAM isn't stale */
        clr.w   0x00FF0032.l
        clr.w   0x{RAM_UNPAUSE_PENDING:08X}.l

        /* Save 4-byte HScroll at VRAM $F000..$F003 (read-only; do NOT overwrite yet!) */
        move.w  #0x8F02, 0x00C00004.l
        move.l  #0x{vdp_win_read_cmd:08X}, 0x00C00004.l
        move.l  0x00C00000.l, 0x{RAM_SAVED_HSCROLL:08X}.l

        /* Stage 1 (pre-VBlank, 100% invisible while Reg 18=$8F):
         * Fill Window Plane rows 0..14 with solid black ($A580), SKIPPING $F000..$F003
         * so live Plane A/B HScroll never jumps before Reg 18 switches to $80!
         */
        lea     0x00C00000.l, a5
        lea     0x00C00004.l, a6
        move.w  #0x{nt_black:04X}, d4
        move.l  #0x{vdp_win_row0_c2_cmd:08X}, (a6)
        moveq   #37, d1                 /* row 0, cols 2..39 */
    .clr_row0_tail:
        move.w  d4, (a5)
        dbra    d1, .clr_row0_tail

        moveq   #1, d2                  /* rows 1..14, cols 0..39 -> all solid black */
    .clr_win_row:
        move.w  d2, d0
        lsl.w   #7, d0
        or.w    #0x7000, d0
        swap    d0
        move.w  #0x0003, d0
        move.l  d0, (a6)
        moveq   #39, d1
    .clr_win_col:
        move.w  d4, (a5)
        dbra    d1, .clr_win_col
        addq.w  #1, d2
        cmp.w   #15, d2
        blt.s   .clr_win_row

        /* Stage preserved Wrist HUD hardware sprites (Y >= 248, tile >= $600)
         * from $FF031E (sat_buffer_b) into RAM_HUD_SAT_BUF (pure RAM, zero VDP writes).
         */
        lea     0x00FF031E.l, a2        /* sat_buffer_b base */
        lea     0x{RAM_HUD_SAT_BUF:08X}.l, a1
        moveq   #0, d0                  /* cur SAT index */
        moveq   #0, d3                  /* kept HUD sprite count */
        moveq   #79, d4                 /* loop safety cap (80 SAT entries max) */
    .hud_scan_loop:
        move.w  d0, d1
        lsl.w   #3, d1
        lea     (a2, d1.w), a0          /* a0 = &sat_buffer_b[cur] */
        move.w  (a0), d1
        andi.w  #0x03FF, d1
        cmpi.w  #{HUD_SAT_MIN_Y}, d1
        blt.s   .hud_scan_next
        move.w  4(a0), d2
        andi.w  #0x07FF, d2
        cmpi.w  #{HUD_SAT_MIN_TILE}, d2
        blt.s   .hud_scan_next
        /* Copy 8-byte HUD sprite and chain link to next SAT slot (count + 2) */
        move.w  (a0), (a1)+
        move.w  2(a0), d1
        andi.w  #0x0F00, d1
        move.w  d3, d2
        addq.w  #2, d2
        or.w    d2, d1
        move.w  d1, (a1)+
        move.l  4(a0), (a1)+
        addq.w  #1, d3
        cmpi.w  #{HUD_SAT_MAX_KEEP}, d3
        bge.s   .hud_scan_done
    .hud_scan_next:
        moveq   #0, d0
        move.b  3(a0), d0               /* next link index (0..79) */
        andi.w  #0x007F, d0
        beq.s   .hud_scan_done
        cmpi.w  #80, d0
        bge.s   .hud_scan_done
        dbra    d4, .hud_scan_loop
    .hud_scan_done:
        move.w  d3, 0x{RAM_HUD_COUNT:08X}.l
        tst.w   d3
        beq.s   .no_hud_sprites
        clr.b   -5(a1)                  /* terminate last kept HUD sprite with link = 0 */
        move.w  #0x0001, 0x{RAM_HUD_LINK:08X}.l
        bra.s   .hud_staged
    .no_hud_sprites:
        clr.w   0x{RAM_HUD_LINK:08X}.l
    .hud_staged:

        /* Always compute & reveal Technocop's current position before scanning */
        jsr     0x{calc_player_pos_addr:08X}.l
        move.w  d0, 0x{RAM_PLAYER_COL:08X}.l
        move.w  d1, d7                  /* d7 = player_tr (0..12) */
        tst.w   0x00FF25AC.l
        beq.s   .skip_reveal_in
        jsr     0x{fog_reveal_addr:08X}.l
    .skip_reveal_in:

        /* Clear 13x80 architectural bitmask grid at RAM_SCAN_GRID (1040B = 260 longs) */
        lea     0x{RAM_SCAN_GRID:08X}.l, a0
        move.w  #259, d0
    .clr_grid:
        clr.l   (a0)+
        dbra    d0, .clr_grid

        /* Branch: indoor building ($FF25AC != 0) vs outdoor street (== 0) */
        tst.w   0x00FF25AC.l
        beq.w   .setup_outdoor

    /* ===================== INDOOR BUILDING SCAN ===================== */
    .setup_indoor:
        /* Compute total_rows = min($FF008E / $A0, 54) */
        moveq   #0, d4
        move.w  0x00FF008E.l, d4
        divu.w  #0x00A0, d4
        cmp.w   #54, d4
        ble.s   .rows_ok
        moveq   #54, d4
    .rows_ok:
        moveq   #0, d5                  /* d5 = max_tr seen across real floor rows */

        /* Pass 1: Scan real floor rows r = 4 .. total_rows - 1, cols c = 2 .. 77.
         * A row is a real floor row iff it contains >= 3 contiguous tiles in {{1,2,3,$62}}
         * (accepts 100% of playable floor rows across all 11 stages, rejects elevator
         * doorway rows [max 2 contiguous 1s], elevator stop rows, and unreachable r01,
         * and preserves isolated outer walls next to open pits!).
         */
        moveq   #4, d2
    .scan_row_loop:
        cmp.w   d4, d2
        bge.w   .scan_rows_done
        move.w  d2, d0
        mulu.w  #0x00A0, d0
        lea     0x00FF405A.l, a0
        adda.l  d0, a0
        addq.l  #4, a0                  /* col 2 */

        /* Row filter: check for >= 3 contiguous tiles in {{1, 2, 3, $62}} */
        movea.l a0, a2
        moveq   #0, d6                  /* consecutive count */
        moveq   #75, d3                 /* cols 2..77 */
    .chk_floor_row:
        move.w  (a2)+, d0
        lsr.w   #8, d0
        lsr.w   #1, d0
        cmp.w   #0x0062, d0
        beq.s   .cfr_hit
        cmp.w   #1, d0
        blt.s   .cfr_reset
        cmp.w   #3, d0
        ble.s   .cfr_hit
    .cfr_reset:
        moveq   #0, d6
        dbra    d3, .chk_floor_row
        bra.w   .scan_next_row          /* not a floor row (elevator stop/doorway/empty) */
    .cfr_hit:
        addq.w  #1, d6
        cmp.w   #3, d6
        bge.s   .is_real_floor_row
        dbra    d3, .chk_floor_row
        bra.w   .scan_next_row

    .is_real_floor_row:
        /* tr = min((r - 4) >> 2, 12) -> exact 0-indexed floors on all 11 stages! */
        move.w  d2, d0
        subq.w  #4, d0
        lsr.w   #2, d0
        cmp.w   #12, d0
        ble.s   .scan_tr_ok
        moveq   #12, d0
    .scan_tr_ok:
        cmp.w   d5, d0
        ble.s   .max_tr_ok
        move.w  d0, d5
    .max_tr_ok:
        mulu.w  #80, d0
        lea     0x{RAM_SCAN_GRID:08X}.l, a1
        adda.w  d0, a1
        addq.l  #2, a1

        moveq   #75, d3                 /* 76 cols: c = 2..77 */
    .scan_col_loop:
        move.w  (a0), d0
        lsr.w   #8, d0
        lsr.w   #1, d0                  /* obj >> 9 */
        cmp.w   #0x0062, d0
        beq.s   .mark_door
        cmp.w   #1, d0
        blt.s   .scan_next_col
        cmp.w   #3, d0
        bgt.s   .scan_next_col
        cmp.w   #2, d0
        beq.s   .mark_wall
        ori.b   #0x{BIT_ROOM | BIT_FLOOR:02X}, (a1)
        bra.s   .scan_next_col
    .mark_wall:
        /* Solid wall: attach BIT_FLOOR only if horizontally adjacent to floor/wall/door,
         * so isolated outer walls along open shafts don't sprout a 4px floor stub. */
        ori.b   #0x{BIT_ROOM | BIT_WALL:02X}, (a1)
        move.w  -2(a0), d1
        lsr.w   #8, d1
        lsr.w   #1, d1
        cmp.w   #0x0062, d1
        beq.s   .wall_has_floor
        cmp.w   #1, d1
        blt.s   .chk_wall_rnb
        cmp.w   #3, d1
        ble.s   .wall_has_floor
    .chk_wall_rnb:
        move.w  2(a0), d1
        lsr.w   #8, d1
        lsr.w   #1, d1
        cmp.w   #0x0062, d1
        beq.s   .wall_has_floor
        cmp.w   #1, d1
        blt.s   .scan_next_col
        cmp.w   #3, d1
        bgt.s   .scan_next_col
    .wall_has_floor:
        ori.b   #0x{BIT_FLOOR:02X}, (a1)
        bra.s   .scan_next_col
    .mark_door:
        ori.b   #0x{BIT_ROOM | BIT_FLOOR | BIT_DOOR:02X}, (a1)
    .scan_next_col:
        addq.l  #2, a0
        addq.l  #1, a1
        dbra    d3, .scan_col_loop

    .scan_next_row:
        addq.w  #1, d2
        bra.w   .scan_row_loop
    .scan_rows_done:

        /* Pass 1b: Always mark building exit door from $02AE00[$FF2512*2] (col 7)
         * exit_feet_r = spawn_row + 4 -> exit_tr = (exit_feet_r - 4) >> 2 = spawn_row >> 2.
         */
        move.w  0x00FF2512.l, d0
        add.w   d0, d0
        lea     0x0002AE00.l, a0
        moveq   #0, d1
        move.w  (a0, d0.w), d1
        divu.w  #0x00A0, d1
        lsr.w   #2, d1
        cmp.w   #12, d1
        ble.s   .exit_tr_ok
        moveq   #12, d1
    .exit_tr_ok:
        cmp.w   d5, d1
        ble.s   .exit_max_ok
        move.w  d1, d5
    .exit_max_ok:
        addq.w  #1, d5                  /* n_trows = max_tr + 1 (1..13) */
        move.w  d5, 0x{RAM_N_TROWS:08X}.l

        mulu.w  #80, d1
        addq.w  #7, d1
        lea     0x{RAM_SCAN_GRID:08X}.l, a0
        ori.b   #0x{BIT_ROOM | BIT_FLOOR | BIT_DOOR:02X}, (a0, d1.w)
        andi.b  #0x{(~BIT_WALL) & 0xFF:02X}, (a0, d1.w)

        /* Pass 2: Mark open interior pits, wide chasms, and half-open drops of ANY width.
         * Any gap [d5..d3-1] bounded on left (d5-1) and right (d3) by solid floor/wall
         * cells where AT LEAST ONE bounding cell is NOT BIT_WALL (excluding wall-to-wall
         * exterior void #...#) is open interior space -> mark BIT_ROOM with BIT_FLOOR=0.
         */
        moveq   #0, d2                  /* tr = 0..12 */
    .hole_row_loop:
        move.w  d2, d0
        mulu.w  #80, d0
        lea     0x{RAM_SCAN_GRID:08X}.l, a0
        adda.w  d0, a0
        moveq   #2, d3                  /* c = 2..77 */
    .hole_col_loop:
        cmp.w   #78, d3
        bge.s   .hole_next_row
        move.b  (a0, d3.w), d0
        andi.b  #0x{BIT_FLOOR | BIT_WALL:02X}, d0
        bne.s   .hole_inc_col
        /* Found start of empty gap at d5 = d3 */
        move.w  d3, d5
    .hole_span_loop:
        addq.w  #1, d3
        cmp.w   #78, d3
        bge.s   .hole_next_row
        move.b  (a0, d3.w), d0
        andi.b  #0x{BIT_FLOOR | BIT_WALL:02X}, d0
        beq.s   .hole_span_loop
        /* Gap is [d5 .. d3-1]; require bounded left (d5 > 2 with floor/wall at d5-1) */
        cmp.w   #2, d5
        ble.s   .hole_col_loop
        move.b  -1(a0, d5.w), d0
        andi.b  #0x{BIT_FLOOR | BIT_WALL:02X}, d0
        beq.s   .hole_col_loop
        /* Exclude wall-to-wall exterior void (BOTH d5-1 and d3 have BIT_WALL) */
        btst    #2, -1(a0, d5.w)
        beq.s   .hole_mark_loop
        btst    #2, (a0, d3.w)
        bne.s   .hole_col_loop
        /* Mark gap cells with BIT_ROOM (leaving BIT_FLOOR = 0 => open pit/chasm!) */
    .hole_mark_loop:
        ori.b   #0x{BIT_ROOM:02X}, (a0, d5.w)
        addq.w  #1, d5
        cmp.w   d3, d5
        blt.s   .hole_mark_loop
        bra.s   .hole_col_loop
    .hole_inc_col:
        addq.w  #1, d3
        bra.s   .hole_col_loop
    .hole_next_row:
        addq.w  #1, d2
        cmp.w   #13, d2
        blt.s   .hole_row_loop

        /* Pass 3: Overlay elevators from $FF2794 ($FF25B6 entries, 18B each).
         * Every elevator stop marker sits at elev_stop_r = floor_r - 2, so
         * tr = (elev_stop_r - 2) >> 2 == (floor_r - 4) >> 2 on 100% of all 11 stages!
         */
        move.w  0x00FF25B6.l, d3
        beq.s   .elevs_done
        subq.w  #1, d3
        lea     0x00FF2794.l, a2
    .elev_entry_loop:
        movea.l (a2), a0                /* top_ptr */
        movea.l 4(a2), a1               /* bottom_ptr */
    .elev_step_loop:
        cmpa.l  a1, a0
        bgt.s   .elev_next_entry
        move.l  a0, d0
        sub.l   #0x00FF405A, d0
        blt.s   .elev_step_next
        divu.w  #0x00A0, d0             /* d0.w = r, high word = col*2 */
        move.w  d0, d1                  /* d1 = r */
        swap    d0
        lsr.w   #1, d0                  /* d0 = c */
        cmp.w   #79, d0
        bgt.s   .elev_step_next
        subq.w  #2, d1
        bge.s   .el_tr_min
        moveq   #0, d1
    .el_tr_min:
        lsr.w   #2, d1
        cmp.w   #12, d1
        ble.s   .el_tr_max
        moveq   #12, d1
    .el_tr_max:
        mulu.w  #80, d1
        add.w   d0, d1
        lea     0x{RAM_SCAN_GRID:08X}.l, a3
        ori.b   #0x{BIT_ELEV_SHAFT:02X}, (a3, d1.w)
        /* Check if (a0) is an elevator stop (obj>>9 in {{2, 3, 4}}) */
        move.w  (a0), d0
        lsr.w   #8, d0
        lsr.w   #1, d0
        cmp.w   #2, d0
        blt.s   .elev_step_next
        cmp.w   #4, d0
        bgt.s   .elev_step_next
        ori.b   #0x{BIT_ELEV_STOP:02X}, (a3, d1.w)
        andi.b  #0x{(~BIT_WALL) & 0xFF:02X}, (a3, d1.w)
    .elev_step_next:
        adda.w  #0x00A0, a0
        bra.s   .elev_step_loop
    .elev_next_entry:
        adda.w  #18, a2
        dbra    d3, .elev_entry_loop
    .elevs_done:

        /* Load exact n_trows = max_tr + 1 (1..13) computed in Pass 1 / Pass 1b */
        move.w  0x{RAM_N_TROWS:08X}.l, d5

        /* Tall 16px mode if n_trows <= 6, compact 8px mode if 7..13 */
        cmp.w   #6, d5
        bgt.s   .compact_mode
        move.w  #1, 0x{RAM_TALL_MODE:08X}.l
        move.w  d5, d6
        add.w   d6, d6                  /* vis_rows = n_trows * 2 */
        move.w  d6, 0x{RAM_VIS_ROWS:08X}.l
        moveq   #13, d4
        sub.w   d6, d4
        lsr.w   #1, d4                  /* y_off = (13 - vis_rows) >> 1 */
        move.w  d4, 0x{RAM_Y_OFF:08X}.l
        /* Player marker Y: 128 + (1 + y_off + player_tr * 2) * 8 + 4 */
        add.w   d7, d7
        add.w   d4, d7
        addq.w  #1, d7
        lsl.w   #3, d7
        add.w   #132, d7
        move.w  d7, 0x{RAM_PLAYER_SY:08X}.l
        moveq   #{fog_flag}, d3         /* d3 = check_fog for indoor */
        bra.w   .stream_canvas

    .compact_mode:
        clr.w   0x{RAM_TALL_MODE:08X}.l
        move.w  d5, 0x{RAM_VIS_ROWS:08X}.l
        moveq   #13, d4
        sub.w   d5, d4
        lsr.w   #1, d4
        move.w  d4, 0x{RAM_Y_OFF:08X}.l
        /* Player marker Y: 128 + (1 + y_off + player_tr) * 8 */
        add.w   d4, d7
        addq.w  #1, d7
        lsl.w   #3, d7
        add.w   #128, d7
        move.w  d7, 0x{RAM_PLAYER_SY:08X}.l
        moveq   #{fog_flag}, d3         /* d3 = check_fog for indoor */
        bra.w   .stream_canvas

    /* ===================== OUTDOOR STREET SETUP ===================== */
    .setup_outdoor:
        /* Populate tr=0 in RAM_SCAN_GRID with actual walkable street cols up to
         * the green building entry door ($62), leaving empty void past the door.
         */
        lea     0x00FF42DE.l, a0        /* $FF405A + 4*$A0 + 4 (row 4, col 2) */
        lea     0x{RAM_SCAN_GRID + 2:08X}.l, a1
        moveq   #75, d2                 /* cols 2..77 */
    .out_scan_loop:
        moveq   #0, d1
        move.w  (a0)+, d0
        lsr.w   #8, d0
        lsr.w   #1, d0
        cmp.w   #0x0062, d0
        beq.s   .out_is_door
        cmp.w   #1, d0
        blt.s   .out_store
        cmp.w   #3, d0
        bgt.s   .out_store
        move.b  #0x{BIT_ROOM | BIT_FLOOR:02X}, d1
        cmp.w   #2, d0
        bne.s   .out_store
        ori.b   #0x{BIT_WALL:02X}, d1
        bra.s   .out_store
    .out_is_door:
        move.b  #0x{BIT_ROOM | BIT_FLOOR | BIT_DOOR:02X}, d1
    .out_store:
        move.b  d1, (a1)+
        dbra    d2, .out_scan_loop

        /* Render outdoor street as 1 tall 16px floor centered at rows 6..7 (y_off=5) */
        move.w  #1, 0x{RAM_TALL_MODE:08X}.l
        move.w  #1, 0x{RAM_N_TROWS:08X}.l
        move.w  #2, 0x{RAM_VIS_ROWS:08X}.l
        move.w  #5, 0x{RAM_Y_OFF:08X}.l
        move.w  #180, 0x{RAM_PLAYER_SY:08X}.l   /* 128 + (1 + 5)*8 + 4 = 180 */
        moveq   #0, d3                  /* d3 = 0 (always show full outdoor street strip) */

    /* ===================== ATOMIC BLACK COVER -> STREAM CANVAS ===================== */
    .stream_canvas:
        /* Wait for VBlank #1 so switching to solid black cover, hiding gameplay
         * sprites, uploading $B000 static tiles, loading Pal 1, and overwriting
         * $F000..$F003 all happen atomically with ZERO HScroll jump or sprite glitch!
         */
        move.w  0x00FF0000.l, d0
    .wait_vb_cover:
        cmp.w   0x00FF0000.l, d0
        beq.s   .wait_vb_cover

        /* Hide gameplay sprites immediately via SAT[0] while keeping Wrist HUD linked */
        move.w  #0x8F02, 0x00C00004.l
        move.l  #0x{vdp_sat_write_cmd:08X}, 0x00C00004.l
        move.w  #0x0000, 0x00C00000.l
        move.w  0x{RAM_HUD_LINK:08X}.l, 0x00C00000.l
        move.w  #0x0000, 0x00C00000.l
        move.w  #0x0001, 0x00C00000.l

        /* Upload staged Wrist HUD sprites to SAT[1..] ($D008+) */
        move.w  0x{RAM_HUD_COUNT:08X}.l, d0
        beq.s   .skip_hud_upload
        move.l  #0x{vdp_sat1_write_cmd:08X}, 0x00C00004.l
        lea     0x{RAM_HUD_SAT_BUF:08X}.l, a0
        add.w   d0, d0                  /* count * 2 longwords */
        subq.w  #1, d0
    .hud_upload_loop:
        move.l  (a0)+, 0x00C00000.l
        dbra    d0, .hud_upload_loop
    .skip_hud_upload:

        /* Upload 2 static tiles (solid black $580 + pink diamond $581) to VRAM $B000 */
        lea     0x{static_tiles_addr:08X}.l, a0
        move.l  #0x{vdp_hud_cmd:08X}, d0
        move.w  #0x{static_longs_m1:04X}, d1
        jsr     0x00000638.l            /* vdp_copy_longs */

        /* Load neon blueprint colors into CRAM Palette 1 ($20..$2F; idx 1 = $000 black) */
        move.w  #0x8F02, 0x00C00004.l
        move.l  #0xC0200000, 0x00C00004.l
        lea     0x{pal1_addr:08X}.l, a0
        moveq   #7, d0
    .load_pal1:
        move.w  (a0)+, 0x00C00000.l
        dbra    d0, .load_pal1

        /* Now safe to set Window row 0 cols 0..1 ($F000..$F003) to solid black & show Window! */
        move.l  #0x{vdp_win_write_cmd:08X}, 0x00C00004.l
        move.w  #0x{nt_black:04X}, 0x00C00000.l
        move.w  #0x{nt_black:04X}, 0x00C00000.l
        move.w  #0x9280, 0x00C00004.l   /* VDP Reg 18 = $80 (rows 0..14 now solid black!) */

        /* Set VDP VRAM write pointer to $7000; stream 494 tiles invisibly while screen is black! */
        lea     0x00C00000.l, a5
        move.l  #0x{vdp_canvas_cmd:08X}, 0x00C00004.l

        moveq   #0, d4                  /* d4 = screen map_row (0..12) */
    .canv_row_loop:
        move.w  d4, d5
        sub.w   0x{RAM_Y_OFF:08X}.l, d5
        blt.s   .canv_blank_row
        cmp.w   0x{RAM_VIS_ROWS:08X}.l, d5
        bge.s   .canv_blank_row

        /* Active canvas row: determine (tr in d1, half_mode in d2) */
        tst.w   0x{RAM_TALL_MODE:08X}.l
        beq.s   .canv_compact_row
        move.w  d5, d1
        lsr.w   #1, d1                  /* tr = d5 >> 1 */
        move.w  d5, d2
        and.w   #1, d2
        addq.w  #1, d2                  /* half_mode: 1=tall-top, 2=tall-bot */
        bra.s   .canv_cols_start
    .canv_compact_row:
        move.w  d5, d1                  /* tr = d5 */
        moveq   #0, d2                  /* half_mode = 0 (compact 8px) */

    .canv_cols_start:
        moveq   #2, d6                  /* c = 2, 4, ..., 76 (38 tile pairs) */
    .canv_col_loop:
        /* Compose left 4px half (col c) -> RAM_HALF_L */
        move.w  d6, d0
        lea     0x{RAM_HALF_L:08X}.l, a4
        jsr     0x{compose_half_addr:08X}.l
        /* Compose right 4px half (col c+1) -> RAM_HALF_R */
        move.w  d6, d0
        addq.w  #1, d0
        lea     0x{RAM_HALF_R:08X}.l, a4
        jsr     0x{compose_half_addr:08X}.l

        /* Stream 8 scanline rows (16 words = 32 bytes) to VRAM $C00000 */
        lea     0x{RAM_HALF_L:08X}.l, a0
        lea     0x{RAM_HALF_R:08X}.l, a1
        moveq   #7, d7
    .stream_tile:
        move.w  (a0)+, (a5)
        move.w  (a1)+, (a5)
        dbra    d7, .stream_tile

        addq.w  #2, d6
        cmp.w   #78, d6
        blt.s   .canv_col_loop
        bra.s   .canv_next_row

    .canv_blank_row:
        /* 38 tiles x 8 longs = 304 longs of pure black void ($11111111) */
        move.l  #0x11111111, d0
        move.w  #303, d7
    .blank_stream:
        move.l  d0, (a5)
        dbra    d7, .blank_stream

    .canv_next_row:
        addq.w  #1, d4
        cmp.w   #13, d4
        blt.w   .canv_row_loop

    /* ===================== ATOMIC REVEAL & PAUSE LOOP ===================== */
    .enter_pause_loop:
        /* Compute player marker SAT (d6=X, d7=Y) before VBlank #2 */
        move.w  0x{RAM_PLAYER_COL:08X}.l, d6
        move.w  0x{RAM_PLAYER_SY:08X}.l, d7
        cmp.w   #2, d6
        bge.s   .sx_min
        moveq   #2, d6
    .sx_min:
        cmp.w   #77, d6
        ble.s   .sx_max
        moveq   #77, d6
    .sx_max:
        subq.w  #2, d6
        lsl.w   #2, d6
        add.w   #134, d6                /* d6 = SAT X */

        /* Wait for VBlank #2 to point Window rows 1..13 at the finished canvas ($A380..$A56D)
         * and draw the pink diamond marker atomically in a single VBlank (< 9,000 cycles).
         */
        move.w  0x00FF0000.l, d0
    .wait_vb_reveal:
        cmp.w   0x00FF0000.l, d0
        beq.s   .wait_vb_reveal

        lea     0x00C00000.l, a5
        lea     0x00C00004.l, a6
        move.w  #0x{nt_canvas_base:04X}, d3
        moveq   #0, d2                  /* map_row 0..12 */
    .reveal_nt_row:
        move.w  d2, d0
        addq.w  #1, d0
        lsl.w   #7, d0
        or.w    #0x7002, d0             /* col 1 of row (d2 + 1) */
        swap    d0
        move.w  #0x0003, d0
        move.l  d0, (a6)
        moveq   #18, d1                 /* 19 pairs = 38 cols (unrolled 2x for fast VBlank) */
    .reveal_nt_col:
        move.w  d3, (a5)
        addq.w  #1, d3
        move.w  d3, (a5)
        addq.w  #1, d3
        dbra    d1, .reveal_nt_col
        addq.w  #1, d2
        cmp.w   #13, d2
        blt.s   .reveal_nt_row

        /* Draw pink diamond marker immediately inside VBlank #2 */
        move.l  #0x{vdp_sat_write_cmd:08X}, (a6)
        move.w  d7, (a5)                /* Y */
        move.w  0x{RAM_HUD_LINK:08X}.l, (a5)
        move.w  #0x{nt_marker:04X}, (a5)
        move.w  d6, (a5)                /* X */

        /* Init stock pause cheat-code state ($03341E) */
    .cheat_reset:
        lea     0x0003341E.l, a0
        move.w  (a0)+, 0x00FF000E.l
        move.l  a0, 0x00FF0008.l
        move.w  0x00FF0000.l, d5        /* already drew SAT[0] for this VBlank */

    .pause_poll:
        /* Update blinking Technocop diamond sprite (SAT[0]) once per VBlank,
         * preserving link -> SAT[1..] so Wrist HUD sprites stay visible */
        move.w  0x00FF0000.l, d0
        cmp.w   d5, d0
        beq.s   .skip_sat
        move.w  d0, d5
        move.l  #0x{vdp_sat_write_cmd:08X}, 0x00C00004.l
        andi.w  #0x0018, d0             /* 75% ON / 25% OFF crisp pulse */
        cmpi.w  #0x0018, d0
        beq.s   .marker_off
        move.w  d7, 0x00C00000.l        /* Y */
        move.w  0x{RAM_HUD_LINK:08X}.l, 0x00C00000.l  /* 1x1, link -> SAT[1] HUD sprites */
        move.w  #0x{nt_marker:04X}, 0x00C00000.l
        move.w  d6, 0x00C00000.l        /* X */
        bra.s   .skip_sat
    .marker_off:
        move.w  #0x0000, 0x00C00000.l   /* Y=0 (off-screen above row 0; still follows link) */
        move.w  0x{RAM_HUD_LINK:08X}.l, 0x00C00000.l
        move.w  #0x0000, 0x00C00000.l
        move.w  #0x0001, 0x00C00000.l   /* X=1 (non-zero, never masks sprites) */
    .skip_sat:
        /* Keep Z80 PCM/audio & controller polling alive */
        movem.l d5-d7, -(a7)
        jsr     0x00025072.l
        jsr     0x00000402.l
        movem.l (a7)+, d5-d7

        move.w  0x00FF161A.l, d1
        andi.w  #0x00FF, d1
        beq.w   .pause_poll
        btst    #7, d1                  /* Start pressed again? -> unpause */
        bne.s   .unpause

        /* Preserve stock cheat-code listener */
        cmp.b   0x00FF000E.l, d1
        bne.w   .cheat_reset
        subi.b  #1, 0x00FF000F.l
        bne.w   .pause_poll
        movea.l 0x00FF0008.l, a0
        cmpi.b  #0xFF, (a0)
        beq.s   .cheat_trigger
        move.w  (a0)+, 0x00FF000E.l
        move.l  a0, 0x00FF0008.l
        bra.w   .pause_poll
    .cheat_trigger:
        move.w  #1, 0x00FF000C.l
        moveq   #0x22, d0
        movem.l d5-d7, -(a7)
        jsr     0x0002A960.l
        movem.l (a7)+, d5-d7
        move.w  #5, 0x00FF2628.l
        move.w  #0x90, 0x00FF25AE.l
        move.w  #0x48, 0x00FF1704.l
        bra.w   .cheat_reset

    .unpause:
        /* Two-phase atomic unpause (fixes 1-frame sprite vanish without exposing VRAM $7000..$ADBF):
         * Phase 1 (VBlank #A): hide pink diamond, switch Window rows 1..13 to solid black ($A580
         * at VRAM $B000, safely above $8540..$9A00 sprite DMA), keep VDP Reg 18=$80 + Pal 1 black,
         * arm RAM_UNPAUSE_PENDING=1, and jump to $0334D8 so the resumed tick rebuilds all sprites
         * & SAT cleanly behind the solid black cover.
         * Phase 2 ($03039A hook after $0009BC SAT DMA): atomically restore Pal 1, live HScroll
         * ($FF007E -> $F000..$F003), and VDP Reg 18=$8F inside VBlank so the very first visible
         * playfield frame already has Technocop, enemies, and projectiles in SAT!
         */
        move.w  0x00FF0000.l, d0
    .wait_vb:
        cmp.w   0x00FF0000.l, d0
        beq.s   .wait_vb

        /* Hide the pink diamond marker immediately while keeping Wrist HUD sprites solid */
        lea     0x00C00000.l, a5
        lea     0x00C00004.l, a6
        move.w  #0x8F02, (a6)
        move.l  #0x{vdp_sat_write_cmd:08X}, (a6)
        move.w  #0x0000, (a5)
        move.w  0x{RAM_HUD_LINK:08X}.l, (a5)
        move.w  #0x0000, (a5)
        move.w  #0x0001, (a5)

        /* Switch Window rows 1..13 cols 1..38 to solid black ($A580, VRAM $B000) inside VBlank #A */
        move.w  #0x{nt_black:04X}, d3
        moveq   #0, d2
    .unp_black_row:
        move.w  d2, d0
        addq.w  #1, d0
        lsl.w   #7, d0
        or.w    #0x7002, d0             /* col 1 of row (d2 + 1) */
        swap    d0
        move.w  #0x0003, d0
        move.l  d0, (a6)
        moveq   #18, d1                 /* 19 pairs = 38 cols */
    .unp_black_col:
        move.w  d3, (a5)
        move.w  d3, (a5)
        dbra    d1, .unp_black_col
        addq.w  #1, d2
        cmp.w   #13, d2
        blt.s   .unp_black_row

        move.w  #1, 0x{RAM_UNPAUSE_PENDING:08X}.l
        movem.l (a7)+, d0-d7/a0-a6
        jmp     0x000334D8.l
    """)

    rom.patch_jmp(
        0x033450,
        pause_cave,
        expected=bytes.fromhex("207C0003341E"),  # movea.l #$3341e, a0
    )

    # -----------------------------------------------------------------------
    # 6. Phase 2 unpause reveal hooks at $030336 (skip HScroll write into
    #    Window row 0 cols 0..1 while Reg 18=$80) and $03039A (after $0009BC
    #    SAT DMA completes -> atomically restore Pal 1, HScroll, and Reg 18=$8F)
    # -----------------------------------------------------------------------
    unpause_hscroll_guard = rom.alloc_asm("""
        tst.w   0x{ram_unp:08X}.l
        bne.s   .skip_hscroll
        move.l  #0x70000003, 0x00C00004.l
        jmp     0x00030340.l
    .skip_hscroll:
        jmp     0x00030354.l
    """.format(ram_unp=RAM_UNPAUSE_PENDING))
    rom.patch_jmp(
        0x030336,
        unpause_hscroll_guard,
        expected=bytes.fromhex("23FC70000003"),
    )
    rom.nop_range(0x03033C, 0x030340, expected=bytes.fromhex("00C00004"))

    unpause_reveal_hook = rom.alloc_asm(f"""
        jsr     0x000009BC.l
        tst.w   0x{RAM_UNPAUSE_PENDING:08X}.l
        beq.s   .unp_done

        movem.l d0/a0, -(a7)
        /* If heavy DMA spilled past V=$FC into active display, wait for the next VBlank
         * edge so Pal 1 + HScroll + Reg 18=$8F flip atomically with zero mid-screen tear.
         */
        move.b  0x00C00008.l, d0
        cmpi.b  #0xE0, d0
        blo.s   .unp_wait_vb
        cmpi.b  #0xFC, d0
        bls.s   .unp_do_reveal
    .unp_wait_vb:
        move.w  0x00FF0000.l, d0
    .unp_vb_spin:
        cmp.w   0x00FF0000.l, d0
        beq.s   .unp_vb_spin

    .unp_do_reveal:
        /* Restore Palette 1 from $FF20AA, live HScroll ($FF007E -> $F000..$F003), and Reg 18=$8F */
        move.w  #0x8F02, 0x00C00004.l
        move.l  #0xC0200000, 0x00C00004.l
        lea     0x00FF20AA.l, a0
        moveq   #7, d0
    .unp_pal_loop:
        move.w  (a0)+, 0x00C00000.l
        dbra    d0, .unp_pal_loop

        move.l  #0x{vdp_win_write_cmd:08X}, 0x00C00004.l
        move.w  0x00FF007E.l, 0x00C00000.l
        move.w  0x00FF007E.l, 0x00C00000.l

        move.w  #0x928F, 0x00C00004.l
        clr.w   0x{RAM_UNPAUSE_PENDING:08X}.l
        movem.l (a7)+, d0/a0
    .unp_done:
        rts
    """)
    rom.patch_jmp(
        0x03039A,
        unpause_reveal_hook,
        expected=bytes.fromhex("4EF9000009BC"),
    )
