"""
patches/animated_reload.py — Animated Magnum reload with SFX and run/duck support.

Vanilla behavior ($02F0E0–$02F105, $033570–$033595):
  - Every 10th Magnum shot refills `$FF17A0` (`magnum_ammo`) = 10, sets `$FF179C`
    (`reload_timer`) = 20 ticks (1.33s), and prints "RELOADING" (`$032592`) on the
    HUD ticker, but plays NO character animation and NO sound effects while silently
    ignoring B-button presses.

Patched behavior:
  - Keeps the Magnum magazine counter (`$FF17A0`, tunable `MAGNUM_MAG_SIZE = 10`),
    but shortens the reload lockout from 20 ticks (1.33s) to 12 ticks (2 ticks for
    the 10th shot to fire + 10 ticks = 0.67s of animated reload).
  - As soon as the 10th shot spawns (`$FF2542 == 0`), releases ready-stance/holster
    locks (`$FF253C`/`$FF2544`/`$FF2570`) so the player can freely walk, turn around,
    duck (including dodging throws/shots), or dive-roll while reloading.
  - Plays a 10-tick reload animation using native Technocop holster/draw/recoil
    sprites (`$13 -> $12 -> $11 -> $11 -> $12 -> $13 -> $13 -> $15 -> $15 -> $14`
    standing right; `$1B/$1A/$19/$1D/$1C` standing left; `$37/$36/$35/$17/$16`
    crouched right; `$3C/$3B/$3A/$1F/$1E` crouched left).
  - When walking while reloading (with `shoot_while_walking` enabled), composites
    the reloading torso/gun arm (`$13/$12/$15/$14` R, `$1B/$1A/$1D/$1C` L) over
    animated walking legs via `$0336A0` (`draw_player_composite_hook`).
  - Plays 3 timed mechanical SFX cues via `$02A960` during the reload (mag eject,
    mag insert, slide rack/cock).
  - Mutually exclusive with `no_reload.py` — flip the two booleans in
    `patches/manifest.py` to switch instantly back to unlimited shooting.

Cross-references: docs/MEMORY_MAP.md ($02F0E0, $033570, $033686, $0336A0,
$FF179C, $FF17A0, $FF251A, $FF253C, $FF2542, $FF254C).
"""

import struct

from tools.rom_lib import RomImage

NAME = "Animated Magnum Reload"
DESCRIPTION = (
    "Replaces the silent 1.33s Magnum reload lockout with a crisp 0.67s animated "
    "reload + SFX that works while standing, walking, or crouched."
)

# Tunable constants
MAGNUM_MAG_SIZE = 10   # Shots per magazine before reload (vanilla: 10)
RELOAD_TICKS = 12      # Total $FF179C ticks (2 ticks for 10th shot + 10 ticks = 0.67s anim)
USE_CUSTOM_PSG_SFX = True  # True = custom 60 Hz SN76489 PSG "chk-chik!" on unused $C00011
PSG_ATTEN_OFFSET = 7       # +7 steps = -14 dB (20.0% of max)
RELOAD_SFX_INSERT = 0x1D   # Fallback Z80 SFX (when USE_CUSTOM_PSG_SFX is False)
RELOAD_SFX_RACK = 0x1E     # Fallback Z80 SFX (when USE_CUSTOM_PSG_SFX is False)

# Unused low-RAM word (verified 0 references in base ROM and other patches)
# Stores byte offset + 1 into the 60 Hz PSG SFX byte stream (0 = idle).
RAM_PSG_SFX_POS = 0x00FF0046


def _psg_tone(ch: int, period: int) -> list[int]:
    """Encode a 10-bit SN76489 tone period write for channel 0..2."""
    period = max(1, min(0x3FF, period))
    return [0x80 | (ch << 5) | (period & 0x0F), (period >> 4) & 0x3F]


def _psg_vol(ch: int, atten: int) -> list[int]:
    """Encode a 4-bit SN76489 attenuation write (0 = loudest, 15 = silent) for ch 0..3."""
    if atten < 15:
        atten = min(15, max(0, atten + PSG_ATTEN_OFFSET))
    return [0x90 | (ch << 5) | (atten & 0x0F)]


def _psg_noise(white: bool = True, rate: int = 3) -> list[int]:
    """Encode SN76489 noise control (white=True, rate=0..2 fixed or 3=Ch2-clocked)."""
    return [0xE0 | (0x04 if white else 0x00) | (rate & 0x03)]


