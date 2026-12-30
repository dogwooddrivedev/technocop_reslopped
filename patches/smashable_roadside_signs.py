"""
patches/smashable_roadside_signs.py — Smash through roadside signs and motorcycles while keeping tree/car crashes.

Vanilla behavior:
  - Driving roadside objects live in $FF17CA..$FF1819 (10 × 8-byte slots, count $FF16F6),
    spawned by $026BAE from table $029576:
      * type 0  ($0000): tall green tree   (sprites $0007..$000F)
      * type 3  ($0003): roadside sign     (sprites $0000..$0005, 16×29 orange arrow sign)
      * type 13 ($000D): bushy green tree  (sprites $0011..$0019)
      * type 14 ($000E): swept green tree  (sprites $001B..$0023)
  - $026D1E / $026DC6 checks roadside collisions and jumps to $026F20 for ALL types,
    triggering spinout ($FF1666), damage ($FF1704 -= 10), and crash SFX #$04.
  - Driving enemy/traffic vehicles live in $FF181A (active) / $FF1842 (10 × $40B structs),
    where type 1 ($0001) is the motorcycle enemy (sid $002E @ ROM $019618, 22×30 Pal 2).
    $0267BE checks vehicle collisions and runs full bounceback/blocking physics at $02697C
    even for lightweight motorcycles.

Patched behavior:
  1. Relocates the driving sprite pointer table ($007D24, 253 entries $00..$FC) into
     expanded ROM (updating $033174) and appends 64 custom 4bpp Palette 2 metasprites:
     - $00FD..$011C (32 entries): 4 scales (1.0x..2.5x) × 8 angles (0..315 deg) of the
       native 16×29 roadside arrow sign.
     - $011D..$013C (32 entries): 4 scales (1.0x..2.5x) × 8 angles (0..315 deg) of the
       native 22×27 motorcycle enemy (sid $002E with ground shadow stripped).
  2. Hooks $026F20 (roadside collision): trees (0, 13, 14) keep stock spinout/damage crash,
     while roadside signs (type 3) launch spinning up toward the camera in the 4-slot
     flying-object array ($FF2700..$FF273F) with a metallic PSG "CLANG-WHIRRR!" SFX and
     zero spinout/damage.
  3. Hooks $02697C (vehicle collision): cars/trucks keep stock collision & Wheel Rams
     physics, while motorcycles (type 1) are immediately despawned (-2(a0) = 0), award
     the standard motorcycle destruction score (+5 -> $FF1712, matching $02A1AE[1] if
     not already exploding), and launch spinning up toward the camera with a heavier PSG
     crunch/spin SFX, applying a light penalty (MOTO_RAM_DAMAGE = 4 HP, ~25% speed/RPM
     slowdown, updating $FF164C so $026D32 never false-triggers a decel spinout) without
     blocking or spinning out the VMAX.
  4. Hooks $033270 (after $027EC8 road/car draw, before $028CE0 banners/HUD) to update &
     render all active flying signs/motorcycles in front of the VMAX and road.
  5. Hooks $0255C4 (driving_init, before driving_main_loop $033188) to clear $FF2700..$FF273F
     on every driving stage so stale on-foot pickup pool bytes ($FF26F4..$FF2793) never survive
     into Driving Tick 1, plus a defensive sprite_id bounds guard in draw_signs_cave.
"""

from __future__ import annotations

import math
import struct
from tools.psg_sfx import (
    RAM_PSG_SFX_PTR,
    encode_psg_script,
    ensure_psg_player,
    psg_noise,
    psg_tone,
    psg_vol,
)
from tools.rom_lib import RomImage

NAME = "Smashable Roadside Signs & Motorcycles"
DESCRIPTION = (
    "Driving into roadside signs or motorcycle enemies launches them spinning up "
    "toward the camera instead of stopping/crashing the VMAX (motorcycles deal light "
    "damage & slowdown; trees and cars still collide normally)."
)

# ---------------------------------------------------------------------------
# Tunable constants
# ---------------------------------------------------------------------------
SIGN_TYPE_ID = 0x0003          # Type 3 in $029576 / $02957E = roadside arrow sign
MOTO_TYPE_ID = 0x0001          # Type 1 in $02957E = motorcycle enemy (sid $002E)
FLYING_SIGN_RAM = 0x00FF2700   # 4 slots × 16 bytes ($FF2700..$FF273F), unused in driving
MAX_FLYING_SIGNS = 4
SLOT_SIZE = 16

