"""
patches/stage2_boss_behavior.py — Stage 2 Boss (Magician) Pre-Poof Arm-Lift Animation & Always-Face-Player.

Vanilla behavior ($03066E-$030886):
  1. The Stage 2 Magician boss is drawn from a 41x56 body sprite (`raw $00F5` / `full $015E`,
     ROM `$036362`, Palette 3 right-facing) plus a separate back-arm overlay (`$031CF8`):
       - `$30(a1) == 0`: `raw $00F7` (`full $0160`, 9x21 at `dx=4, dy=16`) — arm down at side
       - `$30(a1) == 1`: `raw $00F6` (`full $015F`, 16x20 at `dx=7, dy=5`) — arm touching hat
     However, `$030748` only switches `$30(a1)` from `0` to `1` at `$19(a1) == $2D` — literally
     1 tick (67 ms) before the smoke cloud immediately erupts at `$2E` and hides him! As a result,
     he appears to stand stock-still before vanishing in smoke.
  2. All three sprites use `flags = 0x60` (always facing right), so whenever he teleports to the
     right side of the room (`X = $BE`) or Technocop stands to his left, he looks away from the player.

Patched behavior:
  1. Appends 5 entries to the shared relocated on-foot sprite pointer table (`tools/onfoot_sprites.py`):
       - H-flipped (`0x68`) copies of native body `$036362` and native resting arm `$03677A`
         (zero extra tile data — native descriptors already contain valid `dx_hflip` offsets!)
       - Custom 4bpp Palette 3 mid-lift (`16x22`, `dx=-1, dy=5`) and raised-high (`16x26`, `dx=1, dy=-4`)
         spell-casting arm sprites in both right-facing (`0x60`) and H-flipped left-facing (`0x68`) entries.
  2. Hooks `$03073C..$030757` (28 bytes) to drive a clean 3-stage arm animation in `$30(a1)`:
       - `$19(a1) < $24` (0..35): `$30(a1) = 0` (arm down at side; resets cleanly on reappear!)
       - `$19(a1) == $24..$25` (2 ticks = 0.13s): `$30(a1) = 1` (mid-lift transition)
       - `$19(a1) >= $26` (8 ticks = 0.53s clear cast before `$2E` smoke + held during smoke build
         `$2E..$33` until vanish at `$34`): `$30(a1) = 2` (arm lifted high casting his teleport spell)
  3. Hooks body draw (`$03078C..$030799`) and arm draw (`$0307D4..$0307F7`) to compare `player_x`
     (`$FF1764`) against `boss_x + 6` (`d1 + 6`), dynamically rendering left-facing H-flipped
     sprites (with mirrored arm `dx = 41 - dx_right - arm_w`) when the player is to his left and
     right-facing sprites when the player is to his right.

Cross-references: docs/MEMORY_MAP.md ($00083C, $03066E, $03073C, $03078C, $0307D4, $030DD6,
$031CF8, $065272, $FF1764).
"""

from __future__ import annotations

from tools.onfoot_sprites import append_onfoot_sprite, pack_metasprite
from tools.rom_lib import RomImage

NAME = "Stage 2 Boss Animation & Always-Face-Player"
DESCRIPTION = (
    "Gives the Stage 2 boss a smooth arm-lift spell-casting animation before vanishing "
    "in smoke (returning to regular pose on reappear) and keeps him always facing Technocop."
)

# ---------------------------------------------------------------------------
# Tunable timing constants ($19(a1) cycle: $06..$0C & $1C..$2D visible before $2E smoke)
# ---------------------------------------------------------------------------
ARM_MID_TICK = 0x24   # $19(a1) tick to begin lifting arm (2 ticks of mid-lift: $24..$25)
ARM_HIGH_TICK = 0x26  # $19(a1) tick to hold arm high (8 ticks before $2E smoke + during smoke)

# Native Stage 2 boss sprite descriptor addresses in ROM (from $065272)
BODY_DESC_ADDR = 0x036362      # raw $00F5 / full $015E (41x56)
ARM_DOWN_DESC_ADDR = 0x03677A  # raw $00F7 / full $0160 (9x21)
BODY_WIDTH = 41

# Native raw sprite IDs (right-facing)
RAW_BODY_R = 0x00F5
RAW_ARM_DOWN_R = 0x00F7

