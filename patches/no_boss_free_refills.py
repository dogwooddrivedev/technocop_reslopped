"""
patches/no_boss_free_refills.py — Configurable boss-defeat +1 life (with banner & 6+ yellow pip) & no boss-spawn heal.

Vanilla behavior:
  1. On every non-escape boss defeat (both ordered `$02FDA0` and wrong-method `$02FDF8`),
     `$02FDAA` (`boss_defeat_reward`) silently increments `$FF2628` (`player_lives`, capped
     at 5) with no `+1 LIFE` text or sound cue (`$02FDBA..$02FDCB`), masking lost lives
     across stages and making subsequent deaths look like a pip wasn't removed.
  2. When a stage boss spawns (`$02B582`), `$02B59C` silently writes `$90` (full HP) to
     `$FF25AE` (`player_health`) without even calling `$02B072` (`onfoot_draw_health_bar`),
     causing the HUD health bar to desync and jump upward on the next hit.

Patched behavior:
  1. Hooks `$02FDBA..$02FDCC` (18 bytes) to gate the boss-defeat `+1` life on the
     in-game Options Menu setting `EARN LIVES: OFF | ON` (`$FF002C`, default `0 = OFF`):
     - When `OFF` (`$FF002C == 0`): `$02FDAA` still awards Stage 4+ nukes (`$02FDB4`) and
       refills VMAX car health (`$02FDCC`), but does not grant an extra life.
     - When `ON` (`$FF002C != 0`) and `$FF2628 < 98`: increments `$FF2628` by 1 (allowing
       6+ lives to accumulate) and swaps the boss defeat banner string pointer in `a0`
       (consumed right after by `$02FE1E` -> `$028E54`) to a 5-line variant appending
       `"EXTRA LIFE EARNED"`.
  2. Adds a 6+ lives yellow indicator on the rightmost Wrist HUD life pip (`$FB12`):
     - Repurposes Palette 0 index 14 (`$040EAE`: `$0008` -> `$00EE` bright yellow),
       remapping the few `$0008` dark-red cuff nibbles in the decompressed Wrist HUD
       tileset (`$03FBD2` -> `$FF2E5A` at `$03337C`) to index 13 (`$000A` dark red),
       and uploads a matching yellow-pip tile (`$06F8`) into free VRAM `$DF00`.
     - Replaces `$02F852` (`draw_lives_pips`) so every redraw writes all 5 pips
       (`$FB02..$FB12`) cleanly from `$FF2628`:
         * `< 5` lives: lit pips red (`$86AD`), lost pips dark (`$86AE`)
         * `5` lives: all 5 pips red (`$86AD`)
         * `6+` lives: pips 1–4 red (`$86AD`), rightmost pip yellow (`$86F8`)
       Because `$FF25CE` caches the exact `$FF2628` count (and resets to `$63` on every
       stage/building init at `$02AEB6`), any transition (`5->6->5->4->5->6` or across
       stages) immediately redraws all 5 pips with zero stale state.
  3. NOPs `$02B59C..$02B5A4` (8 bytes) so spawning a boss preserves Technocop's current
     health (`$FF25AE`) and keeps the HUD health bar in sync.

Cross-references: docs/MEMORY_MAP.md ($028E54, $02AEB6, $02B582, $02F820, $02F84C,
$02FD06, $02FDAA, $032CC2, $032D0E, $032D5A, $032DA6, $03337C, $040E92, $FF002C,
$FF25AE, $FF25CE, $FF2628).
"""

from tools.rom_lib import RomImage

NAME = "Boss Defeat Life Option, 6+ Yellow Pip & No Spawn Heal"
DESCRIPTION = (
    "Gates boss-defeat +1 life on the Options Menu (Earn Lives: Off | On, default Off), "
    "adds 'EXTRA LIFE EARNED' to the boss defeat message when awarded, turns the rightmost "
    "life pip yellow at 6+ lives, and removes the silent full-health refill on boss spawn."
)

# Runtime option word in unused low RAM (set by options_menu.py)
RAM_OPT_EARN_LIVES = 0x00FF002C  # word: 0=Off (default), 1=On

# Cap strictly below $63 (99), which vanilla uses as the $FF25CE dirty-redraw sentinel at $02AEB6
MAX_EARNED_LIVES = 98