LAUNCH_VY = -14                # Brisk upward velocity for signs (px / 15-FPS tick)
MOTO_LAUNCH_VY = -13           # Slightly heavier upward launch for motorcycles
GRAVITY_Y = 0                  # Keeps launched objects soaring cleanly past the windshield
LAUNCH_VX_BASE = 6             # Brisk outward horizontal drift away from car center
MAX_LIFE_TICKS = 10            # ~0.67s flight past the camera

# Motorcycle ram penalty & score (light damage + noticeable slowdown, no spinout)
MOTO_RAM_DAMAGE = 4            # HP lost on ramming a motorcycle (vs 10 for a tree crash)
MOTO_SPEED_SLOW_SHIFT = 2      # Subtract speed >> 2 (-25% Z-speed and RPM)
MOTO_RAM_SCORE = 5             # Matches vanilla $02A1AE[1] (5 pts for destroying a motorcycle)

# Custom PSG SFX volume offsets (0 = max, +7 = -14 dB)
SIGN_SFX_ATTEN_OFFSET = 5
MOTO_SFX_ATTEN_OFFSET = 4

# Custom sprite IDs appended after vanilla driving table ($00..$FC)
VANILLA_DRIVING_SPRITES = 0x00FD
SIGN_SPRITE_BASE = VANILLA_DRIVING_SPRITES          # $00FD..$011C (32 entries)
MOTO_SPRITE_BASE = SIGN_SPRITE_BASE + 32            # $011D..$013C (32 entries)
SIGN_SCALES = (1.0, 1.4, 1.9, 2.5)
MOTO_SCALES = (1.0, 1.35, 1.75, 2.2)                # Motorcycle is wider (22×27), fits 64×64 cleanly
SIGN_ANGLES = 8                # 0, 45, 90, 135, 180, 225, 270, 315 degrees

# Exact native 16×27 Palette 2 pixel matrix of driving sid $0000 (roadside arrow sign)
# with the 2-row ground dirt base trimmed so the uprooted post spins cleanly in mid-air.
# Palette 2 indices: 9=orange ($026C), A=dark orange ($0048), B=black ($0000),
#                    C=dark red ($0004), D=red ($000A).
NATIVE_SIGN_ART = [
    "......A99A......",
    ".....A9BB9A.....",
    "....A9B99B9A....",
    "...A9B9999B9A...",
    "..A9B999999B9A..",
    ".A9B99999B99B9A.",
    "A9B999999BB99B9A",
    "9B99BBBBBBBB99B9",
    "9B99BBBBBBBB99B9",
    "A9B999999BB99B9A",
    ".A9B99999B99B9A.",
    "..A9B999999B9A..",
    "...A9B9999B9A...",
    "....A9B99B9A....",
    ".....A9BB9A.....",
    "......A99A......",
    ".......DC.......",
    ".......DC.......",
    ".......DC.......",
    ".......DC.......",
    ".......DD.......",
    ".......CD.......",
    ".......CD.......",
    ".......CD.......",
    ".......CD.......",
    ".......CD.......",
    ".......CD.......",
]


def _parse_sign_grid() -> list[list[int]]:
    grid: list[list[int]] = []
    for row in NATIVE_SIGN_ART:
        grid.append([0 if ch == "." else int(ch, 16) for ch in row])
    return grid


def _extract_moto_grid(rom: RomImage) -> list[list[int]]:
    """Read native driving sid $002E (motorcycle enemy @ ROM $019618, 22×30 Pal 2)
    and strip its dark ground-shadow oval (palette index 8 in bottom rows) so the
    biker + motorcycle tumble cleanly through the air."""
    entry = rom.read_u32(0x007D24 + 0x2E * 4)
    addr = entry & 0x00FFFFFF
    w = rom.read_u16(addr)
    h = rom.read_u16(addr + 2)
    # sid $002E is a single 3×4-tile piece starting at addr + 8
    p = addr + 8
    grid = [[0] * w for _ in range(h)]
    for tx in range(3):
        for ty in range(4):
            for row in range(8):
                for col in range(4):
                    b = rom.data[p]
                    p += 1
                    for k, c in enumerate(((b >> 4) & 0xF, b & 0xF)):
                        x, y = tx * 8 + col * 2 + k, ty * 8 + row
                        if x < w and y < h:
                            # Strip ground shadow (color 8 only exists in the tire shadow)
                            grid[y][x] = 0 if c == 8 else c
    # Crop trailing all-zero shadow rows (rows 27..29)
    while grid and all(c == 0 for c in grid[-1]):
        grid.pop()
    return grid


