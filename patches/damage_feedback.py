"""
patches/damage_feedback.py — Hit blink, hurt SFX, brief i-frames, and short wall-safe knockback.

Vanilla behavior:
  - In `player_take_damage` ($02F972), non-lethal hits (`d1 > 0`) ONLY subtract damage
    from `$FF25AE` and redraw the HUD health bar (`$02B072`).
  - There is NO visual hit flash/blink, NO hurt SFX, NO invulnerability frames, and NO
    knockback. (`$FF254E` and `$FF2550` are death-collapse intro animations that `$02F90E`
    immediately clears to 0 on the same tick whenever `$FF2552 == 0`.)

Patched behavior:
  Uses two unused low-RAM words:
    - `$FF004C` (word): `hurt_iframe_timer` (ticks remaining at 15 FPS)
    - `$FF0048` (word): `hurt_knockback_state` (high byte = ticks remaining, low byte =
      push direction `$04` Left or `$08` Right, opposite of `$FF254C` `player_facing`)
  1. $02F972 (`damage_entry_hook`): Ignores non-lethal damage while `$FF004C > 0`
     (instant-kill hazards with `d0 >= $90` still bypass i-frames).
  2. $02F9C2 (`damage_post_hook`): On non-lethal hits (`d1 > 0`), sets `$FF004C =
     HURT_IFRAMES_TICKS`, arms `$FF0048` knockback opposite `player_facing`, and plays
     the unused hurt grunt SFX `#$0C` via vanilla register-preserving `$030DC2`. On
     lethal hits (`d1 <= 0`), clears `$FF004C` and `$FF0048`.
  3. $0335CA (`knockback_update_hook`): Before `onfoot_player_update` (`$02E7CC`), if
     knockback ticks remain (and player is not action-locked, dying, on an elevator, or
     dive-rolling), shifts `$FF1764` (`player_x`) by `KNOCKBACK_SPEED` px/tick opposite
     facing — wall-checked via `$031014[($FF257A | $FF257C) & 3]` and clamped to
     `[KNOCKBACK_MIN_X, KNOCKBACK_MAX_X]`.
  4. $03367A (`player_blink_hook`): While `$FF004C > 0`, decrements `$FF004C` and hides
     the player sprite on even ticks (`7.5 Hz` classic Genesis hit blink, compatible with
     both normal sprites and `shoot_while_walking`'s composite renderer at `$0336A0`).

Cross-references: docs/MEMORY_MAP.md ($02E7CC, $02F972, $030DC2, $031014, $0335CA, $03367A).
"""

from tools.rom_lib import RomImage

NAME = "Damage Feedback & Knockback"
DESCRIPTION = "Adds hurt SFX, 7.5 Hz sprite blink, brief invulnerability frames, and short wall-safe knockback on non-lethal hits."

# Tunable constants (all timings at 15 FPS / 4 VBlanks per tick)
HURT_IFRAMES_TICKS = 12   # 12 ticks = 0.80s invulnerability & blink
KNOCKBACK_TICKS = 2       # 2 ticks = 0.13s knockback duration
KNOCKBACK_SPEED = 5       # 5 px/tick -> 10 px total knockback
KNOCKBACK_MIN_X = 0x0018  # Left screen clamp for knockback
KNOCKBACK_MAX_X = 0x0118  # Right screen clamp for knockback
LETHAL_BYPASS_DMG = 0x90  # Instant-kill hazards (>= full health) bypass i-frames

# Unused low-RAM addresses (verified 0 references in base ROM and other patches)
RAM_KB_STATE = 0x00FF0048  # byte +0 = ticks remaining, byte +1 = dir ($04=Left, $08=Right)
RAM_IFRAMES = 0x00FF004C   # word = remaining i-frame / blink ticks