def _build_psg_reload_script() -> bytes:
    """
    Build a 60 Hz length-prefixed SN76489 PSG byte stream for a crisp mechanical
    "CHK-CHIK!" Magnum reload sound (mag slap + metallic slide rack):
      - Frames 0..4  (83 ms): Hit 1 "CHK" — punchy mid-high white noise (Ch2-clocked
        3.5 -> 2.1 kHz) + 2-frame metallic click transient on Ch0.
      - Frames 5..8  (67 ms): Crisp silent gap between the two mechanical clicks.
      - Frames 9..16 (133 ms): Hit 2 "CHIK!" — brighter, snappier white noise
        (Ch2-clocked 6.2 -> 8.6 -> 4.0 kHz) + bright metallic snap on Ch0.
      - Terminator 0xFF: mutes all PSG channels and stops playback.
    """
    frames: list[list[int]] = [
        # --- Hit 1: "CHK" (mag seat / slide pull) ---
        _psg_vol(2, 15) + _psg_noise(True, 3) + _psg_tone(2, 28) + _psg_vol(3, 1)
        + _psg_tone(0, 52) + _psg_vol(0, 4),
        _psg_tone(2, 38) + _psg_vol(3, 3) + _psg_tone(0, 70) + _psg_vol(0, 8),
        _psg_tone(2, 48) + _psg_vol(3, 6) + _psg_vol(0, 15),
        _psg_tone(2, 56) + _psg_vol(3, 10),
        _psg_vol(3, 13),
        # --- Crisp mechanical gap ---
        _psg_vol(3, 15) + _psg_vol(0, 15),
        [],
        [],
        [],
        # --- Hit 2: "CHIK!" (slide snap forward / lock) ---
        _psg_noise(True, 3) + _psg_tone(2, 18) + _psg_vol(3, 0)
        + _psg_tone(0, 32) + _psg_vol(0, 3),
        _psg_tone(2, 13) + _psg_vol(3, 1) + _psg_tone(0, 26) + _psg_vol(0, 6),
        _psg_tone(2, 20) + _psg_vol(3, 4) + _psg_tone(0, 40) + _psg_vol(0, 10),
        _psg_tone(2, 28) + _psg_vol(3, 7) + _psg_vol(0, 15),
        _psg_tone(2, 36) + _psg_vol(3, 10),
        _psg_vol(3, 12),
        _psg_vol(3, 14),
    ]
    out = bytearray()
    for fr in frames:
        out.append(len(fr))
        out.extend(fr)
    out.append(0xFF)  # End of SFX
    return bytes(out)

# 10-frame reload animation tables indexed by ($FF179C - 1) = 0..9
# (countdown runs 10 -> 1, so index 9 is the FIRST frame and index 0 is the LAST frame).
# Each entry is (sprite_id, dx, dy) aligned so the bottom of Technocop's boots stays locked
# to player_y + 47 on every frame (matching idle $10, stand shoot $14/$15, and crouch $36/$16;
# vanilla $02F440/$02ECB0 added +3 to draw/crouch table dy values).
STAND_RELOAD_R = [
    (0x14, -7, +2),   # tick 1: aimed & ready (max_y=45, 45+2=47)
    (0x15, -7, +2),   # tick 2: slide snap
    (0x15, -7, +2),   # tick 3: rack slide (SFX_RACK)
    (0x13, -7, +2),   # tick 4: raising gun
    (0x13, -7, +2),   # tick 5: slapping mag in (SFX_INSERT)
    (0x12, -7, +2),   # tick 6: bringing mag up
    (0x11, -7, +1),   # tick 7: grabbing fresh mag at hip (max_y=46, 46+1=47)
    (0x11, -7, +1),   # tick 8: reaching to belt
    (0x12, -7, +2),   # tick 9: dropping empty mag
    (0x13, -7, +2),   # tick 10: lowering gun
]

STAND_RELOAD_L = [
    (0x1C, -12, +2),  # tick 1
    (0x1D, -7, +2),   # tick 2
    (0x1D, -7, +2),   # tick 3
    (0x1B, -13, +2),  # tick 4
    (0x1B, -13, +2),  # tick 5
    (0x1A, -7, +2),   # tick 6
    (0x19, -4, +1),   # tick 7
    (0x19, -4, +1),   # tick 8
    (0x1A, -7, +2),   # tick 9
    (0x1B, -13, +2),  # tick 10
]