def _rotate_scale_grid(src: list[list[int]], scale: float, angle_deg: float) -> list[list[int]]:
    """Inverse-map rotated & scaled pixel grid with crisp nearest-neighbor sampling."""
    sh = len(src)
    sw = len(src[0])
    scx = (sw - 1) * 0.5
    scy = (sh - 1) * 0.5

    rad = math.radians(angle_deg)
    ca = math.cos(rad)
    sa = math.sin(rad)

    # Compute tight bounding box of transformed corners
    corners = [(-scx, -scy), (scx, -scy), (-scx, scy), (scx, scy)]
    xs = [scale * (x * ca - y * sa) for x, y in corners]
    ys = [scale * (x * sa + y * ca) for x, y in corners]
    dw = max(8, int(math.ceil(max(xs) - min(xs))) + 2)
    dh = max(8, int(math.ceil(max(ys) - min(ys))) + 2)
    # Clamp to 64×64 max (4 pieces of 4×4 tiles)
    dw = min(dw, 64)
    dh = min(dh, 64)

    dcx = (dw - 1) * 0.5
    dcy = (dh - 1) * 0.5
    out = [[0] * dw for _ in range(dh)]

    inv_s = 1.0 / scale
    for y in range(dh):
        dy = (y - dcy) * inv_s
        for x in range(dw):
            dx = (x - dcx) * inv_s
            sx = int(round(dx * ca + dy * sa + scx))
            sy = int(round(-dx * sa + dy * ca + scy))
            if 0 <= sx < sw and 0 <= sy < sh:
                out[y][x] = src[sy][sx]
    return out


def _encode_metasprite(grid: list[list[int]]) -> bytes:
    """Encode a 4bpp pixel grid into Technocop's $00083C metasprite descriptor format.

    Pieces are partitioned into up to 4×4-tile (32×32 px) Genesis hardware sprites,
    omitting completely transparent blocks. Header stores (width, height) so the
    caller can center the sprite cleanly around its midpoint.
    """
    h = len(grid)
    w = len(grid[0])
    # Pad to multiples of 8
    tw_total = (w + 7) // 8
    th_total = (h + 7) // 8
    pw_px = tw_total * 8
    ph_px = th_total * 8
    ox = (pw_px - w) // 2
    oy = (ph_px - h) // 2

    padded = [[0] * pw_px for _ in range(ph_px)]
    for y in range(h):
        for x in range(w):
            padded[oy + y][ox + x] = grid[y][x]

    # Partition into chunks of at most 4 tiles wide × 4 tiles tall
    piece_defs: list[tuple[int, int, int, int, bytes]] = []
    for by in range(0, th_total, 4):
        pth = min(4, th_total - by)
        for bx in range(0, tw_total, 4):
            ptw = min(4, tw_total - bx)
            # Build column-major 4bpp tiles for this piece
            tile_bytes = bytearray()
            non_empty = False
            for tx in range(ptw):
                for ty in range(pth):
                    px0 = (bx + tx) * 8
                    py0 = (by + ty) * 8
                    for row in range(8):
                        r = padded[py0 + row]
                        for col in range(0, 8, 2):
                            c0 = r[px0 + col]
                            c1 = r[px0 + col + 1]
                            b = (c0 << 4) | c1
                            if b:
                                non_empty = True
                            tile_bytes.append(b)
            if non_empty:
                piece_defs.append((bx * 8, by * 8, ptw, pth, bytes(tile_bytes)))

    # Fallback: at least 1 piece
    if not piece_defs:
        piece_defs.append((0, 0, 1, 1, bytes(32)))

    out = bytearray()
    out += struct.pack(">HH", pw_px, ph_px)
    for idx, (dx, dy, ptw, pth, _) in enumerate(piece_defs):
        size_nibble = ((ptw - 1) << 2) | (pth - 1)
        if idx == len(piece_defs) - 1:
            size_nibble |= 0x80
        # Byte 0: size (+0x80 if last), Byte 1: hflip dx, Byte 2: normal dx, Byte 3: dy
        out += struct.pack(">BBbB", size_nibble, dx & 0xFF, dx, dy & 0xFF)
    for _, _, _, _, tile_bytes in piece_defs:
        out += tile_bytes
    return bytes(out)


