"""
Stage 1 Boss Behavior (Dan Butch: Run to Wall -> Cower -> Hands Up).

Vanilla behavior ($03045E-$030653):
  Stage 1 boss Dan Butch (enemy type $0E(a1) >= $14 on mission $FF1734 == 1)
  only has two sprites in ROM:
    - $015B (raw $00F2, 48x45): pre-push brace stance
    - $015C (raw $00F3, 58x44): pushing both arms forward
  After his push animation counter $19(a1) counts 2..8 (0.47s) and launches
  the toxic waste barrel ($015D / raw $00F4), $19(a1) freezes at 9 forever and
  he snaps back to $015B standing completely motionless waiting to be shot.

This patch:
  1. Relocates the 399-entry on-foot sprite pointer table ($065272, loaded at
     $02ABE0 and $02AD40) into expanded ROM and appends 7 new 4bpp metasprites
     built from Dan Butch's native Palette 3 art (using the existing 1,050-slot
     dynamic VRAM cache at $FF0DD2):
       - $018F..$0191 (raw $0126..$0128, H-flipped left): 3-frame panic run
       - $0192..$0193 (raw $0129..$012A, H-flipped left): 2-frame shivering cower
       - $0194..$0195 (raw $012B..$012C, facing right):   2-frame hands-up surrender
  2. Hooks Dan Butch's sprite-selection block at $0305A4-$0305C3 to run a
     post-push state machine in unused zero-initialized enemy struct fields
     ($17(a1) = AI state, $18(a1) = anim tick, $10(a1) = cower elapsed ticks):
       - State 0: Stock waiting & barrel push ($19(a1) <= 8).
       - State 1: Turns left and sprints toward the far-left wall at
                  RUN_SPEED_PX/tick (compensating $2E(a1) so the pushed barrel
                  keeps its exact vanilla rightward velocity). Stops cleanly at
                  solid wall tiles (type 0/2 in floor row +$A0) or map column 0.
                  Player can still shoot or net him mid-sprint.
       - State 2: Cowers shivering against the far-left wall for at least
                  MIN_COWER_TICKS and until Technocop approaches within
                  APPROACH_DIST_PX.
       - State 3: Turns right toward Technocop and raises both hands in
                  surrender awaiting arrest (Net Gun) or Magnum shots.
"""

from __future__ import annotations

import struct

from tools.rom_lib import RomImage

NAME = "Stage 1 Boss Behavior (Run, Cower, Hands Up)"
DESCRIPTION = (
    "After pushing the barrel, Dan Butch sprints left to the far wall, cowers, "
    "and turns with hands raised as Technocop approaches."
)

# ---------------------------------------------------------------------------
# Tunable feel & timing constants (15 FPS ticks; 15 ticks = 1.00 second)
# ---------------------------------------------------------------------------
RUN_SPEED_PX = 5         # Dan Butch sprint speed left (player walk = 8 px/tick)
RUN_ANIM_SHIFT = 1       # 1 -> advance run frame every 2 ticks (7.5 Hz)
MAX_RUN_DIST_PX = 320    # Safety cap on leftward sprint distance from spawn
WALL_PROBE_X = 8         # Left-edge tile probe offset from Dan Butch's X

MIN_COWER_TICKS = 12     # Minimum cower beat at the wall (0.80s) before hands-up
APPROACH_DIST_PX = 112   # Player horizontal proximity (px) to trigger hands-up
COWER_SHIVER_SHIFT = 1   # 1 -> alternate cower shiver every 2 ticks (7.5 Hz)
HANDSUP_ANIM_SHIFT = 3   # 3 -> subtle nervous hands-up shift every 8 ticks

# ---------------------------------------------------------------------------
# Sprite table constants
# ---------------------------------------------------------------------------
ORIG_SPRITE_TABLE = 0x065272
ORIG_SPRITE_COUNT = 0x018F  # 399 stock entries ($000..$18E)
SPRITE_TABLE_REF_A = 0x02ABE0
SPRITE_TABLE_REF_B = 0x02AD40

