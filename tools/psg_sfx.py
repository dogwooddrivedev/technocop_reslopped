"""
tools/psg_sfx.py — Shared 60 Hz SN76489 PSG SFX player for Technocop-Reslopped.

Technocop's Z80 sound driver uses the YM2612 FM/DAC exclusively and never touches
the SN76489 PSG (`$C00011`), leaving all 4 PSG channels (3 tone + 1 noise) free
for custom 68000-driven SFX with zero channel contention.

Usage from any patch module:
    from tools.psg_sfx import (
        RAM_PSG_SFX_PTR,
        ensure_psg_player,
        encode_psg_script,
        psg_tone,
        psg_vol,
        psg_noise,
    )

    ensure_psg_player(rom)
    script = encode_psg_script(frames)
    script_addr = rom.alloc(len(script), align=2)
    rom.write_bytes(script_addr, script)
    # Trigger playback in 68000 asm with:
    #   move.l  #0x{script_addr:08X}, 0x{RAM_PSG_SFX_PTR:08X}.l
"""

from tools.rom_lib import RomImage

# Unused scalar-block RAM longword ($FF2640..$FF2643, verified 0 references in base ROM,
# outside intro starfield $FF0010..$FF060F, and cleared by boot $00025C, restart $032E50,
# and starfield exit $03460C). Stores ROM address of next PSG script frame (0 = idle).
RAM_PSG_SFX_PTR = 0x00FF2640

_VBLANK_VANILLA_BYTES = bytes.fromhex("527900FF0000")   # addq.w #1, $FF0000.l
_RESTART_VANILLA_BYTES = bytes.fromhex("42B900FF0002")  # clr.l  $FF0002.l at $032E3E


def psg_tone(ch: int, period: int) -> list[int]:
    """Encode a 10-bit SN76489 tone period write for channel 0..2."""
    period = max(1, min(0x3FF, period))
    return [0x80 | (ch << 5) | (period & 0x0F), (period >> 4) & 0x3F]


def psg_vol(ch: int, atten: int, atten_offset: int = 0) -> list[int]:
    """Encode a 4-bit SN76489 attenuation write (0 = loudest, 15 = silent) for ch 0..3."""
    if atten < 15:
        atten = min(15, max(0, atten + atten_offset))
    return [0x90 | (ch << 5) | (atten & 0x0F)]


def psg_noise(white: bool = True, rate: int = 3) -> list[int]:
    """Encode SN76489 noise control (white=True, rate=0..2 fixed or 3=Ch2-clocked)."""
    return [0xE0 | (0x04 if white else 0x00) | (rate & 0x03)]


def encode_psg_script(frames: list[list[int]]) -> bytes:
    """Pack per-60Hz-frame PSG register write lists into a length-prefixed byte stream."""
    out = bytearray()
    for fr in frames:
        out.append(len(fr))
        out.extend(fr)
    out.append(0xFF)  # End-of-SFX sentinel (mutes all PSG channels and stops)
    return bytes(out)


def ensure_psg_player(rom: RomImage) -> None:
    """Install the shared 60 Hz VBlank PSG SFX player at $00036A and reset mute at $032E3E (idempotent)."""
    if bytes(rom.data[0x00036A:0x000370]) != _VBLANK_VANILLA_BYTES:
        return

    psg_vblank_hook = rom.alloc_asm(f"""
        addq.w  #1, 0x00FF0000.l
        tst.l   0x{RAM_PSG_SFX_PTR:08X}.l
        beq.b   .psg_ret

        movem.l d1/a0-a1, -(a7)
        movea.l 0x{RAM_PSG_SFX_PTR:08X}.l, a0
        lea     0x00C00011.l, a1
        moveq   #0, d1
        move.b  (a0)+, d1
        cmpi.b  #0xFF, d1
        beq.b   .psg_end
        bra.b   .psg_loop_chk
    .psg_loop:
        move.b  (a0)+, (a1)
    .psg_loop_chk:
        dbra    d1, .psg_loop
        move.l  a0, 0x{RAM_PSG_SFX_PTR:08X}.l
        movem.l (a7)+, d1/a0-a1
        rts

    .psg_end:
        move.b  #0x9F, (a1)
        move.b  #0xBF, (a1)
        move.b  #0xDF, (a1)
        move.b  #0xFF, (a1)
        clr.l   0x{RAM_PSG_SFX_PTR:08X}.l
        movem.l (a7)+, d1/a0-a1
    .psg_ret:
        rts
    """)
    rom.patch_jsr(0x00036A, psg_vblank_hook, expected=_VBLANK_VANILLA_BYTES)

    # Clear PSG pointer & mute all 4 SN76489 channels on soft-reset / Game Over / Beat Game ($032E3E)
    psg_reset_mute = rom.alloc_asm(f"""
        clr.l   0x00FF0002.l
        clr.l   0x{RAM_PSG_SFX_PTR:08X}.l
        move.b  #0x9F, 0x00C00011.l
        move.b  #0xBF, 0x00C00011.l
        move.b  #0xDF, 0x00C00011.l
        move.b  #0xFF, 0x00C00011.l
        rts
    """)
    rom.patch_jsr(0x032E3E, psg_reset_mute, expected=_RESTART_VANILLA_BYTES)