def _build_sign_smash_sfx() -> bytes:
    """Synthesize a crisp metallic 'CLANG-WHIRRR!' SFX on SN76489 PSG (60 Hz).

    - Ch0 + Ch1: slightly detuned metallic ring (clang) that sweeps upward briefly
    - Ch3 (white noise): sharp initial impact crunch fading out
    """
    a = SIGN_SFX_ATTEN_OFFSET
    frames: list[list[int]] = []

    def cl(v: int) -> int:
        return min(15, v + a)

    # Frame 0: sharp metallic impact crunch + bright bell clang
    frames.append(
        psg_tone(0, 105) + psg_vol(0, 0, a)
        + psg_tone(1, 148) + psg_vol(1, 1, a)
        + psg_noise(white=True, rate=0) + psg_vol(3, 1, a)
    )
    # Frame 1: metallic ring + high overtone
    frames.append(
        psg_tone(0, 92) + psg_vol(0, 1, a)
        + psg_tone(1, 137) + psg_vol(1, 2, a)
        + psg_vol(3, 4, a)
    )
    # Frame 2-3: hollow post clang fading + noise decay
    frames.append(
        psg_tone(0, 118) + psg_vol(0, 3, a)
        + psg_tone(1, 165) + psg_vol(1, 4, a)
        + psg_vol(3, 8, a)
    )
    frames.append(
        psg_tone(0, 130) + psg_vol(0, 5, a)
        + psg_tone(1, 180) + psg_vol(1, 6, a)
        + psg_vol(3, 15)
    )
    # Frame 4-9: quick spinning 'whir-whir' flutter on Ch0 while Ch1 fades out
    spin_periods = [190, 155, 210, 165, 230, 180]
    spin_vols = [6, 5, 7, 6, 9, 11]
    for i, (per, vol) in enumerate(zip(spin_periods, spin_vols)):
        f = psg_tone(0, per) + psg_vol(0, vol, a)
        if i == 0:
            f += psg_vol(1, 15)
        frames.append(f)

    return encode_psg_script(frames)


def _build_moto_ram_sfx() -> bytes:
    """Synthesize a punchy heavy crunch + tumbling bike SFX on SN76489 PSG (60 Hz).

    Heavier than the roadside sign clang: deep white-noise crunch + low metallic thud
    followed by a quick spinning engine/metal flutter.
    """
    a = MOTO_SFX_ATTEN_OFFSET
    frames: list[list[int]] = []

    # Frames 0-2: heavy metallic crunch (lower noise rate=2 + low bass thud Ch0/Ch1)
    frames.append(
        psg_tone(0, 320) + psg_vol(0, 0, a)
        + psg_tone(1, 440) + psg_vol(1, 1, a)
        + psg_noise(white=True, rate=2) + psg_vol(3, 0, a)
    )
    frames.append(
        psg_tone(0, 260) + psg_vol(0, 1, a)
        + psg_tone(1, 380) + psg_vol(1, 2, a)
        + psg_noise(white=True, rate=1) + psg_vol(3, 1, a)
    )
    frames.append(
        psg_tone(0, 220) + psg_vol(0, 2, a)
        + psg_tone(1, 340) + psg_vol(1, 4, a)
        + psg_vol(3, 4, a)
    )
    frames.append(
        psg_tone(0, 290) + psg_vol(0, 4, a)
        + psg_vol(1, 8, a)
        + psg_vol(3, 7, a)
    )
    # Frames 4-10: tumbling metal/bike flutter fading out
    tumble_periods = [250, 200, 280, 215, 310, 240, 340]
    tumble_vols = [5, 4, 6, 5, 7, 9, 12]
    for i, (per, vol) in enumerate(zip(tumble_periods, tumble_vols)):
        f = psg_tone(0, per) + psg_vol(0, vol, a)
        if i == 0:
            f += psg_vol(1, 15) + psg_vol(3, 10, a)
        elif i == 1:
            f += psg_vol(3, 15)
        frames.append(f)

    return encode_psg_script(frames)


def _alloc_bytes(rom: RomImage, data: bytes, align: int = 2) -> int:
    addr = rom.alloc(len(data), align=align)
    rom.write_bytes(addr, data)
    return addr