# Right-facing arm offsets relative to body (dx, dy); left-facing dx = BODY_WIDTH - dx - w
ARM_DOWN_W, ARM_DOWN_DX_R, ARM_DOWN_DY = 9, 4, 16
ARM_MID_W, ARM_MID_DX_R, ARM_MID_DY = 16, -1, 5
ARM_HIGH_W, ARM_HIGH_DX_R, ARM_HIGH_DY = 16, 1, -4

# Custom 4bpp Palette 3 mid-lift arm (16x22): elbow out, forearm & open hand lifting upward
_ARM_MID_ART = (
    "................",
    "..88.88.........",
    ".8988988........",
    ".8999998........",
    ".8A999A8........",
    "..8AA9A8........",
    "..888888........",
    "..888888........",
    "...8BA998.......",
    "...8BA99A8......",
    "...8BA99A8......",
    "...8BA99AA8.88..",
    "...8BAA99AA8BB8.",
    "....8BAA999A9A8.",
    ".....8BBAA999A8.",
    "......88BBAA9B8.",
    "........88BBB8..",
    "..........888...",
    "................",
    "................",
    "................",
    "................",
)

# Custom 4bpp Palette 3 raised-high spell-casting arm (16x26): lifted high above top hat
_ARM_HIGH_ART = (
    "...88.88........",
    "..8988988.......",
    "..8999998.......",
    ".88A999A8.......",
    ".89A999A8.......",
    "..8AA99A8.......",
    "...888888.......",
    "...888888.......",
    "...888888.......",
    "...8BA998.......",
    "...8BA99A8......",
    "...8BA99A8......",
    "...8BA99A8......",
    "...8BA99A8......",
    "...8BA99A8......",
    "...8BA99AA8.....",
    "...8BAA99A8.....",
    "....8BA99AA8....",
    "....8BAA99AA8...",
    ".....8BAA99AA8..",
    "......8BAA99A8..",
    ".......8BBAA9B8.",
    "........8BBABB8.",
    ".........88888..",
    "................",
    "................",
)


def _art_to_grid(rows: tuple[str, ...]) -> list[list[int]]:
    return [[0 if ch == "." else int(ch, 16) for ch in row] for row in rows]