# Walking-composite tables use $12/$1A instead of $11/$19 on ticks 7–8 because
# $12/$13/$14/$15 (and $1A/$1B/$1C/$1D) all share Piece 0 = static legs @ y=30,
# allowing clean two-layer compositing over animated walking legs ($00..$0F).
WALK_RELOAD_R = [
    (0x14, -7, +2),   # tick 1
    (0x15, -7, +2),   # tick 2
    (0x15, -7, +2),   # tick 3
    (0x13, -7, +2),   # tick 4
    (0x13, -7, +2),   # tick 5
    (0x12, -7, +2),   # tick 6
    (0x12, -7, +2),   # tick 7
    (0x12, -7, +2),   # tick 8
    (0x12, -7, +2),   # tick 9
    (0x13, -7, +2),   # tick 10
]

WALK_RELOAD_L = [
    (0x1C, -12, +2),  # tick 1
    (0x1D, -7, +2),   # tick 2
    (0x1D, -7, +2),   # tick 3
    (0x1B, -13, +2),  # tick 4
    (0x1B, -13, +2),  # tick 5
    (0x1A, -7, +2),   # tick 6
    (0x1A, -7, +2),   # tick 7
    (0x1A, -7, +2),   # tick 8
    (0x1A, -7, +2),   # tick 9
    (0x1B, -13, +2),  # tick 10
]

CROUCH_RELOAD_R = [
    (0x16, -5, +11),  # tick 1: crouched aim (max_y=36, 36+11=47)
    (0x17, -6, +11),  # tick 2: crouched slide snap
    (0x17, -6, +11),  # tick 3: crouched rack slide
    (0x37, -5, +11),  # tick 4: raising gun crouched
    (0x37, -5, +11),  # tick 5: slapping mag in
    (0x36, -5, +11),  # tick 6: bringing mag up
    (0x35, -5, +10),  # tick 7: reaching to hip crouched (max_y=37, 37+10=47)
    (0x35, -5, +10),  # tick 8: reaching to belt crouched
    (0x36, -5, +11),  # tick 9: dropping empty mag
    (0x37, -5, +11),  # tick 10: lowering gun crouched
]

CROUCH_RELOAD_L = [
    (0x1E, -14, +11),  # tick 1
    (0x1F, -6, +11),   # tick 2
    (0x1F, -6, +11),   # tick 3
    (0x3C, -14, +11),  # tick 4
    (0x3C, -14, +11),  # tick 5
    (0x3B, -8, +11),   # tick 6
    (0x3A, -3, +10),   # tick 7
    (0x3A, -3, +10),   # tick 8
    (0x3B, -8, +11),   # tick 9
    (0x3C, -14, +11),  # tick 10
]


def _pack_table(entries: list[tuple[int, int, int]]) -> bytes:
    return b"".join(struct.pack(">Hhh", sid, dx, dy) for sid, dx, dy in entries)


