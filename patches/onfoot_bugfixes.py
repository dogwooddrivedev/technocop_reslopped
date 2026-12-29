"""
patches/onfoot_bugfixes.py — Fixes verified stock-ROM bugs in on-foot gameplay & sprite system.

Each fix is individually toggleable via the FIX_* constants below.

1. FIX_MAGNUM_RAYCAST ($02F652, $02E334):
   Vanilla `onfoot_spawn_projectile` ($02F5F4) overwrites the muzzle X in d1 with the
   net sprite ID (`move.w #$22, d1` at $02F634) right before the Magnum wall raycast
   loop ($02F65E). The raycast therefore starts at screen X = 34/35 instead of the gun:
   shooting LEFT never checks the columns between the player and X=35, so bullets fly
   straight through walls on your left. Fix: reload d1 from the bullet's stored muzzle
   X (`-$10(a1)`) before the loop. Also NOPs the stray `addi.w #1, $8(a1)` + dead
   `cmpi` at $02E334 that made bullets move +33 px/tick right vs -31 px/tick left.

2. FIX_LANDMINE_NULL ($02FFDA, $03001C):
   Stepping on a landmine (tile 9) does `clr.l $FF2572` as a makeshift "is mine" flag
   and never restores it until the next `$02FE30` call, so the enemy-projectile and
   net wall checks later that tick ($02E14A, $02E3EA) and the dive-roll / Magnum
   raycast checks early next tick ($02ED0C, $02F682) read the 68000 vector table as
   collision tiles. The explosion spawn also writes `$1c(a1) = 4` unconditionally
   even when `$02DEBA` failed to allocate a slot (a1 = $FF2A0C -> Enemy Slot 0, or
   the caller's stale a1 when the Y range check fails). Fix: re-implement the mine
   path in a cave that leaves $FF2572 intact and only writes $1c(a1) for a valid slot.

3. FIX_EXPLOSION_HITBOX ($02E28E):
   The grenade/mine explosion hit test is the only caller of the 32-bit
   `aabb_overlap_1d` ($026B8C) that forgets `ext.l d0..d3` (stale upper words). It
   also ignores dive-rolls ($FF251E) and elevators ($FF256C). Fix: sign-extend all
   four registers and skip the hit while rolling, riding an elevator, or dying.

4. FIX_DEATH_GUARD ($02F982):
   `player_take_damage` never checks whether the player is already dying ($FF2552),
   so a second hit on the corpse (e.g. an explosion) drains another life. Fix: ignore
   all damage while $FF2552 != 0. (Hooked after damage_feedback's $02F972 entry gate.)

5. FIX_RESPAWN_STATE ($02F8FC):
   Respawn clears only $FF0022 and refills health, leaving roll/crouch/shoot state
   stale (dying mid-roll resumes the roll) and granting zero invulnerability. Fix:
   clear transient action state and, if damage_feedback is enabled, grant
   RESPAWN_IFRAMES_TICKS of blink invulnerability via its $FF004C timer.

6. FIX_WOUNDED_COOLDOWN ($02C456):
   Once a non-boss enemy is wounded, vanilla halves its attack-cooldown mask `$f(a1)`
   EVERY tick ($0F -> $07 -> $03 -> $01 -> $00 in 4 ticks), so wounded enemies attack
   nonstop. Fix: only halve while the result stays >= WOUNDED_MIN_MASK.

7. FIX_SAT_OVERFLOW ($0008CA, $00098E, $0009C8):
   Neither `draw_metasprite` nor `emit_sat_sprite` caps the 80-entry hardware sprite
   table, so >80 sprites overflow past $FF059D into the VRAM cache template; and
   `sat_reverse_and_dma` loops 65,536 times if zero sprites were emitted. Fix: drop
   sprites beyond 80 and emit a single blank terminator when the list is empty.

8. FIX_ATTACK2_CROUCH ($02D022):
   Enemy attack type 2 only checks $FF251A (crouch_step) and forgets $FF253E
   (crouch_shoot_flag), so Down+Fire from standing still takes $18 damage. Fix: skip
   when either $FF251A != 0 or $FF253E != 0.

9. FIX_LIVES_HUD_ZERO ($02F850):
   `moveq #4, d4` (typo for `moveq #0, d4`) causes 0 remaining lives to blank only
   the leftmost pip instead of all 5 pips. Fix: `moveq #0, d4`.

10. FIX_PICKUP_CAP ($02E020):
   The collected-pickup / triggered-mine array at $FF2BAC (6 bytes/entry, count in
   $FF2624) has no cap; past 40 entries ($F0 bytes) it overflows straight into
   $FF2C9C (VBlank PCM audio mixer state). Fix: cap appends at 40 entries.

Cross-references: docs/MEMORY_MAP.md ($00083C, $00098E, $0009BC, $02C43A, $02E070,
$02F5F4, $02F89E, $02F972, $02FE30, $FF2552, $FF2572).
"""

