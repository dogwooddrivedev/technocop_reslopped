"""
Dedicated Weapon Buttons (`dedicated_weapon_buttons.py`)

Replaces Technocop's clunky on-foot weapon toggle (C to switch, B to fire) with
direct dedicated buttons:
  - B button: Always fires the Magnum (`$FF257E = 0`)
  - C button: Always fires the Net/Snare Gun (`$FF257E = $FFFF`)

Vanilla behavior:
  - `$02FBFE` (`onfoot_weapon_switch`) reads C (bit 5 of `$FF161A`) and flips `$FF257E`.
  - `$02EA94` only checks B (bit 4 of `$FF161A`) and branches to `$02F052` (`onfoot_fire_button`).
  - `$02F0C0..$02F0D3` sets a 30-tick (2.0s) `"RELOADING"` lockout in `$FF179C` on every
    Net Gun shot, which also locks out the Magnum even though `$FF2580` (`net_active`)
    already guards against firing a second net while one is in flight.

What this patch changes:
  1. Disables C-button toggling at `$02FBFE` (`rts`).
  2. Hooks `$02EA94`:
     - B pressed -> sets `$FF257E = 0` and jumps to `$02F052` (unless a net shot is
       currently mid-animation in `$FF2542`).
     - C pressed -> if no shot is mid-animation (`$FF2542 == 0`), not reloading
       (`$FF179C == 0`), no net is in flight (`$FF2580 == 0`), and net ammo is
       non-zero (`$FF179E > 0`), sets `$FF257E = $FFFF` and jumps to `$02F052`.
       Also NOPs vanilla's crouched-net stand-up abort at `$02F06E..$02F08D`
       (`ALLOW_CROUCH_NET = True`) so the Net Gun fires cleanly while crouched.
  3. Optionally removes the 2.0s `"RELOADING"` lockout at `$02F0C0..$02F0D3`
     (`REMOVE_NET_LOCKOUT = True`) while keeping `$FF2580` (1 net in flight) and
     `$FF179E` (initialized to 5, never decremented in stock ROM) intact, so you can
     follow up a net immediately with the Magnum.
  4. Hooks `$02F4EA..$02F50F` in `onfoot_shoot_fire`:
     - When firing Magnum (`$FF257E == 0`), draws the muzzle flash (`$030DDA`) and
       plays gunshot SFX `#$12` (`$02A960`) as usual.
     - When firing Net Gun (`$FF257E != 0`), skips the muzzle flash and gunshot SFX
       and triggers a custom 60 Hz SN76489 PSG `"THWIP!"` launcher sound via
       `tools/psg_sfx.py`.

Cross-references: docs/MEMORY_MAP.md ($02EA94, $02F052, $02F478, $02F5F4, $02FBFE,
$FF161A, $FF179C, $FF179E, $FF2542, $FF257E, $FF2580, $FF2640).
"""

from tools.psg_sfx import (
    RAM_PSG_SFX_PTR,
    encode_psg_script,
    ensure_psg_player,
    psg_noise,
    psg_tone,
    psg_vol,
)
from tools.rom_lib import RomImage

NAME = "Dedicated Weapon Buttons (B=Magnum, C=Net)"
DESCRIPTION = (
    "Maps B directly to Magnum and C directly to Net/Snare Gun on-foot (no toggle), "
    "removes the 2s post-net reload lockout, and gives the Net Gun a distinct PSG "
    "\"THWIP!\" SFX with no Magnum muzzle flash."
)

# Tunable constants
REMOVE_NET_LOCKOUT = True   # Set False to keep vanilla's 2.0s post-net reload lockout
ALLOW_CROUCH_NET = True     # Set False to keep vanilla's stand-only Net Gun restriction
NET_SFX_ATTEN_OFFSET = 7    # +7 steps = -14 dB (20% of max, matches animated_reload)


def _build_psg_thwip_script() -> bytes:
    """
    Build a 60 Hz SN76489 PSG byte stream for a crisp pneumatic "THWIP!" net launch:
      - Frame 0 (17 ms): "TH-" low-mid pneumatic pop (Ch0 ~400 Hz) + air burst (Ch3).
      - Frames 1..4 (67 ms): "-WI-" fast upward whip sweep (Ch0 590 -> 2540 Hz,
        Ch3 white noise 1.9 -> 8.0 kHz).
      - Frames 5..9 (83 ms): "-P!" bright airy snap and tight decay.
    """
    v = lambda ch, atten: psg_vol(ch, atten, NET_SFX_ATTEN_OFFSET)
    frames: list[list[int]] = [
        # Frame 0: "TH-" pneumatic pop + mute Ch1/Ch2 tone
        v(1, 15) + v(2, 15) + psg_noise(True, 3) + psg_tone(2, 90) + v(3, 2)
        + psg_tone(0, 280) + v(0, 3),
        # Frames 1..4: "-WI-" rapid upward whip-zip sweep
        psg_tone(2, 58) + v(3, 0) + psg_tone(0, 190) + v(0, 1),
        psg_tone(2, 34) + v(3, 0) + psg_tone(0, 120) + v(0, 0),
        psg_tone(2, 20) + v(3, 1) + psg_tone(0, 72) + v(0, 1),
        psg_tone(2, 14) + v(3, 2) + psg_tone(0, 44) + v(0, 4),
        # Frames 5..6: "-P!" crisp high snap
        psg_tone(2, 12) + v(3, 4) + v(0, 15),
        psg_tone(2, 18) + v(3, 7),
        # Frames 7..9: tight airy tail
        psg_tone(2, 24) + v(3, 10),
        psg_tone(2, 32) + v(3, 12),
        psg_tone(2, 42) + v(3, 14),
    ]
    return encode_psg_script(frames)