# Raw IDs passed to $030DD6 (which adds #$69 -> $018F..$0195)
RAW_SID_RUN0 = 0x0126
RAW_SID_RUN1 = 0x0127
RAW_SID_RUN2 = 0x0128
RAW_SID_COWER0 = 0x0129
RAW_SID_COWER1 = 0x012A
RAW_SID_HANDSUP0 = 0x012B
RAW_SID_HANDSUP1 = 0x012C

_SIZE_DIMS = {
    0x0: (1, 1), 0x1: (1, 2), 0x2: (1, 3), 0x3: (1, 4),
    0x4: (2, 1), 0x5: (2, 2), 0x6: (2, 3), 0x7: (2, 4),
    0x8: (3, 1), 0x9: (3, 2), 0xA: (3, 3), 0xB: (3, 4),
    0xC: (4, 1), 0xD: (4, 2), 0xE: (4, 3), 0xF: (4, 4),
}
_DIMS_TO_SIZE = {v: k for k, v in _SIZE_DIMS.items()}


# ---------------------------------------------------------------------------
# Native 4bpp sprite extraction & custom frame synthesis
# ---------------------------------------------------------------------------
def _extract_native_head(rom: RomImage) -> list[list[int]]:
    """Extract Dan Butch's native 19x12 head pixels from stock sprite $015B."""
    raw = rom.data
    entry = struct.unpack_from(">I", raw, ORIG_SPRITE_TABLE + 0x15B * 4)[0]
    addr = entry & 0xFFFFFF
    w, h = struct.unpack_from(">HH", raw, addr)
    pieces = []
    p = addr + 4
    while True:
        b0, _b1, b2, b3 = raw[p : p + 4]
        sc = b0 & 0x0F
        last = (b0 & 0x80) != 0
        dx = struct.unpack(">b", bytes([b2]))[0]
        pieces.append((sc, dx, b3))
        p += 4
        if last:
            break

    grid = [[0] * w for _ in range(h)]
    tptr = p
    for sc, dx, dy in pieces:
        tw, th = _SIZE_DIMS[sc]
        for tx in range(tw):
            for ty in range(th):
                tile = raw[tptr : tptr + 32]
                tptr += 32
                for py in range(8):
                    for px in range(4):
                        byte = tile[py * 4 + px]
                        for sub, c in ((0, byte >> 4), (1, byte & 0xF)):
                            xx = dx + tx * 8 + px * 2 + sub
                            yy = dy + ty * 8 + py
                            if c != 0 and 0 <= xx < w and 0 <= yy < h:
                                grid[yy][xx] = c

    head = [grid[y][29:48] for y in range(12)]
    # Trim tank-top pixels on rows 9..11 left edge of head crop
    for r, cut in ((9, 7), (10, 8), (11, 10)):
        for x in range(cut):
            head[r][x] = 0
    return head


def _make_canvas(w: int, h: int) -> list[list[int]]:
    return [[0] * w for _ in range(h)]


def _put_px(g: list[list[int]], x: int, y: int, c: int) -> None:
    if 0 <= y < len(g) and 0 <= x < len(g[0]):
        g[y][x] = c


def _blit(dst: list[list[int]], src: list[list[int]], ox: int, oy: int) -> None:
    h, w = len(dst), len(dst[0])
    for y, row in enumerate(src):
        yy = oy + y
        if 0 <= yy < h:
            for x, c in enumerate(row):
                xx = ox + x
                if c != 0 and 0 <= xx < w:
                    dst[yy][xx] = c


def _draw_limb_chain(
    g: list[list[int]],
    segs: list[tuple[float, float, float, float, float]],
    fill_fn,
    outline: int = 8,
) -> None:
    """Draw connected capsule segments as one union so joints have no hard bar."""
    pts: set[tuple[int, int]] = set()
    h, w = len(g), len(g[0])
    for x0, y0, x1, y1, r in segs:
        minx = max(0, int(min(x0, x1) - r - 1))
        maxx = min(w - 1, int(max(x0, x1) + r + 1))
        miny = max(0, int(min(y0, y1) - r - 1))
        maxy = min(h - 1, int(max(y0, y1) + r + 1))
        dx, dy = x1 - x0, y1 - y0
        l2 = dx * dx + dy * dy
        for y in range(miny, maxy + 1):
            for x in range(minx, maxx + 1):
                t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / l2))
                px, py = x0 + t * dx, y0 + t * dy
                if (x - px) ** 2 + (y - py) ** 2 <= r * r:
                    pts.add((x, y))
    for x, y in pts:
        for nx, ny in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if (nx, ny) not in pts:
                _put_px(g, nx, ny, outline)
    for x, y in pts:
        _put_px(g, x, y, fill_fn(x, y))