from tools.rom_lib import RomImage

NAME = "On-Foot Stock Bugfixes"
DESCRIPTION = (
    "Fixes stock bugs: Magnum shots passing through left walls, landmine NULL map pointer, "
    "explosion hitbox/double-death, stale respawn state, wounded-enemy attack spam, SAT overflow, "
    "crouch-shoot hit check, lives HUD 0-pip typo, and pickup array PCM overflow."
)

# Toggles
FIX_MAGNUM_RAYCAST = True
FIX_LANDMINE_NULL = True
FIX_EXPLOSION_HITBOX = True
FIX_DEATH_GUARD = True
FIX_RESPAWN_STATE = True
FIX_WOUNDED_COOLDOWN = True
FIX_SAT_OVERFLOW = True
FIX_ATTACK2_CROUCH = True
FIX_LIVES_HUD_ZERO = True
FIX_PICKUP_CAP = True

# Tunables
RESPAWN_IFRAMES_TICKS = 30   # 30 ticks @ 15 FPS = 2.0s blink invulnerability after respawn
WOUNDED_MIN_MASK = 0x07      # Wounded enemies attack-check at most every 8 ticks (~0.53s)
SAT_MAX_SPRITES = 80         # Genesis H40 hardware sprite limit ($FF160C link counter starts at 1)
PICKUP_MAX_ENTRIES = 40      # 40 * 6 = 240 ($F0) bytes: $FF2BAC..$FF2C9B (stops before $FF2C9C PCM)

PROJ_SLOTS_START = 0x00FF290C
PROJ_SLOTS_END = 0x00FF2A0C   # 8 slots x $20 bytes


def _fix_magnum_raycast(rom: RomImage) -> None:
    cave = rom.alloc_asm("""
        tst.w   0x00FF257E.l
        bne.s   .net_gun
        move.w  d0, d5
        move.w  -0x10(a1), d1
        rts
    .net_gun:
        addq.l  #4, a7
        rts
    """)
    rom.patch_jsr(0x02F652, cave, expected=bytes.fromhex("4A7900FF257E"))
    rom.nop_range(0x02F658, 0x02F65E, expected=bytes.fromhex("66009D423A00"))

    # Symmetric bullet speed: remove stray `addi.w #1, $8(a1)` + dead `cmpi.w #2, $8(a1)`
    rom.nop_range(0x02E334, 0x02E340, expected=bytes.fromhex("0669000100080C6900020008"))


def _fix_landmine_null(rom: RomImage) -> None:
    cave = rom.alloc_asm(f"""
        movem.l d0-d1/d7/a0, -(a7)
        move.w  d2, d0
        lea     (a0, d6.w), a0
        move.l  a0, d1
        jsr     0x0002DFF4.l
        tst.w   d7
        bne.s   .done
        move.l  a0, d0
        jsr     0x0002DCBC.l
        moveq   #0, d0
        moveq   #0, d3
        addi.w  #0x12, d1
        addi.w  #0x16, d2
        suba.l  a1, a1
        jsr     0x0002DEBA.l
        cmpa.l  #0x{PROJ_SLOTS_START:08X}, a1
        blo.s   .done
        cmpa.l  #0x{PROJ_SLOTS_END:08X}, a1
        bhs.s   .done
        move.w  #4, 0x1C(a1)
    .done:
        movem.l (a7)+, d0-d1/d7/a0
        jmp     0x00030026.l
    """)
    rom.patch_jmp(0x02FFDA, cave, expected=bytes.fromhex("42B900FF2572"))


