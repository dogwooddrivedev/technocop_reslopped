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
     - C pressed -> if no shot is mid-animation (`$FF2542 == 0`), no net is in flight
       (`$FF2580 == 0`), and net ammo remains (`$FF179E > 0`), sets `$FF257E = $FFFF`
       and jumps to `$02F052`.
  3. Optionally removes the 2.0s `"RELOADING"` lockout at `$02F0C0..$02F0D3`
     (`REMOVE_NET_LOCKOUT = True`) while keeping `$FF2580` (1 net in flight) and
     `$FF179E` (5-shot ammo limit) intact, so you can follow up a net immediately
     with the Magnum.

Cross-references: docs/MEMORY_MAP.md ($02EA94, $02F052, $02F5F4, $02FBFE,
$FF161A, $FF179C, $FF179E, $FF2542, $FF257E, $FF2580).
"""

from tools.rom_lib import RomImage

NAME = "Dedicated Weapon Buttons (B=Magnum, C=Net)"
DESCRIPTION = (
    "Maps B directly to Magnum and C directly to Net/Snare Gun on-foot (no toggle), "
    "and removes the 2s post-net reload lockout while keeping the 1-net-in-flight guard."
)

# Tunable constant: set False to keep vanilla's 2.0s post-net reload lockout
REMOVE_NET_LOCKOUT = True


def apply(rom: RomImage) -> None:
    # 1. Disable C-button weapon toggle at $02FBFE (move.w $ff161a.l, d0 -> rts; nop; nop)
    rom.write_bytes(
        0x02FBFE,
        bytes.fromhex("4E754E714E71"),
        expected=bytes.fromhex("303900FF161A"),
    )

    # 2. Direct B=Magnum / C=Net dispatch at $02EA94..$02EAA1
    cave_bc_fire = rom.alloc_asm("""
        move.w  0x00FF161A.l, d0
        btst    #4, d0
        bne.s   .want_magnum
        btst    #5, d0
        bne.s   .want_net
        jmp     0x0002EAA2.l

    .want_magnum:
        tst.w   0x00FF2542.l
        beq.s   .set_magnum
        tst.w   0x00FF257E.l
        bne.s   .ignore
    .set_magnum:
        clr.w   0x00FF257E.l
        jmp     0x0002F052.l

    .want_net:
        tst.w   0x00FF2542.l
        bne.s   .ignore
        tst.w   0x00FF2580.l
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

    # 3. Remove 2.0s post-net "RELOADING" lockout ($02F0C0..$02F0D3), keeping $FF2580 guard
    if REMOVE_NET_LOCKOUT:
        rom.nop_range(
            0x02F0C0,
            0x02F0D4,
            expected=bytes.fromhex("33FC001E00FF179C4DF9000325924EB90002B1EC"),
        )
