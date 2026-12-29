"""
Driving Arrival & Pull-Over Polish (`driving_arrival_polish.py`)

Fixes four vanilla issues at the end of every driving stage:
  1. Shorter lead-in (3.33 s -> 1.33 s):
     Vanilla `$02735C` loads `$FF17C8 = $C8` (200 ticks = 50-tick / 3.33 s lead-in
     before State 1 at `$96`). Setting `$FF17C8 = $AA` (170 = `$96 + 20`) trims the
     lead-in to 20 ticks (1.33 s) while keeping the existing `$AA` & `$9B` radio beeps.
  2. Distance-to-crime counts cleanly down to 0.0 miles:
     - Vanilla `$02572C` divides total road Z by 150 (`$96`), truncates the remainder,
       and clears `$FF1774` (tenths) to 0. Combined with the look-ahead sentinel firing
       ~204 Z-units early and `$027B9E` freezing distance immediately, Stage 1 froze at
       0.4 miles (and later stages at 0.7–1.2 miles).
     - We calibrate initial `(miles, tenths)` at `$02572C` to `(raw_Z - 180) / 15`
       (initializing `$FF17BA = $000F0000` so the first tick doesn't underflow), keep
       the distance ticker & HUD redraw live during the lead-in (`$FF17C8 > $96`)
       while still freezing the mission timer, and clamp `$027C48` at `0.0` instead of
       wrapping to `99.9`.
  3. Snappier auto-braking during "PULLING OVER NOW!":
     - Vanilla `$029092` calls `$0293DA` once per tick (~1.5 s braking from top speed +
       2.0 s pull-over exit anim = ~3.5 s total). Calling `$0293DA` twice per tick cuts
       top-speed auto-braking to ~0.7 s, bringing the total transition to ~2.7 s.
  4. Removes the road-reset trap (`$027A76`):
     - Vanilla `$027A76` cancels pull-over (`clr.w $FF166A`) and resets the entire road
       back to `$FF1638 = $21` if `$FF17C8` hits `1` while the player is still spinning
       out/recentering. Replacing `$027A76` with `rts` lets `$FF166A = 1` persist so
       the car pulls over cleanly as soon as spin-out recovery finishes.
"""

from tools.rom_lib import RomImage

NAME = "Driving Arrival & Pull-Over Polish"
DESCRIPTION = (
    "Shortens arrival lead-in to 1.33s, counts distance cleanly down to 0.0, "
    "speeds up auto-braking pull-over to ~2.7s, and removes the crash road-reset trap."
)

# Tunable constants
LEADIN_TICKS = 20          # 20 ticks @ 15 FPS = 1.33 s (vanilla: 50 ticks = 3.33 s)
ARRIVAL_STATE1_TICK = 0x96 # Vanilla State 1 threshold ($027A3E)
ARRIVAL_INIT_TICKS = ARRIVAL_STATE1_TICK + LEADIN_TICKS  # 0xAA = 170
DIST_CALIBRATION_Z = 180   # Subtracted from raw_Z (~0.2 mi left at sentinel -> hits 0.0 mid-lead-in)
AUTOBRAKE_CALLS = 2        # Calls to $0293DA per tick during auto-brake (vanilla: 1)