def _fix_explosion_hitbox(rom: RomImage) -> None:
    cave = rom.alloc_asm("""
        ext.l   d0
        ext.l   d1
        ext.l   d2
        ext.l   d3
        moveq   #0, d5
        tst.w   0x00FF2552.l
        bne.s   .skip
        tst.w   0x00FF251E.l
        bne.s   .skip
        tst.w   0x00FF256C.l
        bne.s   .skip
        jmp     0x00026B8C.l
    .skip:
        rts
    """)
    rom.patch_jsr(0x02E28E, cave, expected=bytes.fromhex("7A004EB90002"))
    rom.nop_range(0x02E294, 0x02E296, expected=bytes.fromhex("6B8C"))


def _fix_death_guard(rom: RomImage) -> None:
    cave = rom.alloc_asm("""
        tst.w   0x00FF2552.l
        bne.s   .ignore
        move.w  0x00FF25AE.l, d1
        rts
    .ignore:
        addq.l  #4, a7
        rts
    """)
    rom.patch_jsr(0x02F982, cave, expected=bytes.fromhex("323900FF25AE"))


def _fix_respawn_state(rom: RomImage) -> None:
    iframes_ram = getattr(rom, "hurt_iframes_ram", None)
    iframes_asm = (
        f"move.w  #{RESPAWN_IFRAMES_TICKS}, 0x{iframes_ram:08X}.l" if iframes_ram else ""
    )
    cave = rom.alloc_asm(f"""
        clr.w   0x00FF0022.l
        clr.w   0x00FF251E.l
        clr.w   0x00FF251A.l
        clr.w   0x00FF251C.l
        clr.w   0x00FF253E.l
        clr.w   0x00FF2540.l
        clr.w   0x00FF2542.l
        clr.w   0x00FF2544.l
        clr.w   0x00FF253C.l
        clr.w   0x00FF258C.l
        clr.w   0x00FF2570.l
        clr.w   0x00FF2518.l
        {iframes_asm}
        rts
    """)
    rom.patch_jsr(0x02F8FC, cave, expected=bytes.fromhex("427900FF0022"))


def _fix_wounded_cooldown(rom: RomImage) -> None:
    cave = rom.alloc_asm(f"""
        move.b  0x0F(a1), d7
        lsr.b   #1, d7
        cmpi.b  #0x{WOUNDED_MIN_MASK:02X}, d7
        blo.s   .keep
        move.b  d7, 0x0F(a1)
    .keep:
        rts
    """)
    rom.patch_jsr(0x02C456, cave, expected=bytes.fromhex("1E29000FE20F"))
    rom.nop_range(0x02C45C, 0x02C460, expected=bytes.fromhex("1347000F"))


