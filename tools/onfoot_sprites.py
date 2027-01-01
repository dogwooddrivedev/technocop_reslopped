"""
tools/onfoot_sprites.py — Shared extendable on-foot metasprite pointer table ($065272).

Technocop's on-foot sprite pointer table at $065272 holds 399 stock entries
($000..$18E, loaded into $FF0084 at $02ABE0 and $02AD40). The dynamic VRAM cache
at $FF0DD2 has 1,050 slots, so relocating the table to expanded ROM with 512 slots
lets multiple patches (stage1_boss_behavior, stage2_boss_behavior, etc.) append
custom or H-flipped metasprites without conflicting on $02ABE0/$02AD40.
"""

from __future__ import annotations

import struct

from tools.rom_lib import RomImage

ORIG_SPRITE_TABLE = 0x065272
ORIG_SPRITE_COUNT = 0x018F  # 399 stock entries ($000..$18E)
MAX_SPRITE_ENTRIES = 0x0200  # 512 total slots (well within $FF0DD2's 1,050-slot cache)
SPRITE_TABLE_REF_A = 0x02ABE0
SPRITE_TABLE_REF_B = 0x02AD40
RAW_SID_BIAS = 0x0069  # $030DD6 adds #$69 to raw_sid before calling $00083C

_SIZE_DIMS = {
    0x0: (1, 1), 0x1: (1, 2), 0x2: (1, 3), 0x3: (1, 4),
    0x4: (2, 1), 0x5: (2, 2), 0x6: (2, 3), 0x7: (2, 4),
    0x8: (3, 1), 0x9: (3, 2), 0xA: (3, 3), 0xB: (3, 4),
    0xC: (4, 1), 0xD: (4, 2), 0xE: (4, 3), 0xF: (4, 4),
}
_DIMS_TO_SIZE = {v: k for k, v in _SIZE_DIMS.items()}


def ensure_onfoot_sprite_table(rom: RomImage) -> int:
    """Idempotently relocate $065272 into expanded ROM with room for custom entries."""
    tbl_addr = getattr(rom, "_onfoot_sprite_tbl_addr", None)
    if tbl_addr is not None:
        return tbl_addr

    orig_bytes = bytes(
        rom.data[ORIG_SPRITE_TABLE : ORIG_SPRITE_TABLE + ORIG_SPRITE_COUNT * 4]
    )
    tbl_addr = rom.alloc(MAX_SPRITE_ENTRIES * 4, align=4)
    rom.write_bytes(tbl_addr, orig_bytes)
    rom.write_u32(SPRITE_TABLE_REF_A, tbl_addr, expected=ORIG_SPRITE_TABLE)
    rom.write_u32(SPRITE_TABLE_REF_B, tbl_addr, expected=ORIG_SPRITE_TABLE)

    rom._onfoot_sprite_tbl_addr = tbl_addr
    rom._onfoot_sprite_next_id = ORIG_SPRITE_COUNT
    return tbl_addr


def append_onfoot_sprite(rom: RomImage, pal_flags: int, blob_addr: int) -> int:
    """
    Append a (pal_flags << 24) | blob_addr entry to the relocated on-foot sprite
    table and return its raw_sid (suitable for passing to $030DD6).
    """
    tbl_addr = ensure_onfoot_sprite_table(rom)
    full_sid: int = rom._onfoot_sprite_next_id
    if full_sid >= MAX_SPRITE_ENTRIES:
        raise ValueError(
            f"On-foot sprite table overflow: {full_sid} >= {MAX_SPRITE_ENTRIES}"
        )
    rom.write_u32(tbl_addr + full_sid * 4, ((pal_flags & 0xFF) << 24) | (blob_addr & 0xFFFFFF))
    rom._onfoot_sprite_next_id = full_sid + 1
    return full_sid - RAW_SID_BIAS


def pack_metasprite(grid: list[list[int]]) -> bytes:
    """Pack a 4bpp pixel grid into Technocop's native $00083C metasprite format."""
    h = len(grid)
    w = len(grid[0])

    tw_total = (w + 7) // 8
    th_total = (h + 7) // 8
    pieces: list[tuple[int, int, int, int]] = []  # (dx_px, dy_px, tw, th)

    ty = 0
    while ty < th_total:
        th = min(4, th_total - ty)
        tx = 0
        while tx < tw_total:
            tw = min(4, tw_total - tx)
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
    for idx, (dx, dy, tw, th) in enumerate(pieces):
        sc = _DIMS_TO_SIZE[(tw, th)]
        b0 = sc | (0x80 if idx == len(pieces) - 1 else 0x00)
        dx_hflip = w - (dx + tw * 8)
        b1 = dx_hflip & 0xFF
        b2 = dx & 0xFF
        b3 = dy & 0xFF
        out.extend((b0, b1, b2, b3))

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