def apply(rom: RomImage) -> None:
    # 1. Pack & allocate the 2 custom arm metasprite blobs
    arm_mid_blob = pack_metasprite(_art_to_grid(_ARM_MID_ART))
    arm_mid_addr = rom.alloc(len(arm_mid_blob), align=2)
    rom.write_bytes(arm_mid_addr, arm_mid_blob)

    arm_high_blob = pack_metasprite(_art_to_grid(_ARM_HIGH_ART))
    arm_high_addr = rom.alloc(len(arm_high_blob), align=2)
    rom.write_bytes(arm_high_addr, arm_high_blob)

    # 2. Register H-flipped native sprites + right/left custom arm sprites in shared table
    raw_body_l = append_onfoot_sprite(rom, 0x68, BODY_DESC_ADDR)
    raw_arm_down_l = append_onfoot_sprite(rom, 0x68, ARM_DOWN_DESC_ADDR)
    raw_arm_mid_r = append_onfoot_sprite(rom, 0x60, arm_mid_addr)
    raw_arm_mid_l = append_onfoot_sprite(rom, 0x68, arm_mid_addr)
    raw_arm_high_r = append_onfoot_sprite(rom, 0x60, arm_high_addr)
    raw_arm_high_l = append_onfoot_sprite(rom, 0x68, arm_high_addr)

    # Precompute mirrored left-facing arm X offsets (BODY_WIDTH - dx_r - arm_w)
    arm_down_dx_l = BODY_WIDTH - ARM_DOWN_DX_R - ARM_DOWN_W  # 28
    arm_mid_dx_l = BODY_WIDTH - ARM_MID_DX_R - ARM_MID_W     # 26
    arm_high_dx_l = BODY_WIDTH - ARM_HIGH_DX_R - ARM_HIGH_W  # 24

    # 3. Hook $03073C..$030757 (28 bytes): 3-stage arm-lift pose selector in $30(a1)
    #    Live: a1 = enemy struct. Clobber-safe: d0 (reloaded before use).
    pose_cave = rom.alloc_asm(f"""
        moveq   #0, d0
        cmpi.b  #0x{ARM_MID_TICK:02X}, 0x19(a1)
        blt.b   .set_pose
        moveq   #1, d0
        cmpi.b  #0x{ARM_HIGH_TICK:02X}, 0x19(a1)
        blt.b   .set_pose
        moveq   #2, d0
    .set_pose:
        move.w  d0, 0x30(a1)
        rts
    """)
    expected_pose = bytes.fromhex(
        "4A290019"          # tst.b   $19(a1)
        "66000006"          # bne.w   $30748
        "42690030"          # clr.w   $30(a1)
        "0C29002D0019"      # cmpi.b  #$2d, $19(a1)
        "66000008"          # bne.w   $30758
        "337C00010030"      # move.w  #$1, $30(a1)
    )
    rom.patch_jsr(0x03073C, pose_cave, expected=expected_pose[:6])
    rom.nop_range(0x030742, 0x030758, expected=expected_pose[6:])

    # 4. Hook $03078C..$030799 (14 bytes): draw boss body facing Technocop
    #    Live: d1 = boss screen X, d2 = boss screen Y (restored from stack at $03079A).
    body_draw_cave = rom.alloc_asm(f"""
        move.w  #0x{RAW_BODY_R:04X}, d0
        move.w  d1, d7
        addq.w  #6, d7
        cmp.w   0x00FF1764.l, d7
        ble.b   .draw_body
        move.w  #0x{raw_body_l:04X}, d0
    .draw_body:
        subq.w  #5, d2
        jmp     0x00030DD6.l
    """)
    expected_body = bytes.fromhex(
        "303C00F5"          # move.w  #$f5, d0
        "04420005"          # subi.w  #$5, d2
        "4EB900030DD6"      # jsr     $30dd6.l
    )
    rom.patch_jsr(0x03078C, body_draw_cave, expected=expected_body[:6])
    rom.nop_range(0x030792, 0x03079A, expected=expected_body[6:])

    # 5. Hook $0307D4..$0307F7 (36 bytes): draw boss arm overlay matching pose $30(a1) & facing
    #    Live: a1 = enemy struct, d1 = boss screen X, d2 = boss screen Y (restored at $0307F8).
    #    Table layout: 6 entries x 6 bytes (sid.w, dx.w, dy.w):
    #      [0..2] facing right: down, mid, high
    #      [3..5] facing left:  down, mid, high
    arm_draw_cave = rom.alloc_asm(f"""
        move.w  0x30(a1), d7
        cmpi.w  #2, d7
        ble.b   .pose_ok
        moveq   #2, d7
    .pose_ok:
        /* Face left if player_x ($FF1764) < boss_x + 6 */
        move.w  d1, d0
        addq.w  #6, d0
        cmp.w   0x00FF1764.l, d0
        ble.b   .facing_right
        addq.w  #3, d7
    .facing_right:
        /* d7 = d7 * 6 */
        add.w   d7, d7
        move.w  d7, d0
        add.w   d7, d7
        add.w   d0, d7
        lea     .arm_table(pc), a6
        move.w  0(a6, d7.w), d0
        add.w   2(a6, d7.w), d1
        add.w   4(a6, d7.w), d2
        subq.w  #5, d2
        jmp     0x00030DD6.l

    .arm_table:
        /* Facing right: down, mid-lift, raised-high */
        .word   0x{RAW_ARM_DOWN_R:04X}, {ARM_DOWN_DX_R}, {ARM_DOWN_DY}
        .word   0x{raw_arm_mid_r:04X}, {ARM_MID_DX_R}, {ARM_MID_DY}
        .word   0x{raw_arm_high_r:04X}, {ARM_HIGH_DX_R}, {ARM_HIGH_DY}
        /* Facing left (H-flipped): down, mid-lift, raised-high */
        .word   0x{raw_arm_down_l:04X}, {arm_down_dx_l}, {ARM_DOWN_DY}
        .word   0x{raw_arm_mid_l:04X}, {arm_mid_dx_l}, {ARM_MID_DY}
        .word   0x{raw_arm_high_l:04X}, {arm_high_dx_l}, {ARM_HIGH_DY}
    """)
    expected_arm = bytes.fromhex(
        "4DF900031CF8"      # lea.l   $31cf8.l, a6
        "3E290030"          # move.w  $30(a1), d7
        "67000004"          # beq.w   $307e4
        "5C8E"              # addq.l  #$6, a6
        "3016"              # move.w  (a6), d0
        "D26E0002"          # add.w   $2(a6), d1
        "D46E0004"          # add.w   $4(a6), d2
        "04420005"          # subi.w  #$5, d2
        "4EB900030DD6"      # jsr     $30dd6.l
    )
    rom.patch_jsr(0x0307D4, arm_draw_cave, expected=expected_arm[:6])
    rom.nop_range(0x0307DA, 0x0307F8, expected=expected_arm[6:])
