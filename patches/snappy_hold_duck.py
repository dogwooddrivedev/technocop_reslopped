"""
patches/snappy_hold_duck.py — Snappy 1-transition-frame crouch/stand + hold-to-duck.

Vanilla behavior (on-foot main loop runs at 15 FPS / 4 VBlanks per tick):
  - $FF251A (`crouch_step`) steps 0 -> 1 -> 2 -> 3 -> 4 (+1/tick at $02EC74) when Down is held,
    taking 4 game ticks (16 VBlanks / ~267 ms) to reach full crouch (step 4).
  - Releasing Down keeps the player sticky-crouched ($02ECDC checks $FF251C == 0 -> bra $02EC68)
    until the player presses Up ($02EA20 sets $FF251C = 1).
  - Standing up steps 4 -> 3 -> 2 -> 1 -> 0 (-1/tick at $02ECCA), taking another 4 ticks (16 VBlanks).

Patched behavior:
  - Step delta changed from 1 to 2 (`0 <-> 2 <-> 4`): 1 intermediate transition frame (frame 2)
    each way -> 2 game ticks (8 VBlanks / ~133 ms) for full duck or full stand.
  - Hold-to-duck: removes the sticky-crouch check at $02ECDC-$02ECE3 so releasing Down always
    immediately steps back toward standing (`4 -> 2 -> 0` or `2 -> 0`).
  - Immediate mid-animation reversal:
      * Releasing Down mid-duck (at step 2) immediately reverses to standing (`2 -> 0`).
      * Pressing Down mid-stand (at step 2) immediately reverses back to ducking (`2 -> 4`).
  - Post-crouched-shot release: NOPs `ori.w #2, d0` at $02F59E so releasing Down during a crouched
    shot transitions cleanly into the snappy stand-up animation instead of forcing a crouch frame.

Cross-references: docs/MEMORY_MAP.md ($02EC46, $02ECCA, $02ECDC, $02F562, $FF251A, $FF251C).
"""

from tools.rom_lib import RomImage

NAME = "Snappy Hold-to-Duck"
DESCRIPTION = "2-tick (1 transition frame) duck/stand with hold-to-duck and instant mid-animation reversal."

# Tunable: 2 = snappy (1 transition frame: 0<->2<->4, 8 VBlanks), 4 = instant (0<->4, 4 VBlanks)
CROUCH_STEP_DELTA = 2


def apply(rom: RomImage) -> None:
    if CROUCH_STEP_DELTA not in (1, 2, 4):
        raise ValueError(f"CROUCH_STEP_DELTA must divide 4 (1, 2, or 4), got {CROUCH_STEP_DELTA}")

    # 1. Duck step: addq.w #1, $ff251a.l -> addq.w #CROUCH_STEP_DELTA, $ff251a.l
    rom.write_asm(
        0x02EC74,
        f"addq.w #{CROUCH_STEP_DELTA}, 0x00FF251A.l",
        expected=bytes.fromhex("527900FF251A"),
        max_len=6,
    )

    # 2. Stand step: subq.w #1, $ff251a.l -> subq.w #CROUCH_STEP_DELTA, $ff251a.l
    rom.write_asm(
        0x02ECCA,
        f"subq.w #{CROUCH_STEP_DELTA}, 0x00FF251A.l",
        expected=bytes.fromhex("537900FF251A"),
        max_len=6,
    )

    # 3. Hold-to-duck: replace sticky-crouch check (`tst.w $ff251c.l; beq.b $2ec68`) at
    #    $02ECDC..$02ECE4 with `clr.w $ff253e.l; nop` so releasing Down immediately clears
    #    crouch_shoot_flag (mirroring vanilla's $02EA40 Up-to-stand clear) and falls through
    #    to `bra.b $2ecca`.
    rom.write_asm(
        0x02ECDC,
        """
        clr.w   0x00FF253E.l
        nop
        """,
        expected=bytes.fromhex("4A7900FF251C6784"),
        max_len=8,
    )

    # 4. Post-crouched-shot release: remove `ori.w #2, d0` at $02F59E so real Down state in d0
    #    decides whether to remain crouched or immediately stand up after firing crouched.
    rom.nop_range(
        0x02F59E,
        0x02F5A2,
        expected=bytes.fromhex("00400002"),
    )

    # 5. Disable vestigial `$FF251C = 1` write on Up while crouched ($02EA38..$02EA40),
    #    which is unused under hold-to-duck and could trigger $02F56C -> $02F586's 5-tick
    #    standing holster fallback if Up was pressed during a crouched shot.
    rom.nop_range(
        0x02EA38,
        0x02EA40,
        expected=bytes.fromhex("33FC000100FF251C"),
    )