def _camo_fill(x: int, y: int) -> int:
    h = (x * 7 + y * 13 + (x ^ y) * 3) % 16
    if h in (0, 1, 2):
        return 7
    if h in (3, 4, 5, 6):
        return 6
    if h in (7, 8, 9):
        return 0xB
    if h in (10, 11, 12, 13):
        return 0xC
    return 8


def _draw_boot(g: list[list[int]], bx: int, by: int, heel_up: bool = False) -> None:
    if heel_up:
        pat = (
            ".88888.....",
            "8811888....",
            "88111888...",
            ".88811188..",
            "...8881118.",
            "....888888.",
        )
    else:
        pat = (
            "..88888....",
            ".8811888...",
            ".88111888..",
            "8881111188.",
            "88888811118",
            "88888888888",
        )
    for ry, row in enumerate(pat):
        for rx, ch in enumerate(row):
            if ch != ".":
                _put_px(g, bx + rx, by + ry, int(ch, 16))


def _draw_tank_torso(
    g: list[list[int]],
    cx: int,
    top_y: int,
    lean: int = 0,
    taper: bool = True,
    rounded: bool = False,
) -> None:
    for dy in range(14):
        y = top_y + dy
        shift = int(lean * (14 - dy) / 14)
        waist = 1 if (taper and dy >= 8) else 0
        lx = cx - 7 + shift + waist
        rx = cx + 6 + shift - waist
        if dy == 0:
            lx += 2
            rx -= 1
        elif dy == 1:
            lx += 1
        if rounded and dy >= 11:
            lx += dy - 10
            rx -= dy - 11
        _put_px(g, lx - 1, y, 8)
        _put_px(g, rx + 1, y, 8)
        for x in range(lx, rx + 1):
            if dy == 0 or dy == 13:
                c = 8
            elif x >= rx - 4 and 2 <= dy <= 11:
                c = 0xF
            elif x <= lx + 1:
                c = 1
            else:
                c = 3
            _put_px(g, x, y, c)