def apply(rom: RomImage) -> None:
    # 1. Ensure shared 60 Hz SN76489 PSG SFX player is installed
    ensure_psg_player(rom)
    psg_ptr_addr = RAM_PSG_SFX_PTR
    sfx_addr = _alloc_bytes(rom, _build_sign_smash_sfx(), align=2)
    moto_sfx_addr = _alloc_bytes(rom, _build_moto_ram_sfx(), align=2)

    # 2. Generate 32 rotated & scaled sign metasprites ($00FD..$011C) +
    #    32 rotated & scaled motorcycle metasprites ($011D..$013C)
    sprite_ptrs: list[int] = []
    for src_grid, scales in (
        (_parse_sign_grid(), SIGN_SCALES),
        (_extract_moto_grid(rom), MOTO_SCALES),
    ):
        for scale in scales:
            for angle_idx in range(SIGN_ANGLES):
                angle_deg = angle_idx * (360.0 / SIGN_ANGLES)
                grid = _rotate_scale_grid(src_grid, scale, angle_deg)
                ms_bytes = _encode_metasprite(grid)
                ms_addr = _alloc_bytes(rom, ms_bytes, align=2)
                # High byte 0x40 = Palette 2 (same palette as native signs & motorcycles)
                sprite_ptrs.append(0x40000000 | (ms_addr & 0x00FFFFFF))

    # 3. Relocate driving sprite pointer table ($007D24, 253 entries) and append our 64 entries
    vanilla_tbl = rom.read_bytes(0x007D24, VANILLA_DRIVING_SPRITES * 4)
    new_tbl_bytes = bytearray(vanilla_tbl)
    for ptr in sprite_ptrs:
        new_tbl_bytes += struct.pack(">I", ptr)
    new_tbl_addr = _alloc_bytes(rom, bytes(new_tbl_bytes), align=4)

    # Update $033172: move.l #$00007D24, $ff0084.l -> move.l #new_tbl_addr, $ff0084.l
    rom.write_u32(0x033174, new_tbl_addr, expected=0x00007D24)

    # 4. Hook driving_init ($0255C4: clr.w $ff0032.l, reached via $0330B4/$0254B0 BEFORE
    #    driving_main_loop $033188 begins) to clear $FF2700..$FF273F (which overlaps the
    #    on-foot pickup pool $FF26F4..$FF2793). $0255CA/$0255D0 immediately reload a0/d7.
    clear_signs_cave = rom.alloc_asm(f"""
        clr.w   0x00FF0032.l
        lea     0x{FLYING_SIGN_RAM:08X}.l, a0
        moveq   #{MAX_FLYING_SIGNS * SLOT_SIZE // 4 - 1}, d7
    .clr_loop:
        clr.l   (a0)+
        dbra    d7, .clr_loop
        rts
    """)
    rom.patch_jsr(0x0255C4, clear_signs_cave, expected=bytes.fromhex("427900FF0032"))

    # 5. Hook roadside collision hit handler at $026F20
    # Vanilla at $026F20:
    #   0x026F20: 4A79 00FF172A   tst.w $ff172a.l
    #   0x026F26: 6600 2474       bne.w $2939c
    # Register state at $026F20:
    #   a0 = collided roadside object struct (+$00 z_rel, +$02 x_off, +$04 type_id)
    #   $FF16F8 = road_x + $87
    #   $FF1634 = car_x (word at $FF1634 = integer part)
    sign_hit_cave = rom.alloc_asm(f"""
        /* Check if collided roadside object is a sign (type == {SIGN_TYPE_ID}) */
        cmpi.w  #{SIGN_TYPE_ID}, 4(a0)
        beq.s   .hit_sign

        /* Not a sign (tree): run original $026F20..$026F29 crash path */
        tst.w   0x00FF172A.l
        bne.s   .ret_early
        jmp     0x00026F2A.l
    .ret_early:
        rts

    .hit_sign:
        /* Don't launch during recentering ($FF172A) */
        tst.w   0x00FF172A.l
        bne.s   .ret_early

        movem.l d0-d7/a0-a3, -(sp)

        /* Compute relative X of sign vs player car: d4 = x_off + $FF16F8 - car_x */
        move.w  2(a0), d4
        add.w   0x00FF16F8.l, d4
        sub.w   0x00FF1634.l, d4        /* <0 = left of car, >=0 = right of car */

        /* Project sign's current screen position via $028900 before despawning it */
        move.w  (a0), d0
        add.w   0x00FF1638.l, d0        /* world Z */
        move.w  2(a0), d6
        add.w   0x00FF16F8.l, d6        /* world X */
        moveq   #6, d7
        movem.l d4/a0, -(sp)
        jsr     0x00028900.l            /* returns d1=screen_x, d2=screen_y, d0=scale (<0 if clipped) */
        movem.l (sp)+, d4/a0
        tst.w   d0
        bge.s   .proj_ok
        /* Fallback screen pos near bumper if already past near plane */
        move.w  d4, d1
        asr.w   #1, d1
        addi.w  #128, d1
        move.w  #108, d2
        bra.s   .have_pos
    .proj_ok:
        /* Convert $028900 output to screen coords matching $02A97C (+32 X, +16 Y, -14 half-height) */
        addi.w  #32, d1
        addi.w  #2, d2
    .have_pos:
        /* Clamp initial Y into visible driving viewport (60..112) */
        cmpi.w  #60, d2
        bge.s   .y_min_ok
        move.w  #60, d2
    .y_min_ok:
        cmpi.w  #112, d2
        ble.s   .y_max_ok
        move.w  #112, d2
    .y_max_ok:

        /* Immediately hide & mark planted roadside sign for native despawn at $026C76 */
        move.w  #0xFF80, (a0)

        /* Find a free flying-sign slot (or overwrite slot 0 if all full) */
        lea     0x{FLYING_SIGN_RAM:08X}.l, a1
        moveq   #{MAX_FLYING_SIGNS - 1}, d3
    .find_slot:
        tst.w   (a1)
        beq.s   .got_slot
        lea     {SLOT_SIZE}(a1), a1
        dbra    d3, .find_slot
        lea     0x{FLYING_SIGN_RAM:08X}.l, a1

    .got_slot:
        move.w  #1, 0(a1)               /* active / age = 1 */
        move.w  d1, 2(a1)               /* center X */
        move.w  d2, 4(a1)               /* center Y */

        /* Outward VX & spin direction based on which side of the car struck the sign */
        tst.w   d4
        blt.s   .hit_left
        /* Struck on right side: drift right, spin clockwise (+1) */
        move.w  #{LAUNCH_VX_BASE}, d5
        move.w  #1, d6
        bra.s   .set_vel
    .hit_left:
        /* Struck on left side: drift left, spin counter-clockwise (-1) */
        move.w  #{-LAUNCH_VX_BASE}, d5
        move.w  #-1, d6
    .set_vel:
        /* Add a bit of extra outward push proportional to impact offset (d4 >> 4) */
        move.w  d4, d3
        asr.w   #4, d3
        add.w   d3, d5
        /* Clamp VX to [-12, +12] */
        cmpi.w  #-12, d5
        bge.s   .vx_min_ok
        move.w  #-12, d5
    .vx_min_ok:
        cmpi.w  #12, d5
        ble.s   .vx_max_ok
        move.w  #12, d5
    .vx_max_ok:
        move.w  d5, 6(a1)               /* vx */
        move.w  #{LAUNCH_VY}, 8(a1)     /* vy */
        clr.w   10(a1)                  /* angle = 0 (starts upright!) */
        move.w  d6, 12(a1)              /* spin_dir (+1 or -1) */
        move.w  #{SIGN_SPRITE_BASE}, 14(a1) /* sprite_base = signs ($00FD) */

        /* Trigger metallic PSG "CLANG-WHIRRR!" SFX */
        move.l  #0x{sfx_addr:08X}, 0x{psg_ptr_addr:08X}.l

        movem.l (sp)+, d0-d7/a0-a3
        rts
    """)
    rom.patch_jmp(
        0x026F20,
        sign_hit_cave,
        expected=bytes.fromhex("4A7900FF172A"),
    )

    # 5b. Hook vehicle collision hit handler at $02697C (driving_car_collision)
    # Vanilla at $02697C:
    #   0x02697C: 33FC 0001 00FF 1664   move.w #$1, $ff1664.l  (8 bytes)
    # Register state at $02697C:
    #   a0 = &driving_car_active[slot + 1] (so -2(a0) is this vehicle's active flag!)
    #   a1 = &driving_car_structs[slot]    ((a1) = type_id, 2(a1) = X 16.16, 6(a1) = Z 16.16)
    #   a2 = &$02957E[type_id * 16]
    #   d6, d7 = outer loop offset & counter (must be preserved when returning to $0267EA!)
    moto_hit_cave = rom.alloc_asm(f"""
        /* Check if collided vehicle is a motorcycle enemy (type == {MOTO_TYPE_ID}) */
        cmpi.w  #{MOTO_TYPE_ID}, (a1)
        beq.s   .hit_moto

        /* Not a motorcycle (car/truck): run original $02697C collision path */
        move.w  #1, 0x00FF1664.l
        jmp     0x00026984.l

    .hit_moto:
        movem.l d0-d7/a0-a3, -(sp)

        /* Compute relative X vs player car: d4 = moto_x - car_x */
        move.w  2(a1), d4
        sub.w   0x00FF1634.l, d4

        /* Project motorcycle's current screen position via $028900 before despawning */
        move.w  6(a1), d0               /* world Z */
        move.w  2(a1), d6               /* world X */
        move.w  (a2), d7                /* scale count (10) */
        movem.l d4/a0-a1, -(sp)
        jsr     0x00028900.l            /* returns d1=screen_x, d2=screen_y, d0=scale */
        movem.l (sp)+, d4/a0-a1
        tst.w   d0
        bge.s   .m_proj_ok
        move.w  d4, d1
        asr.w   #1, d1
        addi.w  #128, d1
        move.w  #108, d2
        bra.s   .m_have_pos
    .m_proj_ok:
        addi.w  #32, d1
        addi.w  #2, d2
    .m_have_pos:
        cmpi.w  #60, d2
        bge.s   .m_ymin_ok
        move.w  #60, d2
    .m_ymin_ok:
        cmpi.w  #112, d2
        ble.s   .m_ymax_ok
        move.w  #112, d2
    .m_ymax_ok:

        /* Immediately despawn motorcycle from active traffic array (-2(a0) in $FF181A) */
        clr.w   -2(a0)

        /* Award standard motorcycle destruction score (+5 -> $FF1712, matching $02A1AE[1]),
           skipping if already exploding ($18(a1) > $5A) so cannon+ram never double-scores */
        cmpi.w  #0x005A, 0x18(a1)
        bgt.s   .m_score_done
        addi.w  #{MOTO_RAM_SCORE}, 0x00FF1712.l
    .m_score_done:

        /* Light penalty for ramming a motorcycle:
           1) Damage: -{MOTO_RAM_DAMAGE} HP (clamped >= 1 if $FF0022 != 0 during pull-over) */
        subi.w  #{MOTO_RAM_DAMAGE}, 0x00FF1704.l
        tst.w   0x00FF0022.l
        beq.s   .m_hp_done
        tst.w   0x00FF1704.l
        bgt.s   .m_hp_done
        move.w  #1, 0x00FF1704.l
    .m_hp_done:

        /* 2) Speed slowdown: -25% Z-speed ($FF1648) & RPM ($FF163C), and sync $FF164C
              so $026D32's sudden-decel check never false-triggers a spinout! */
        move.l  0x00FF1648.l, d0
        move.l  d0, d3
        asr.l   #{MOTO_SPEED_SLOW_SHIFT}, d3
        sub.l   d3, d0
        bge.s   .m_spd_ok
        moveq   #0, d0
    .m_spd_ok:
        move.l  d0, 0x00FF1648.l
        move.l  d0, 0x00FF164C.l

        move.w  0x00FF163C.l, d0
        move.w  d0, d3
        lsr.w   #{MOTO_SPEED_SLOW_SHIFT}, d3
        sub.w   d3, d0
        move.w  d0, 0x00FF163C.l

        /* Allocate a flying-object slot in $FF2700..$FF273F */
        lea     0x{FLYING_SIGN_RAM:08X}.l, a3
        moveq   #{MAX_FLYING_SIGNS - 1}, d3
    .m_find_slot:
        tst.w   (a3)
        beq.s   .m_got_slot
        lea     {SLOT_SIZE}(a3), a3
        dbra    d3, .m_find_slot
        lea     0x{FLYING_SIGN_RAM:08X}.l, a3

    .m_got_slot:
        move.w  #1, 0(a3)               /* active / age = 1 */
        move.w  d1, 2(a3)               /* center X */
        move.w  d2, 4(a3)               /* center Y */

        tst.w   d4
        blt.s   .m_hit_left
        move.w  #{LAUNCH_VX_BASE}, d5
        move.w  #1, d6
        bra.s   .m_set_vel
    .m_hit_left:
        move.w  #{-LAUNCH_VX_BASE}, d5
        move.w  #-1, d6
    .m_set_vel:
        move.w  d4, d3
        asr.w   #4, d3
        add.w   d3, d5
        cmpi.w  #-12, d5
        bge.s   .m_vx_min
        move.w  #-12, d5
    .m_vx_min:
        cmpi.w  #12, d5
        ble.s   .m_vx_max
        move.w  #12, d5
    .m_vx_max:
        move.w  d5, 6(a3)               /* vx */
        move.w  #{MOTO_LAUNCH_VY}, 8(a3) /* vy */
        clr.w   10(a3)                  /* angle = 0 */
        move.w  d6, 12(a3)              /* spin_dir (+1 or -1) */
        move.w  #{MOTO_SPRITE_BASE}, 14(a3) /* sprite_base = motorcycles ($011D) */

        /* Play heavier metallic crunch + bike tumble PSG SFX */
        move.l  #0x{moto_sfx_addr:08X}, 0x{psg_ptr_addr:08X}.l

        movem.l (sp)+, d0-d7/a0-a3
        jmp     0x000267EA.l
    """)
    rom.patch_jmp(
        0x02697C,
        moto_hit_cave,
        expected=bytes.fromhex("33FC000100FF"),
    )
    rom.nop_range(0x026982, 0x026984, expected=bytes.fromhex("1664"))

    # 6. Hook driving render loop at $033270 (right after $027EC8 road/car draw,
    #    before $028CE0 banners and $025A16 HUD) to update & draw flying signs.
    #    Because $0009BC reverses the SAT, emitting here puts flying signs IN FRONT
    #    of the VMAX and road, and BEHIND the dashboard/HUD/banners!
    draw_signs_cave = rom.alloc_asm(f"""
        movem.l d0-d7/a0-a6, -(sp)

        /* Save driving clip bounds & relax right/top bounds so large flying signs
           don't prematurely clip near the screen edges */
        move.w  0x00FF0076.l, -(sp)
        move.w  0x00FF0078.l, -(sp)
        move.w  0x00FF007A.l, -(sp)
        move.w  0x00FF007C.l, -(sp)
        move.w  #0x0060, 0x00FF0076.l   /* X min = -32 */
        move.w  #0x01C0, 0x00FF0078.l   /* X max = 320 */
        move.w  #0x0040, 0x00FF007A.l   /* Y min = -64 */
        move.w  #0x0108, 0x00FF007C.l   /* Y max = 136 (above dashboard) */

        lea     0x{FLYING_SIGN_RAM:08X}.l, a3
        moveq   #{MAX_FLYING_SIGNS - 1}, d7

    .slot_loop:
        move.w  0(a3), d4               /* age (0 = inactive) */
        beq.w   .next_slot

        /* Compute scale index 0..3 from age >> 1 (tick 1=0, 2-3=1, 4-5=2, 6+=3) */
        move.w  d4, d0
        lsr.w   #1, d0
        cmpi.w  #3, d0
        ble.s   .scale_ok
        moveq   #3, d0
    .scale_ok:
        lsl.w   #3, d0                  /* scale * 8 */
        move.w  10(a3), d1              /* angle 0..7 */
        andi.w  #7, d1
        add.w   d1, d0
        add.w   14(a3), d0              /* sprite_id = sprite_base + scale*8 + angle */

        /* Defensive bounds guard: only allow custom flying sprite IDs ($00FD..$013C) */
        cmpi.w  #{SIGN_SPRITE_BASE}, d0
        blo.w   .kill_slot
        cmpi.w  #{MOTO_SPRITE_BASE + 32}, d0
        bhs.w   .kill_slot

        /* Look up metasprite (w, h) to center it at (x, y) */
        movea.l 0x00FF0084.l, a2
        move.w  d0, d3
        lsl.w   #2, d3
        move.l  (a2, d3.w), d3
        andi.l  #0x00FFFFFF, d3
        movea.l d3, a2
        move.w  0(a2), d5               /* width */
        move.w  2(a2), d6               /* height */
        lsr.w   #1, d5                  /* half_w */
        lsr.w   #1, d6                  /* half_h */

        move.w  2(a3), d1               /* center X */
        sub.w   d5, d1                  /* top-left X */
        move.w  4(a3), d2               /* center Y */
        sub.w   d6, d2                  /* top-left Y */

        /* Draw metasprite using top-left anchor ($FF0074 = $FF) */
        move.w  #0x00FF, 0x00FF0074.l
        movem.l d4/d7/a3, -(sp)
        jsr     0x0000083C.l
        movem.l (sp)+, d4/d7/a3
        clr.w   0x00FF0074.l

        /* Advance flying sign physics */
        move.w  6(a3), d0               /* vx */
        add.w   d0, 2(a3)               /* x += vx */
        move.w  8(a3), d0               /* vy */
        add.w   d0, 4(a3)               /* y += vy */
        addi.w  #{GRAVITY_Y}, 8(a3)     /* vy += gravity */

        move.w  12(a3), d0              /* spin_dir */
        add.w   d0, 10(a3)              /* angle += spin_dir */
        andi.w  #7, 10(a3)

        addq.w  #1, 0(a3)               /* age++ */

        /* Despawn if expired or off-screen */
        cmpi.w  #{MAX_LIFE_TICKS}, 0(a3)
        bgt.s   .kill_slot
        cmpi.w  #-48, 4(a3)
        blt.s   .kill_slot
        cmpi.w  #-48, 2(a3)
        blt.s   .kill_slot
        cmpi.w  #368, 2(a3)
        ble.s   .next_slot
    .kill_slot:
        clr.w   0(a3)

    .next_slot:
        lea     {SLOT_SIZE}(a3), a3
        dbra    d7, .slot_loop

        /* Restore driving clip bounds */
        move.w  (sp)+, 0x00FF007C.l
        move.w  (sp)+, 0x00FF007A.l
        move.w  (sp)+, 0x00FF0078.l
        move.w  (sp)+, 0x00FF0076.l

        movem.l (sp)+, d0-d7/a0-a6
        jmp     0x00028CE0.l
    """)
    rom.patch_jsr(
        0x033270,
        draw_signs_cave,
        expected=bytes.fromhex("4EB900028CE0"),
    )