def apply(rom: RomImage) -> None:
    # 1. Disable C-button weapon toggle at $02FBFE (move.w $ff161a.l, d0 -> rts; nop; nop)
    rom.write_bytes(
        0x02FBFE,
        bytes.fromhex("4E754E714E71"),
        expected=bytes.fromhex("303900FF161A"),
    )

    # 2. Direct B=Magnum / C=Net dispatch at $02EA94..$02EAA1
    crouch_net_guard = (
        ""
        if ALLOW_CROUCH_NET
        else "        tst.w   0x00FF251A.l\n        bne.s   .ignore\n"
    )
    cave_bc_fire = rom.alloc_asm(f"""
        move.w  0x00FF161A.l, d0
        btst    #4, d0
        bne.s   .want_magnum
        btst    #5, d0
        bne.s   .want_net
        jmp     0x0002EAA2.l

    .want_magnum:
        tst.w   0x00FF2542.l
        ble.s   .set_magnum
        tst.w   0x00FF257E.l
        bne.s   .ignore
    .set_magnum:
        clr.w   0x00FF257E.l
        jmp     0x0002F052.l

    .want_net:
        tst.w   0x00FF2542.l
        bgt.s   .ignore
{crouch_net_guard}        tst.w   0x00FF2580.l
        bne.s   .ignore
        tst.w   0x00FF179E.l
        beq.s   .ignore
        move.w  #0xFFFF, 0x00FF257E.l
        jmp     0x0002F052.l

    .ignore:
        jmp     0x0002EAA8.l
    """)
    rom.patch_jmp(
        0x02EA94,
        cave_bc_fire,
        expected=bytes.fromhex("303900FF161A"),
    )
    rom.nop_range(
        0x02EA9A,
        0x02EAA2,
        expected=bytes.fromhex("08000004660005B2"),
    )

    # 2b. Allow firing the Net Gun while crouched: remove vanilla's crouched-net abort
    #     at $02F06E..$02F08D (tst.w $ff251a; beq; tst.w $ff257e; beq; move.w #1,$ff251c; bra)
    if ALLOW_CROUCH_NET:
        rom.nop_range(
            0x02F06E,
            0x02F08E,
            expected=bytes.fromhex(
                "4A7900FF251A670000184A7900FF257E6700000E33FC000100FF251C6000FA1C"
            ),
        )

    # 2c. Gate vanilla's $02F098 reload lockout (`tst.w $ff179c; bne $2eaa8`) on Magnum only
    #     so the independent Net Gun (`$FF257E != 0`) can still fire during Magnum reload!
    cave_reload_gate = rom.alloc_asm("""
        tst.w   0x00FF257E.l
        bne.s   .allow_net
        tst.w   0x00FF179C.l
        beq.s   .allow_magnum
        jmp     0x0002EAA8.l
    .allow_magnum:
        jmp     0x0002F0E0.l
    .allow_net:
        jmp     0x0002F0AC.l
    """)
    rom.patch_jmp(0x02F098, cave_reload_gate, expected=bytes.fromhex("4A7900FF179C"))
    rom.nop_range(0x02F09E, 0x02F0A2, expected=bytes.fromhex("6600FA08"))

    # 3. Remove 2.0s post-net "RELOADING" lockout ($02F0C0..$02F0D3), keeping $FF2580 guard
    if REMOVE_NET_LOCKOUT:
        rom.nop_range(
            0x02F0C0,
            0x02F0D4,
            expected=bytes.fromhex("33FC001E00FF179C4DF9000325924EB90002B1EC"),
        )

    # 4. Suppress Magnum muzzle flash & gunshot SFX on Net Gun shots; play PSG "THWIP!" instead
    ensure_psg_player(rom)
    thwip_script = _build_psg_thwip_script()
    thwip_script_addr = rom.alloc(len(thwip_script), align=2)
    rom.write_bytes(thwip_script_addr, thwip_script)

    cave_fire_fx = rom.alloc_asm(f"""
        tst.w   0x00FF257E.l
        bne.b   .net_thwip

        /* Magnum: vanilla muzzle flash ($030DDA) + gunshot SFX #$12 ($02A960) */
        movea.l 0x00FF2584.l, a0
        add.w   (a0), d1
        add.w   2(a0), d2
        move.w  #0x0020, d0
        add.w   0x00FF2582.l, d0
        jsr     0x00030DDA.l
        move.w  #0x0012, d0
        jsr     0x0002A960.l
        jmp     0x0002F510.l

    .net_thwip:
        /* Net Gun: no muzzle flash, no gunshot SFX — play custom PSG "THWIP!" */
        move.l  #0x{thwip_script_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l
        jmp     0x0002F510.l
    """)
    rom.patch_jmp(
        0x02F4EA,
        cave_fire_fx,
        expected=bytes.fromhex("207900FF2584"),
    )
    rom.nop_range(
        0x02F4F0,
        0x02F510,
        expected=bytes.fromhex(
            "D250D4680002303C0020D07900FF25824EB900030DDA303C00124EB90002A960"
        ),
    )