def _build_run_frame(head: list[list[int]], phase: int) -> list[list[int]]:
    """44x46 running frame drawn facing right (H-flipped left via $68 flag)."""
    g = _make_canvas(44, 46)
    bob = -1 if phase == 1 else 0
    hx, hy = 20, 24 + bob
    sx, sy = 23, 13 + bob

    if phase == 0:
        _draw_limb_chain(
            g,
            [(sx + 3, sy + 2, sx + 11, sy + 5, 2.2), (sx + 11, sy + 5, sx + 14, sy + 1, 1.9)],
            lambda x, y: 0xA if y > sy + 4 else 9,
        )
        _draw_limb_chain(
            g,
            [(hx - 1, hy, hx - 9, hy + 7, 3.2), (hx - 9, hy + 7, hx - 15, hy + 15, 2.8)],
            _camo_fill,
        )
        _draw_boot(g, hx - 18, 37, heel_up=True)
        _draw_limb_chain(
            g,
            [(hx + 2, hy, hx + 10, hy + 6, 3.3), (hx + 10, hy + 6, hx + 12, hy + 16, 2.8)],
            _camo_fill,
        )
        _draw_boot(g, hx + 10, 39)
        _draw_tank_torso(g, 21, 10 + bob, lean=4)
        _blit(g, head, 19, 0 + bob)
        _draw_limb_chain(
            g,
            [(sx - 2, sy + 2, sx - 9, sy + 7, 2.4), (sx - 9, sy + 7, sx - 13, sy + 3, 2.0)],
            lambda x, y: 0xA if x < sx - 4 else 9,
        )
    elif phase == 1:
        _draw_limb_chain(
            g,
            [(hx - 1, hy, hx - 4, hy + 9, 3.2), (hx - 4, hy + 9, hx - 6, hy + 16, 2.8)],
            _camo_fill,
        )
        _draw_boot(g, hx - 8, 39)
        _draw_limb_chain(
            g,
            [(hx + 2, hy, hx + 6, hy + 8, 3.2), (hx + 6, hy + 8, hx + 4, hy + 15, 2.7)],
            _camo_fill,
        )
        _draw_boot(g, hx + 2, 37)
        _draw_tank_torso(g, 21, 10 + bob, lean=3)
        _blit(g, head, 18, 0 + bob)
        _draw_limb_chain(
            g,
            [(sx - 1, sy + 2, sx - 4, sy + 8, 2.4), (sx - 4, sy + 8, sx + 3, sy + 9, 2.1)],
            lambda x, y: 0xA if x < sx - 2 else 9,
        )
    else:
        _draw_limb_chain(g, [(sx - 2, sy + 2, sx - 8, sy + 6, 2.2)], lambda x, y: 0xA)
        _draw_limb_chain(
            g,
            [(hx + 1, hy, hx + 9, hy + 8, 3.2), (hx + 9, hy + 8, hx + 15, hy + 15, 2.8)],
            _camo_fill,
        )
        _draw_boot(g, hx + 12, 38)
        _draw_limb_chain(
            g,
            [(hx - 1, hy, hx - 8, hy + 8, 3.2), (hx - 8, hy + 8, hx - 12, hy + 16, 2.8)],
            _camo_fill,
        )
        _draw_boot(g, hx - 15, 38, heel_up=True)
        _draw_tank_torso(g, 21, 10 + bob, lean=4)
        _blit(g, head, 19, 0 + bob)
        _draw_limb_chain(
            g,
            [(sx - 1, sy + 2, sx + 5, sy + 7, 2.4), (sx + 5, sy + 7, sx + 12, sy + 4, 2.1)],
            lambda x, y: 0xA if y > sy + 6 else 9,
        )
    return g


def _build_cower_frame(head: list[list[int]], shiver: int) -> list[list[int]]:
    """36x34 cowering frame drawn facing right (H-flipped left into wall)."""
    g = _make_canvas(36, 34)
    _draw_limb_chain(g, [(11, 20, 18, 22, 3.2), (18, 22, 14, 29, 2.9)], _camo_fill)
    _draw_boot(g, 11, 28)
    _draw_limb_chain(g, [(14, 20, 22, 22, 3.3), (22, 22, 20, 29, 2.9)], _camo_fill)
    _draw_boot(g, 18, 28)
    _draw_tank_torso(g, 15, 10 + shiver, lean=4, rounded=True)
    _blit(g, head, 14 + shiver, 2 + shiver)
    _draw_limb_chain(
        g,
        [
            (16, 14 + shiver, 22, 10 + shiver, 2.5),
            (22, 10 + shiver, 26, 4 + shiver, 2.2),
            (26, 4 + shiver, 21, 2 + shiver, 2.0),
        ],
        lambda x, y: 0xA if (y > 11 + shiver or x < 18) else 9,
    )
    return g


def _build_handsup_frame(head: list[list[int]], shift: int) -> list[list[int]]:
    """40x52 hands-up surrender frame facing right toward Technocop."""
    g = _make_canvas(40, 52)
    _draw_limb_chain(g, [(17, 30, 14, 38, 3.4), (14, 38, 12, 46, 3.0)], _camo_fill)
    _draw_boot(g, 8, 46)
    _draw_limb_chain(g, [(22, 30, 25, 38, 3.4), (25, 38, 26, 46, 3.0)], _camo_fill)
    _draw_boot(g, 23, 46)
    _draw_limb_chain(
        g,
        [
            (25, 19, 32, 15 - shift, 2.4),
            (32, 15 - shift, 33, 6 - shift, 2.2),
            (33, 5 - shift, 34, 3 - shift, 1.8),
            (32, 6 - shift, 30, 5 - shift, 1.3),
        ],
        lambda x, y: 0xA if y > 16 - shift else 9,
    )
    _draw_tank_torso(g, 20, 17, lean=0, taper=True)
    _blit(g, head, 15, 7)
    _draw_limb_chain(
        g,
        [
            (14, 19, 7, 15 - shift, 2.5),
            (7, 15 - shift, 6, 6 - shift, 2.2),
            (6, 5 - shift, 5, 3 - shift, 1.8),
            (7, 6 - shift, 9, 5 - shift, 1.3),
        ],
        lambda x, y: 0xA if x < 9 else 9,
    )
    return g