# Free VRAM tile for the yellow rightmost life pip (between portrait $DB5F and Plane B $E000)
YELLOW_PIP_VRAM_ADDR = 0xDF00
YELLOW_PIP_TILE_IDX = YELLOW_PIP_VRAM_ADDR // 32  # 0x06F8
YELLOW_PIP_NT_WORD = 0x8000 | YELLOW_PIP_TILE_IDX  # 0x86F8 (Priority=1, Pal=0)
YELLOW_PIP_VDP_CMD = ((0x4000 | (YELLOW_PIP_VRAM_ADDR & 0x3FFF)) << 16) | (
    (YELLOW_PIP_VRAM_ADDR >> 14) & 3
)  # 0x5F000003
YELLOW_CRAM_COLOR = 0x00EE  # Genesis 0BGR bright yellow (Palette 0 index 14)

# Vanilla boss-defeat banner strings (null-terminated, 24 chars/line) passed in a0 to $02FDAA -> $028E54
BOSS_BANNER_ADDRS = (
    0x032CC2,  # PROMOTION GRANTED / NEW RANKING / <rank> / 50,000 PTS
    0x032D0E,  # FINAL PROMOTION GRANTED / NEW RANKING / <rank> / 100,000 PTS
    0x032D5A,  # PROMOTION DENIED / CURRENT RANK / <rank> / 50,000 PTS (arrived late)
    0x032DA6,  # PROMOTION DENIED / CURRENT RANK / <rank> / 25,000 PTS (wrong method)
)

# Centered 24-char 5th line appended when an extra life is awarded (3 left, 17 text, 4 right)
EXTRA_LIFE_LINE = b"\x01   EXTRA LIFE EARNED    \x00"

# Toggles
GATE_BOSS_EXTRA_LIFE = True
REMOVE_BOSS_SPAWN_HEAL = True


def _alloc_extra_life_banners(rom: RomImage) -> list[tuple[int, int]]:
    """Duplicate each vanilla 4-line boss defeat banner with the 5th 'EXTRA LIFE EARNED' line."""
    pairs: list[tuple[int, int]] = []
    for orig_addr in BOSS_BANNER_ADDRS:
        nul = rom.data.find(0, orig_addr, orig_addr + 128)
        assert nul != -1, f"Missing NUL terminator for boss banner at 0x{orig_addr:06X}"
        extended = bytes(rom.data[orig_addr:nul]) + EXTRA_LIFE_LINE
        new_addr = rom.alloc(len(extended), align=2)
        rom.write_bytes(new_addr, extended)
        pairs.append((orig_addr, new_addr))
    return pairs


def _build_yellow_pip_tile(rom: RomImage) -> bytes:
    """Clone vanilla lit-pip tile $06AD ($040B8A), replacing red index 0xC with yellow index 0xE."""
    orig = bytes(rom.data[0x040A6A + 0x120 : 0x040A6A + 0x140])
    assert orig[:12] == b"\xCC" * 12, f"Unexpected $06AD pip tile header: {orig[:12].hex()}"
    return (b"\xEE" * 12) + orig[12:]