def apply(rom: RomImage) -> None:
    if not (1 <= MAGNUM_MAG_SIZE <= 0xFFFF):
        raise ValueError(f"MAGNUM_MAG_SIZE must be 1..65535, got {MAGNUM_MAG_SIZE}")
    if RELOAD_TICKS < 11:
        raise ValueError(f"RELOAD_TICKS must be >= 11 for the 10-tick animation, got {RELOAD_TICKS}")

    # Guard against accidentally enabling both no_reload and animated_reload
    if bytes(rom.data[0x02F0E0:0x02F0E6]) != bytes.fromhex("537900FF17A0"):
        raise ValueError(
            "animated_reload and no_reload are mutually exclusive — "
            "set ('no_reload', False) in patches/manifest.py to use animated_reload."
        )

    # Check if shoot_while_walking's composite renderer is installed at $0336A0
    has_walk_composite = bytes(rom.data[0x0336A0:0x0336A6]) != bytes.fromhex("4EB900030DDA")

    # 1. Update magazine size & reload duration immediates
    rom.write_u16(0x028D7A, MAGNUM_MAG_SIZE, expected=0x000A)
    rom.write_u16(0x02AEC0, MAGNUM_MAG_SIZE, expected=0x000A)
    rom.write_u16(0x02F0EC, MAGNUM_MAG_SIZE, expected=0x000A)
    rom.write_u16(0x02F0F4, RELOAD_TICKS, expected=0x0014)

    # 2. Allocate the 6 animation lookup tables in free ROM space (6 * 60 = 360 bytes)
    tbl_stand_r = rom.alloc(60, align=2)
    rom.write_bytes(tbl_stand_r, _pack_table(STAND_RELOAD_R))
    tbl_stand_l = rom.alloc(60, align=2)
    rom.write_bytes(tbl_stand_l, _pack_table(STAND_RELOAD_L))
    tbl_walk_r = rom.alloc(60, align=2)
    rom.write_bytes(tbl_walk_r, _pack_table(WALK_RELOAD_R))
    tbl_walk_l = rom.alloc(60, align=2)
    rom.write_bytes(tbl_walk_l, _pack_table(WALK_RELOAD_L))
    tbl_crouch_r = rom.alloc(60, align=2)
    rom.write_bytes(tbl_crouch_r, _pack_table(CROUCH_RELOAD_R))
    tbl_crouch_l = rom.alloc(60, align=2)
    rom.write_bytes(tbl_crouch_l, _pack_table(CROUCH_RELOAD_L))

    # 3. Optional 60 Hz SN76489 PSG SFX player hooked into VBlank ($00036A)
    if USE_CUSTOM_PSG_SFX:
        psg_script = _build_psg_reload_script()
        psg_script_addr = rom.alloc(len(psg_script), align=2)
        rom.write_bytes(psg_script_addr, psg_script)

        psg_vblank_hook = rom.alloc_asm(f"""
            addq.w  #1, 0x00FF0000.l
            tst.w   0x{RAM_PSG_SFX_POS:08X}.l
            beq.b   .psg_ret

            movem.l d0-d1/a0-a1, -(a7)
            move.w  0x{RAM_PSG_SFX_POS:08X}.l, d0
            subq.w  #1, d0
            lea     0x{psg_script_addr:08X}.l, a0
            adda.w  d0, a0
            lea     0x00C00011.l, a1
            moveq   #0, d1
            move.b  (a0)+, d1
            cmpi.b  #0xFF, d1
            beq.b   .psg_end
            addq.w  #1, d0
            add.w   d1, d0
            bra.b   .psg_loop_chk
        .psg_loop:
            move.b  (a0)+, (a1)
        .psg_loop_chk:
            dbra    d1, .psg_loop
            addq.w  #1, d0
            move.w  d0, 0x{RAM_PSG_SFX_POS:08X}.l
            movem.l (a7)+, d0-d1/a0-a1
            rts

        .psg_end:
            move.b  #0x9F, (a1)
            move.b  #0xBF, (a1)
            move.b  #0xDF, (a1)
            move.b  #0xFF, (a1)
            clr.w   0x{RAM_PSG_SFX_POS:08X}.l
            movem.l (a7)+, d0-d1/a0-a1
        .psg_ret:
            rts
        """)
        rom.patch_jsr(
            0x00036A,
            psg_vblank_hook,
            expected=bytes.fromhex("527900FF0000"),
        )
        sfx_trigger_asm = f"""
        move.w  0x00FF179C.l, d0
        cmpi.w  #6, d0
        bne.b   .done
        move.w  #1, 0x{RAM_PSG_SFX_POS:08X}.l
        """
    else:
        sfx_trigger_asm = f"""
        move.w  0x00FF179C.l, d0
        cmpi.w  #5, d0
        beq.b   .sfx_insert
        cmpi.w  #3, d0
        beq.b   .sfx_rack
        bra.b   .done

    .sfx_insert:
        moveq   #0x{RELOAD_SFX_INSERT:02X}, d0
        bra.b   .play_sfx
    .sfx_rack:
        moveq   #0x{RELOAD_SFX_RACK:02X}, d0
    .play_sfx:
        movem.l d0-d7/a0-a6, -(a7)
        jsr     0x0002A960.l
        movem.l (a7)+, d0-d7/a0-a6
        """

    # 4. Reload countdown + ready-stance release + timed SFX hook at $033570
    reload_tick_hook = rom.alloc_asm(f"""
        tst.w   0x00FF179C.l
        beq.w   .done
        subq.w  #1, 0x00FF179C.l
        bne.b   .still_reloading

        /* Reload complete: clear HUD "RELOADING" ticker */
        clr.w   0x00FF250A.l
        lea     0x000325B2.l, a6
        jsr     0x0002B1EC.l
        jmp     0x00033596.l

    .still_reloading:
        /* Once the 10th shot finishes ($FF2542 == 0), release shoot/holster locks
           so the player can freely walk, duck, or dive-roll during the reload. */
        tst.w   0x00FF2542.l
        bne.b   .done
        tst.w   0x00FF253E.l
        beq.b   .clear_locks
        move.w  #4, 0x00FF251A.l
        clr.w   0x00FF253E.l
    .clear_locks:
        clr.w   0x00FF253C.l
        clr.w   0x00FF2544.l
        clr.w   0x00FF2570.l

        /* Play reload SFX (skip if dying or action-locked) */
        tst.w   0x00FF2552.l
        bne.b   .done
        tst.w   0x00FF0022.l
        bne.b   .done

        {sfx_trigger_asm}

    .done:
        jmp     0x00033596.l
    """)

    # 4. Reload sprite override hook at $033686 (replaces `move.w $ff0056.l, d2`)
    #    Runs after damage_feedback's blink gate ($03367A) and before shoot_while_walking's
    #    composite renderer ($0336A0).
    walk_composite_branch = f"""
        /* Walking while standing? d0 is $00..$0F */
        cmpi.w  #0x000F, d0
        bhi.b   .stand_idle
        move.w  d0, d4
        lea     0x{tbl_walk_r:08X}.l, a0
        cmpi.w  #8, d4
        blt.b   .apply_walk_composite
        lea     0x{tbl_walk_l:08X}.l, a0
    .apply_walk_composite:
        adda.w  d3, a0
        move.w  (a0)+, d0
        move.w  0x00FF1764.l, d1
        add.w   (a0)+, d1
        move.w  0x00FF1766.l, d2
        add.w   (a0)+, d2
        ori.w   #0x0080, d4
        lsl.w   #8, d4
        or.w    d4, d0
        bra.b   .ret_restore
    """ if has_walk_composite else ""

    reload_sprite_hook = rom.alloc_asm(f"""
        move.w  0x00FF0056.l, d2

        /* Only animate during reload ticks 1..10 after the 10th shot finishes */
        tst.w   0x00FF179C.l
        beq.w   .ret
        cmpi.w  #10, 0x00FF179C.l
        bgt.w   .ret
        tst.w   0x00FF2542.l
        bne.w   .ret

        /* Skip if player is hidden (d1 == 0 && d2 == 0) or in a locked state */
        tst.w   d1
        bne.b   .pos_ok
        tst.w   d2
        beq.w   .ret
    .pos_ok:
        tst.w   0x00FF0022.l
        bne.w   .ret
        tst.w   0x00FF2552.l
        bne.w   .ret
        tst.w   0x00FF256C.l
        bne.w   .ret
        tst.w   0x00FF251E.l
        bne.w   .ret

        movem.l d3-d4/a0, -(a7)

        /* Compute table byte offset d3 = ($FF179C - 1) * 6 */
        move.w  0x00FF179C.l, d3
        subq.w  #1, d3
        move.w  d3, d4
        add.w   d3, d3
        add.w   d4, d3
        add.w   d3, d3

        /* Check crouch posture ($FF251A: 0 = standing, 4 = crouched, 1..3 = transition) */
        move.w  0x00FF251A.l, d4
        beq.b   .standing
        cmpi.w  #4, d4
        bne.b   .ret_restore

        /* Crouched reload */
        lea     0x{tbl_crouch_r:08X}.l, a0
        btst    #2, 0x00FF254D.l
        beq.b   .apply_simple
        lea     0x{tbl_crouch_l:08X}.l, a0
        bra.b   .apply_simple

    .standing:
        {walk_composite_branch}
    .stand_idle:
        lea     0x{tbl_stand_r:08X}.l, a0
        btst    #2, 0x00FF254D.l
        beq.b   .apply_simple
        lea     0x{tbl_stand_l:08X}.l, a0

    .apply_simple:
        adda.w  d3, a0
        move.w  (a0)+, d0
        move.w  0x00FF1764.l, d1
        add.w   (a0)+, d1
        move.w  0x00FF1766.l, d2
        add.w   (a0)+, d2

    .ret_restore:
        movem.l (a7)+, d3-d4/a0
    .ret:
        rts
    """)

    # Install hooks
    rom.patch_jmp(
        0x033570,
        reload_tick_hook,
        expected=bytes.fromhex("4A7900FF179C"),
    )
    rom.nop_range(
        0x033576,
        0x033596,
        expected=bytes.fromhex(
            "6700001E537900FF179C66000014427900FF250A4DF9000325B24EB90002B1EC"
        ),
    )
    rom.patch_jsr(
        0x033686,
        reload_sprite_hook,
        expected=bytes.fromhex("343900FF0056"),
    )