def _pack_metasprite(grid: list[list[int]]) -> bytes:
    """Pack a 4bpp pixel grid into Technocop's native $00083C metasprite format."""
    h = len(grid)
    w = len(grid[0])

    # Partition into <= 4x4 tile chunks (skipping completely empty chunks)
    tw_total = (w + 7) // 8
    th_total = (h + 7) // 8
    pieces: list[tuple[int, int, int, int]] = []  # (dx_px, dy_px, tw, th)

    ty = 0
    while ty < th_total:
        th = min(4, th_total - ty)
        tx = 0
        while tx < tw_total:
            tw = min(4, tw_total - tx)
            # Check if any pixel in this chunk is non-zero
            has_px = False
            for py in range(ty * 8, min(h, (ty + th) * 8)):
                row = grid[py]
                for px in range(tx * 8, min(w, (tx + tw) * 8)):
                    if row[px] != 0:
                        has_px = True
                        break
                if has_px:
                    break
            if has_px:
                pieces.append((tx * 8, ty * 8, tw, th))
            tx += tw
        ty += th

    assert pieces, "Cannot pack an empty sprite"

    out = bytearray(struct.pack(">HH", w, h))
    # Emit 4-byte piece headers
    for idx, (dx, dy, tw, th) in enumerate(pieces):
        sc = _DIMS_TO_SIZE[(tw, th)]
        b0 = sc | (0x80 if idx == len(pieces) - 1 else 0x00)
        dx_hflip = w - (dx + tw * 8)
        b1 = dx_hflip & 0xFF
        b2 = dx & 0xFF
        b3 = dy & 0xFF
        out.extend((b0, b1, b2, b3))

    # Emit column-major 4bpp tiles for each piece
    for dx, dy, tw, th in pieces:
        for tx in range(tw):
            for ty in range(th):
                for py in range(8):
                    yy = dy + ty * 8 + py
                    for px in range(4):
                        xx0 = dx + tx * 8 + px * 2
                        xx1 = xx0 + 1
                        c0 = grid[yy][xx0] if (0 <= yy < h and 0 <= xx0 < w) else 0
                        c1 = grid[yy][xx1] if (0 <= yy < h and 0 <= xx1 < w) else 0
                        out.append(((c0 & 0xF) << 4) | (c1 & 0xF))

    return bytes(out)