def apply(rom: RomImage) -> None:
    # 1. Calibrate initial distance (miles + tenths) at $02572C..$02573B
    cave_init_dist = rom.alloc_asm(f"""
        subi.l  #{DIST_CALIBRATION_Z}, d0
        bge.s   .ok
        moveq   #0, d0
    .ok:
        divu.w  #15, d0
        andi.l  #0xFFFF, d0
        divu.w  #10, d0
        move.w  d0, 0xFF1776
        swap    d0
        move.w  d0, 0xFF1774
        move.l  #0x000F0000, 0xFF17BA
        rts
    """)
    rom.patch_jsr(
        0x02572C,
        cave_init_dist,
        expected=bytes.fromhex("80FC009633C0"),
    )
    rom.nop_range(
        0x025732,
        0x02573C,
        expected=bytes.fromhex("00FF1776427900FF1774"),
    )

    # 2. Shorten lead-in timer from $00C8 (200) to $00AA (170 = $96 + 20 ticks)
    rom.write_u16(0x02735E, ARRIVAL_INIT_TICKS, expected=0x00C8)

    # 3. Remove road-reset trap at $027A76 (if $FF17C8 hits 1 during a late crash)
    rom.write_bytes(
        0x027A76,
        bytes.fromhex("4E754E714E714E71"),  # rts; nop; nop; nop
        expected=bytes.fromhex("B07C000166001920"),
    )

    # 4. Keep distance ticking & redrawing during lead-in ($FF17C8 > $96) while
    #    still freezing the mission timer on arrival ($027B9E..$027BA5)
    cave_arrival_gate = rom.alloc_asm(f"""
        tst.w   0xFF17C8
        beq.s   .normal
        cmpi.w  #0x{ARRIVAL_STATE1_TICK:X}, 0xFF17C8
        bgt.s   .leadin
        jmp     0x027B96
    .leadin:
        jmp     0x027C0E
    .normal:
        jmp     0x027BA6
    """)
    rom.patch_jmp(
        0x027B9E,
        cave_arrival_gate,
        expected=bytes.fromhex("4A7900FF17C8"),
    )
    rom.nop_range(0x027BA4, 0x027BA6, expected=bytes.fromhex("66F0"))

    # 5. Clamp distance at 0.0 instead of wrapping to 99.9 ($027C48..$027C4F)
    cave_dist_clamp = rom.alloc_asm("""
        clr.w   0xFF1776
        clr.w   0xFF1774
        rts
    """)
    rom.patch_jsr(
        0x027C48,
        cave_dist_clamp,
        expected=bytes.fromhex("33FC006300FF"),
    )
    rom.nop_range(0x027C4E, 0x027C50, expected=bytes.fromhex("1776"))

    # 6. Faster auto-braking & full-stop gate during "PULLING OVER NOW!" ($029092..$0290A5)
    #    Calls $0293DA AUTOBRAKE_CALLS times, matches $FF1648 Z-speed deceleration so the
    #    car doesn't lag behind RPM with 32-bit speed ramping, and waits until both RPM < $32
    #    and Z-speed <= $1F40 (then zeros both) before starting the shoulder pull-over anim.
    brake_calls = "\n".join(
        "        moveq   #0, d1\n        jsr     0x000293DA.l"
        for _ in range(AUTOBRAKE_CALLS)
    )
    extra_z_decel = (AUTOBRAKE_CALLS - 1) * 0x1F40
    z_decel_asm = (
        f"""
        move.l  0x00FF1648.l, d0
        sub.l   0x00FF1644.l, d0
        ble.s   .z_synced
        cmpi.l  #0x{extra_z_decel:08X}, d0
        ble.s   .snap_z
        subi.l  #0x{extra_z_decel:08X}, 0x00FF1648.l
        bra.s   .z_synced
    .snap_z:
        move.l  0x00FF1644.l, 0x00FF1648.l
    .z_synced:"""
        if extra_z_decel > 0
        else ""
    )
    cave_fast_autobrake = rom.alloc_asm(f"""
{brake_calls}{z_decel_asm}
        cmpi.w  #0x0032, 0x00FF163C.l
        bge.s   .still_braking
        cmpi.l  #0x00001F40, 0x00FF1648.l
        bgt.s   .still_braking
        clr.w   0x00FF163C.l
        clr.l   0x00FF1644.l
        clr.l   0x00FF1648.l
        jmp     0x000290A6.l
    .still_braking:
        rts
    """)
    rom.patch_jmp(
        0x029092,
        cave_fast_autobrake,
        expected=bytes.fromhex("4EB9000293DA"),
    )
    rom.nop_range(
        0x029098,
        0x0290A6,
        expected=bytes.fromhex("0C79003200FF163C6D0000044E75"),
    )