def apply(rom: RomImage) -> None:
    if GATE_BOSS_EXTRA_LIFE:
        # 1. Conditional +1 life (up to MAX_EARNED_LIVES) + 5-line 'EXTRA LIFE EARNED' banner
        banner_pairs = _alloc_extra_life_banners(rom)
        swap_branches = []
        for idx, (orig_addr, new_addr) in enumerate(banner_pairs):
            swap_branches.append(
                f"        cmpa.l  #0x{orig_addr:08X}, a0\n"
                f"        bne.b   .chk_{idx + 1}\n"
                f"        lea.l   0x{new_addr:08X}.l, a0\n"
                f"        rts\n"
                f"    .chk_{idx + 1}:"
            )

        earn_life_cave = rom.alloc_asm(
            f"""
        /* Check Options Menu 'EARN LIVES' ($FF002C: 0=Off, 1=On) */
        tst.w   0x{RAM_OPT_EARN_LIVES:08X}.l
        beq.b   .done

        /* Award +1 life (capped below $63 dirty-redraw sentinel) */
        cmpi.w  #{MAX_EARNED_LIVES}, 0x00FF2628.l
        bge.b   .done
        addq.w  #1, 0x00FF2628.l

        /* Swap boss defeat banner in a0 to the 5-line 'EXTRA LIFE EARNED' variant */
{chr(10).join(swap_branches)}
    .done:
        rts
"""
        )

        # $02FDBA..$02FDCC (18 bytes): cmpi.w #$5, $ff2628.l; bge.w $2fdcc; addq.w #$1, $ff2628.l
        rom.patch_jsr(
            0x02FDBA,
            earn_life_cave,
            expected=bytes.fromhex("0C79000500FF"),
        )
        rom.nop_range(
            0x02FDC0,
            0x02FDCC,
            expected=bytes.fromhex("26286C000008527900FF2628"),
        )

        # 2. Palette 0 index 14 ($040EAE): $0008 (dark red) -> $00EE (bright yellow)
        rom.write_u16(0x040EAE, YELLOW_CRAM_COLOR, expected=0x0008)

        # 3. Allocate yellow pip 4bpp tile and upload it alongside remapping Wrist HUD index 14->13
        yellow_tile = _build_yellow_pip_tile(rom)
        yellow_tile_addr = rom.alloc(len(yellow_tile), align=2)
        rom.write_bytes(yellow_tile_addr, yellow_tile)

        # Hook $03337C (right after $03FBD2 decompresses into $FF2E5A with byte length in d0)
        hud_tile_prep_cave = rom.alloc_asm(
            f"""
        movem.l d0-d3/a0-a1, -(sp)

        /* Remap nibble 0xE (Pal 0 idx 14) -> 0xD (Pal 0 idx 13 dark red) in decompressed
           Wrist HUD tiles ($FF2E5A, length d0 bytes) so Palette 0 idx 14 is dedicated yellow */
        lea.l   0x00FF2E5A.l, a0
        move.w  d0, d1
        beq.b   .remap_done
        subq.w  #1, d1
    .remap_loop:
        move.b  (a0), d2
        move.b  d2, d3
        andi.b  #0xF0, d3
        cmpi.b  #0xE0, d3
        bne.b   .chk_lo
        andi.b  #0x0F, d2
        ori.b   #0xD0, d2
    .chk_lo:
        move.b  d2, d3
        andi.b  #0x0F, d3
        cmpi.b  #0x0E, d3
        bne.b   .store_b
        andi.b  #0xF0, d2
        ori.b   #0x0D, d2
    .store_b:
        move.b  d2, (a0)+
        dbra    d1, .remap_loop
    .remap_done:

        /* Upload 1-tile yellow life pip ($06F8) to free VRAM $DF00 */
        lea.l   0x{yellow_tile_addr:08X}.l, a0
        move.l  #0x{YELLOW_PIP_VDP_CMD:08X}, d0
        moveq   #7, d1
        jsr     0x00000638.l

        movem.l (sp)+, d0-d3/a0-a1

        /* Replaced vanilla instructions at $03337C..$033381 */
        move.w  d0, d1
        lsr.w   #2, d1
        subq.w  #1, d1
        rts
"""
        )
        rom.patch_jsr(
            0x03337C,
            hud_tile_prep_cave,
            expected=bytes.fromhex("3200E4495341"),
        )

        # 4. Replace $02F852 (after $02F84C `move.w #$fb02, d6` and $02F850 patched by onfoot_bugfixes)
        #    so every lives redraw unconditionally writes all 5 pips ($FB02..$FB12) from $FF2628:
        #      pip 0..3: red ($86AD) if idx < lives else dark ($86AE)
        #      pip 4 (rightmost): yellow ($86F8) if lives >= 6, red ($86AD) if lives == 5, dark ($86AE) if < 5
        draw_lives_pips_cave = rom.alloc_asm(
            f"""
        move.w  0x00FF2628.l, d7
        moveq   #0, d4
    .pip_loop:
        move.w  #0x86AE, d0
        cmp.w   d7, d4
        bge.b   .write_pip
        move.w  #0x86AD, d0
        cmpi.w  #4, d4
        bne.b   .write_pip
        cmpi.w  #6, d7
        blt.b   .write_pip
        move.w  #0x{YELLOW_PIP_NT_WORD:04X}, d0
    .write_pip:
        move.w  d6, d5
        andi.l  #0x0000FFFF, d5
        lsl.l   #2, d5
        lsr.w   #2, d5
        ori.w   #0x4000, d5
        swap    d5
        move.l  d5, 0x00C00004.l
        move.w  d0, 0x00C00000.l
        addq.w  #4, d6
        addq.w  #1, d4
        cmpi.w  #5, d4
        blt.b   .pip_loop
        rts
"""
        )
        rom.patch_jmp(
            0x02F852,
            draw_lives_pips_cave,
            expected=bytes.fromhex("3E3900FF2628"),
        )

    if REMOVE_BOSS_SPAWN_HEAL:
        # $02B59C: move.w #$90, $ff25ae.l
        rom.nop_range(
            0x02B59C,
            0x02B5A4,
            expected=bytes.fromhex("33FC009000FF25AE"),
        )