def _fix_sat_overflow(rom: RomImage) -> None:
    link_cap = SAT_MAX_SPRITES + 1

    # draw_metasprite per-piece loop head ($0008CA): stop emitting once 80 sprites are queued
    meta_cave = rom.alloc_asm(f"""
        cmpi.w  #{link_cap}, d5
        bhs.s   .full
        move.w  a2, d1
        move.w  a3, d2
        move.w  a4, d4
        moveq   #0, d0
        rts
    .full:
        addq.l  #4, a7
        move.w  d5, 0x00FF160C.l
        rts
    """)
    rom.patch_jsr(0x0008CA, meta_cave, expected=bytes.fromhex("320A340B380C"))
    rom.nop_range(0x0008D0, 0x0008D2, expected=bytes.fromhex("7000"))

    # emit_sat_sprite ($00098E): drop the sprite if the table is full
    emit_cave = rom.alloc_asm(f"""
        cmpi.w  #{link_cap}, 0x00FF160C.l
        bhs.s   .full
        movea.l 0x00FF1606.l, a0
        rts
    .full:
        addq.l  #4, a7
        rts
    """)
    rom.patch_jsr(0x00098E, emit_cave, expected=bytes.fromhex("207900FF1606"))

    # sat_reverse_and_dma ($0009C8): zero sprites -> single blank terminator, skip copy loop
    reverse_cave = rom.alloc_asm("""
        move.w  0x00FF160C.l, d7
        cmpi.w  #2, d7
        bhs.s   .ok
        addq.l  #4, a7
        clr.l   0x00FF031E.l
        clr.l   0x00FF0322.l
        jmp     0x000009F2.l
    .ok:
        rts
    """)
    rom.patch_jsr(0x0009C8, reverse_cave, expected=bytes.fromhex("3E3900FF160C"))


def _fix_attack2_crouch(rom: RomImage) -> None:
    # $02D022: tst.w $ff251a.l; bne.b $2d044 -> also skip during active crouched shot
    # ($FF2544 != 0 && $FF253E != 0), without ever treating stale $FF253E as crouched.
    cave = rom.alloc_asm("""
        tst.w   0x00FF251A.l
        bne.s   .crouched
        tst.w   0x00FF2544.l
        beq.s   .crouched
        tst.w   0x00FF253E.l
    .crouched:
        rts
    """)
    rom.patch_jsr(0x02D022, cave, expected=bytes.fromhex("4A7900FF251A"))


def _fix_lives_hud_zero(rom: RomImage) -> None:
    # $02F850: moveq #4, d4 (0x7804) -> moveq #0, d4 (0x7800)
    rom.write_u16(0x02F850, 0x7800, expected=0x7804)


def _fix_pickup_cap(rom: RomImage) -> None:
    # $02E020: cap $FF2624 at PICKUP_MAX_ENTRIES (40) before writing into $FF2BAC
    cave = rom.alloc_asm(f"""
        cmpi.w  #{PICKUP_MAX_ENTRIES}, 0x00FF2624.l
        bhs.s   .full
        lea     0x00FF2BAC.l, a2
        rts
    .full:
        addq.l  #4, a7
        moveq   #0, d7
        rts
    """)
    rom.patch_jsr(0x02E020, cave, expected=bytes.fromhex("45F900FF2BAC"))


def apply(rom: RomImage) -> None:
    if not (0 <= WOUNDED_MIN_MASK <= 0xFF):
        raise ValueError(f"WOUNDED_MIN_MASK must be 0..255, got {WOUNDED_MIN_MASK}")
    if not (1 <= SAT_MAX_SPRITES <= 80):
        raise ValueError(f"SAT_MAX_SPRITES must be 1..80, got {SAT_MAX_SPRITES}")
    if not (1 <= PICKUP_MAX_ENTRIES <= 40):
        raise ValueError(f"PICKUP_MAX_ENTRIES must be 1..40, got {PICKUP_MAX_ENTRIES}")

    if FIX_MAGNUM_RAYCAST:
        _fix_magnum_raycast(rom)
    if FIX_LANDMINE_NULL:
        _fix_landmine_null(rom)
    if FIX_EXPLOSION_HITBOX:
        _fix_explosion_hitbox(rom)
    if FIX_DEATH_GUARD:
        _fix_death_guard(rom)
    if FIX_RESPAWN_STATE:
        _fix_respawn_state(rom)
    if FIX_WOUNDED_COOLDOWN:
        _fix_wounded_cooldown(rom)
    if FIX_SAT_OVERFLOW:
        _fix_sat_overflow(rom)
    if FIX_ATTACK2_CROUCH:
        _fix_attack2_crouch(rom)
    if FIX_LIVES_HUD_ZERO:
        _fix_lives_hud_zero(rom)
    if FIX_PICKUP_CAP:
        _fix_pickup_cap(rom)