def apply(rom: RomImage) -> None:
    if not (1 <= HURT_IFRAMES_TICKS <= 60):
        raise ValueError(f"HURT_IFRAMES_TICKS must be 1..60, got {HURT_IFRAMES_TICKS}")
    if not (0 <= KNOCKBACK_TICKS <= 15):
        raise ValueError(f"KNOCKBACK_TICKS must be 0..15, got {KNOCKBACK_TICKS}")
    if not (0 <= KNOCKBACK_SPEED <= 16):
        raise ValueError(f"KNOCKBACK_SPEED must be 0..16, got {KNOCKBACK_SPEED}")

    kb_left_word = (KNOCKBACK_TICKS << 8) | 0x04
    kb_right_word = (KNOCKBACK_TICKS << 8) | 0x08

    # Expose i-frame timer so later patches (e.g. onfoot_bugfixes respawn i-frames) can reuse it
    rom.hurt_iframes_ram = RAM_IFRAMES  # type: ignore[attr-defined]

    # 1. Entry i-frames gate at $02F972 (replaces 6-byte `tst.w $ff2522.l`)
    damage_entry_hook = rom.alloc_asm(f"""
        tst.w   0x00FF2522.l
        bne.b   .ignore
        tst.w   0x00FF2520.l
        bne.b   .ignore
        cmpi.w  #0x{LETHAL_BYPASS_DMG:04X}, d0
        bge.b   .allow
        tst.w   0x{RAM_IFRAMES:08X}.l
        bne.b   .ignore
    .allow:
        jmp     0x0002F982.l
    .ignore:
        rts
    """)

    # 2. Post-damage trigger at $02F9C2 (replaces 6-byte `move.w d1, $ff25ae.l`)
    #    Preserves all registers (calls register-safe $030DC2 for SFX #$0C).
    damage_post_hook = rom.alloc_asm(f"""
        move.w  d1, 0x00FF25AE.l
        tst.w   d1
        ble.b   .lethal
        move.w  #{HURT_IFRAMES_TICKS}, 0x{RAM_IFRAMES:08X}.l
        /* Push opposite player_facing ($FF254C: $04=Left -> push Right $08; else Left $04) */
        btst    #2, 0x00FF254D.l
        bne.b   .push_right
        move.w  #0x{kb_left_word:04X}, 0x{RAM_KB_STATE:08X}.l
        bra.b   .play_sfx
    .push_right:
        move.w  #0x{kb_right_word:04X}, 0x{RAM_KB_STATE:08X}.l
    .play_sfx:
        jmp     0x00030DC2.l
    .lethal:
        clr.w   0x{RAM_IFRAMES:08X}.l
        clr.w   0x{RAM_KB_STATE:08X}.l
        rts
    """)

    # 3. Wall-safe knockback step at $0335CA (replaces 6-byte `jsr $02e7cc.l`)
    knockback_update_hook = rom.alloc_asm(f"""
        tst.b   0x{RAM_KB_STATE:08X}.l
        beq.w   .run_player
        /* Cancel knockback if locked, dying, on elevator, or dive-rolling */
        tst.w   0x00FF0022.l
        bne.w   .cancel_kb
        tst.w   0x00FF2552.l
        bne.w   .cancel_kb
        tst.w   0x00FF256C.l
        bne.w   .cancel_kb
        tst.w   0x00FF251E.l
        bne.w   .cancel_kb

        subq.b  #1, 0x{RAM_KB_STATE:08X}.l

        /* Check wall-block mask ($031014[($FF257A | $FF257C) & 3]) against knockback dir */
        moveq   #0, d0
        move.b  0x{RAM_KB_STATE + 1:08X}.l, d0
        moveq   #0, d2
        move.b  0x00FF257A.l, d2
        or.b    0x00FF257C.l, d2
        andi.w  #3, d2
        add.w   d2, d2
        lea     0x00031014.l, a0
        and.w   (a0, d2.w), d0
        beq.b   .cancel_kb

        move.w  0x00FF1764.l, d1
        btst    #2, d0
        beq.b   .kb_right
        subi.w  #{KNOCKBACK_SPEED}, d1
        cmpi.w  #0x{KNOCKBACK_MIN_X:04X}, d1
        bge.b   .store_x
        move.w  #0x{KNOCKBACK_MIN_X:04X}, d1
        bra.b   .store_x
    .kb_right:
        addi.w  #{KNOCKBACK_SPEED}, d1
        cmpi.w  #0x{KNOCKBACK_MAX_X:04X}, d1
        ble.b   .store_x
        move.w  #0x{KNOCKBACK_MAX_X:04X}, d1
    .store_x:
        move.w  d1, 0x00FF1764.l
        bra.b   .run_player
    .cancel_kb:
        clr.w   0x{RAM_KB_STATE:08X}.l
    .run_player:
        jmp     0x0002E7CC.l
    """)

    # 4. 7.5 Hz player sprite blink at $03367A (replaces 6-byte `move.w $ff0052.l, d0`)
    #    Cleanly coexists with `shoot_while_walking` at $0336A0.
    player_blink_hook = rom.alloc_asm(f"""
        tst.w   0x{RAM_IFRAMES:08X}.l
        beq.b   .draw_normal
        move.w  0x{RAM_IFRAMES:08X}.l, d0
        subq.w  #1, 0x{RAM_IFRAMES:08X}.l
        btst    #0, d0
        bne.b   .draw_normal
        clr.w   0x00FF0054.l
        clr.w   0x00FF0056.l
        addq.l  #4, a7
        jmp     0x000336A6.l
    .draw_normal:
        move.w  0x00FF0052.l, d0
        rts
    """)

    # 5. Clear hurt scratch RAM on every on-foot stage init ($02AA10: clr.w $ff002a.l)
    #    so damage blink/knockback can never carry across stage transitions or soft resets.
    onfoot_init_clear_hook = rom.alloc_asm(f"""
        clr.w   0x00FF002A.l
        clr.w   0x{RAM_IFRAMES:08X}.l
        clr.w   0x{RAM_KB_STATE:08X}.l
        rts
    """)

    rom.patch_jmp(0x02F972, damage_entry_hook, expected=bytes.fromhex("4A7900FF2522"))
    rom.patch_jsr(0x02F9C2, damage_post_hook, expected=bytes.fromhex("33C100FF25AE"))
    rom.patch_jsr(0x0335CA, knockback_update_hook, expected=bytes.fromhex("4EB90002E7CC"))
    rom.patch_jsr(0x03367A, player_blink_hook, expected=bytes.fromhex("303900FF0052"))
    rom.patch_jsr(0x02AA10, onfoot_init_clear_hook, expected=bytes.fromhex("427900FF002A"))