def apply(rom: RomImage) -> None:
    # 1. Build the 7 custom Dan Butch metasprites and allocate them in ROM
    head = _extract_native_head(rom)
    custom_defs = [
        (0x68, _build_run_frame(head, 0)),     # $018F (raw $0126): run0 facing left
        (0x68, _build_run_frame(head, 1)),     # $0190 (raw $0127): run1 facing left
        (0x68, _build_run_frame(head, 2)),     # $0191 (raw $0128): run2 facing left
        (0x68, _build_cower_frame(head, 0)),   # $0192 (raw $0129): cower0 facing left
        (0x68, _build_cower_frame(head, 1)),   # $0193 (raw $012A): cower1 shivering
        (0x60, _build_handsup_frame(head, 0)), # $0194 (raw $012B): handsup0 facing right
        (0x60, _build_handsup_frame(head, 1)), # $0195 (raw $012C): handsup1 nervous
    ]

    extra_entries = bytearray()
    for pal_flags, grid in custom_defs:
        blob = _pack_metasprite(grid)
        blob_addr = rom.alloc(len(blob), align=2)
        rom.write_bytes(blob_addr, blob)
        extra_entries.extend(struct.pack(">I", (pal_flags << 24) | blob_addr))

    # 2. Relocate $065272 sprite pointer table into expanded ROM with 7 new entries
    orig_tbl_bytes = bytes(
        rom.data[ORIG_SPRITE_TABLE : ORIG_SPRITE_TABLE + ORIG_SPRITE_COUNT * 4]
    )
    new_tbl_bytes = orig_tbl_bytes + bytes(extra_entries)
    new_tbl_addr = rom.alloc(len(new_tbl_bytes), align=4)
    rom.write_bytes(new_tbl_addr, new_tbl_bytes)

    rom.write_u32(SPRITE_TABLE_REF_A, new_tbl_addr, expected=ORIG_SPRITE_TABLE)
    rom.write_u32(SPRITE_TABLE_REF_B, new_tbl_addr, expected=ORIG_SPRITE_TABLE)

    # 3. Assemble Stage 1 boss post-push AI & sprite selector hook
    #    Called via JSR from $0305A4 (returns to $0305C4 with d0=raw_sid, d1=x, d2=y).
    #    Live inputs: a1 = enemy struct, d1 = screen X, d2 = screen Y.
    #    Must preserve: a0, a1 (and stack). May clobber: d0, d3-d7, a2.
    boss_ai_cave = rom.alloc_asm(f"""
        /* If netted ($26(a1) != 0), hold current pose cleanly while net wraps */
        tst.b   0x26(a1)
        beq.s   .not_netted
        move.b  0x17(a1), d3
        cmp.b   #2, d3
        beq.w   .draw_cower
        cmp.b   #3, d3
        beq.w   .state_handsup
        cmp.b   #1, d3
        bne.s   .ret_idle
        move.w  #{RAW_SID_RUN0}, d0
        subq.w  #1, d2
        rts

    .not_netted:

        /* Vanilla push phase ($19(a1) <= 8) */
        move.b  0x19(a1), d3
        cmp.b   #8, d3
        bgt.s   .post_push
        cmp.b   #2, d3
        blt.s   .ret_idle
        subq.w  #1, d1
        addq.w  #1, d2
        move.w  #0x00F3, d0
        rts

    .ret_idle:
        move.w  #0x00F2, d0
        rts

    .post_push:
        /* Post-push state in $17(a1): 0->init(1), 1=run left, 2=cower, 3=hands up */
        move.b  0x17(a1), d3
        bne.s   .check_states
        move.b  #1, 0x17(a1)
        clr.b   0x18(a1)
        clr.w   0x10(a1)
        moveq   #1, d3

    .check_states:
        cmp.b   #1, d3
        beq.s   .state_run
        cmp.b   #2, d3
        beq.w   .state_cower
        bra.w   .state_handsup

    /* State 1: Sprint left toward far-left wall */
    .state_run:
        /* Safety cap on total leftward travel from spawn */
        cmpi.w  #-{MAX_RUN_DIST_PX}, 0x14(a1)
        ble.w   .enter_cower

        /* Check tilemap column & wall tile ahead of Dan Butch's left edge */
        movea.l (a1), a2
        move.w  0x14(a1), d4
        addi.w  #{WALL_PROBE_X}, d4
        asr.w   #4, d4
        andi.w  #0xFFFE, d4
        lea     (a2, d4.w), a2

        /* Guard left map boundary: (a2 - $FF25D4) % $A0 <= 2 -> at far-left wall */
        move.l  a2, d5
        sub.l   0x00FF25D4.l, d5
        divu.w  #0x00A0, d5
        swap    d5
        cmpi.w  #2, d5
        ble.w   .enter_cower

        /* Check floor/wall tile in row +$A0 at current left-edge probe */
        move.w  0x00A0(a2), d5
        lsr.w   #8, d5
        lsr.w   #1, d5
        tst.w   d5
        beq.s   .enter_cower
        cmpi.w  #2, d5
        beq.s   .enter_cower

        /* Also check tile immediately to the left (-$2 + $A0) */
        move.w  0x009E(a2), d5
        lsr.w   #8, d5
        lsr.w   #1, d5
        tst.w   d5
        beq.s   .enter_cower
        cmpi.w  #2, d5
        beq.s   .enter_cower

        /* Clear to run left: update $14(a1), compensate pushed barrel $2E(a1), update d1 */
        subi.w  #{RUN_SPEED_PX}, 0x14(a1)
        addi.w  #{RUN_SPEED_PX}, 0x2E(a1)
        subi.w  #{RUN_SPEED_PX}, d1

        /* 4-step run cycle [run0, run1, run2, run1] */
        moveq   #0, d4
        move.b  0x18(a1), d4
        addq.b  #1, 0x18(a1)
        lsr.w   #{RUN_ANIM_SHIFT}, d4
        andi.w  #3, d4
        add.w   d4, d4
        lea     .run_table(pc), a2
        move.w  (a2, d4.w), d0
        subq.w  #1, d2                  /* 46px tall vs stock 45px */
        rts

    .run_table:
        .word   {RAW_SID_RUN0}, {RAW_SID_RUN1}, {RAW_SID_RUN2}, {RAW_SID_RUN1}

    .enter_cower:
        move.b  #2, 0x17(a1)
        clr.b   0x18(a1)
        clr.w   0x10(a1)
        /* Fall through to render first cower frame immediately */

    /* State 2: Cower shivering at the wall until Technocop approaches */
    .state_cower:
        addq.w  #1, 0x10(a1)
        cmpi.w  #{MIN_COWER_TICKS}, 0x10(a1)
        blt.s   .draw_cower

        /* Check horizontal screen distance |player_x - boss_x| <= APPROACH_DIST_PX */
        move.w  0x00FF1764.l, d4
        sub.w   d1, d4
        bge.s   .dist_pos
        neg.w   d4
    .dist_pos:
        cmpi.w  #{APPROACH_DIST_PX}, d4
        ble.s   .enter_handsup

    .draw_cower:
        moveq   #0, d4
        move.b  0x18(a1), d4
        addq.b  #1, 0x18(a1)
        lsr.w   #{COWER_SHIVER_SHIFT}, d4
        andi.w  #1, d4
        move.w  #{RAW_SID_COWER0}, d0
        add.w   d4, d0
        addq.w  #4, d1                  /* center 36px sprite on body X */
        addi.w  #11, d2                 /* 34px tall vs stock 45px -> keep boots on floor */
        rts

    .enter_handsup:
        move.b  #3, 0x17(a1)
        clr.b   0x18(a1)
        /* Fall through to render first hands-up frame immediately */

    /* State 3: Turn right & raise hands awaiting arrest */
    .state_handsup:
        moveq   #0, d4
        move.b  0x18(a1), d4
        addq.b  #1, 0x18(a1)
        lsr.w   #{HANDSUP_ANIM_SHIFT}, d4
        andi.w  #1, d4
        move.w  #{RAW_SID_HANDSUP0}, d0
        add.w   d4, d0
        addq.w  #4, d1                  /* center 40px sprite on body X */
        subq.w  #7, d2                  /* 52px tall vs stock 45px -> keep boots on floor */
        rts
    """)

    # 4. Patch $0305A4..$0305C3 (32 bytes) with JSR boss_ai_cave + 13 NOPs
    expected_orig = bytes.fromhex(
        "303C00F2"          # move.w #$f2, d0
        "16290019"          # move.b $19(a1), d3
        "B63C0008"          # cmp.b  #$8, d3
        "6E000012"          # bgt.w  $305c4
        "B63C0002"          # cmp.b  #$2, d3
        "6D00000A"          # blt.w  $305c4
        "5341"              # subq.w #$1, d1
        "5242"              # addq.w #$1, d2
        "303C00F3"          # move.w #$f3, d0
    )
    rom.patch_jsr(0x0305A4, boss_ai_cave, expected=expected_orig[:6])
    rom.nop_range(0x0305AA, 0x0305C4, expected=expected_orig[6:])
