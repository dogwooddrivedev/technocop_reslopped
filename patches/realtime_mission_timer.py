"""
patches/realtime_mission_timer.py — 1:1 real-time driving & on-foot timers + revised durations (MM:SS).

Vanilla behavior:
  - Both driving ($033188–$0332D6) and on-foot ($033428) main loops pace to 15 FPS
    (4 VBlanks per tick at 60 Hz NTSC via $FF006C = 4).
  - On-foot timer ($02F9E4 / $02FA0C): sub-second divider $FF264C reloads to #$0004 at $02FA16
    (5 ticks * 4 VBlanks = 20 frames = 1/3 real second -> 3x real time, 20s per displayed minute).
  - Driving timer ($027BB8): sub-second divider $FF17B6 reloads to #$0002 at $027BC4
    (3 ticks * 4 VBlanks = 12 frames = 1/5 real second -> 5x real time, 12s per displayed minute).
  - Master mission table at $02A4A2 (8 bytes/entry, 1-indexed by $FF1734 = 1..11):
      * +0..+3: road/mission pointer
      * +4: driving mission minutes ($0256F6 -> $FF1778, seconds $FF177A = 0)
      * +5: on-foot mission minutes ($02AA64 -> $FF1778, seconds $FF177A = 0)
      * +6..+7: unused (0x00, 0x00) in vanilla ROM.

Patched behavior:
  1. Sets both sub-second dividers to 14 (15 ticks * 4 VBlanks = 60 VBlanks = 1.000 real second NTSC):
      * On-foot ($02FA18): 4 -> 14
      * Driving ($027BC6): 2 -> 14
  2. Stores per-mission driving (minutes, seconds) in $02A4A2 bytes (+4, +7) and hooks $025700
     (replacing `clr.w $ff177a.l`) to load seconds from byte +7 into $FF177A and prime $FF17B6 = 14
     so the first second lasts a full 1.000 real second.
     Driving times are rounded from vanilla's actual real-time budgets (5x clock):
       * Missions 1–7: 1:12 -> 1:15
       * Mission 8:    1:24 -> 1:25
       * Mission 9:    1:36 -> 1:35
       * Missions 10–11: 1:48 -> 1:45
  3. Stores per-mission on-foot (minutes, seconds) in $02A4A2 bytes (+5, +6) and hooks $02AA6E
     (replacing `clr.w $ff177a.l`) to load seconds from byte +6 into $FF177A and prime $FF264C = 14.
     On-foot mission times are set to half their vanilla minute count in real time
     (e.g., 4 -> 2:00, 5 -> 2:30, 6 -> 3:00, 3 -> 1:30, 8 -> 4:00, 7 -> 3:30, 9 -> 4:30),
     with +0:30 added to Mission 5 (Mike Metak: 2:30 -> 3:00) based on playtest feedback.
  4. Freezes the on-foot countdown timer once the stage boss is encountered ($FF1798 != 0,
     set by $02B606 when "SUSPECT LOCATED!" triggers), keeping the remaining time displayed
     on the wrist HUD instead of ticking down pointlessly during the boss fight and exit.

Cross-references: docs/MEMORY_MAP.md ($0256E0, $027BB8, $02A4A2, $02AA5A, $02B582, $02F9E4, $FF1734, $FF1778, $FF177A, $FF1798, $FF17B6, $FF264C).
"""

from tools.rom_lib import RomImage

NAME = "Real-Time Mission Timers"
DESCRIPTION = "Fixes on-foot (3x) and driving (5x) timers to exact 1:1 real time (60 VBlanks/sec) with rebalanced MM:SS durations for all 11 driving (1:15–1:45) and on-foot (1:30–4:30) stages, and freezes the on-foot timer once the boss is encountered."

# Tunable: sub-second ticks minus 1 at 15 FPS (14 => 15 ticks * 4 VBlanks = 60 VBlanks = 1.000s NTSC)
ONFOOT_TICKS_PER_SECOND_MINUS_1 = 14   # Vanilla: 4 (20 frames = 3x speed)
DRIVING_TICKS_PER_SECOND_MINUS_1 = 14  # Vanilla: 2 (12 frames = 5x speed)
VANILLA_ONFOOT_SUBTICK = 4
VANILLA_DRIVING_SUBTICK = 2
FREEZE_TIMER_ON_BOSS_LOCATED = True    # Freeze on-foot timer once $FF1798 != 0 ("SUSPECT LOCATED!")

# Runtime option word (set by options_menu.py on title screen; cleared to 0 by starfield exit $03460C):
#   0 = Adjusted (1:1 real time, rebalanced MM:SS)
#   1 = Original (vanilla 5x driving / 3x on-foot speed & original minutes)
#   2 = Off (timer frozen at 9:59, never counts down or expires)
RAM_OPT_TIME_LIMIT = 0x00FF0068

# Master mission table ($02A4A2, 8 bytes/entry, 1-indexed by $FF1734 = 1..11)
# +4 = driving minutes, +7 = driving seconds (unused 0x00 in vanilla)
# +5 = on-foot minutes, +6 = on-foot seconds (unused 0x00 in vanilla)
MISSION_TABLE_ADDR = 0x02A4A2

VANILLA_DRIVING_MINUTES: dict[int, int] = {
    1:  6,  # Dan Butch       (vanilla 5x real: 1:12)
    2:  6,  # Dave Rock       (vanilla 5x real: 1:12)
    3:  6,  # Rob Krull       (vanilla 5x real: 1:12)
    4:  6,  # Bill Drune      (vanilla 5x real: 1:12)
    5:  6,  # Mike Metak      (vanilla 5x real: 1:12)
    6:  6,  # Kevin Zak       (vanilla 5x real: 1:12)
    7:  6,  # Bob Devio       (vanilla 5x real: 1:12)
    8:  7,  # Don John        (vanilla 5x real: 1:24)
    9:  8,  # Mike Grubb      (vanilla 5x real: 1:36)
    10: 9,  # Cam Davie       (vanilla 5x real: 1:48)
    11: 9,  # D.O.A. King Pin (vanilla 5x real: 1:48)
}

# Revised driving mission times (minutes, seconds) rounded from vanilla real time
DRIVING_MISSION_TIMES: dict[int, tuple[int, int]] = {
    1:  (1, 15),  # Dan Butch       (vanilla real 1:12 -> 1:15)
    2:  (1, 15),  # Dave Rock       (vanilla real 1:12 -> 1:15)
    3:  (1, 15),  # Rob Krull       (vanilla real 1:12 -> 1:15)
    4:  (1, 15),  # Bill Drune      (vanilla real 1:12 -> 1:15)
    5:  (1, 15),  # Mike Metak      (vanilla real 1:12 -> 1:15)
    6:  (1, 15),  # Kevin Zak       (vanilla real 1:12 -> 1:15)
    7:  (1, 15),  # Bob Devio       (vanilla real 1:12 -> 1:15)
    8:  (1, 25),  # Don John        (vanilla real 1:24 -> 1:25)
    9:  (1, 35),  # Mike Grubb      (vanilla real 1:36 -> 1:35)
    10: (1, 45),  # Cam Davie       (vanilla real 1:48 -> 1:45)
    11: (1, 45),  # D.O.A. King Pin (vanilla real 1:48 -> 1:45)
}

VANILLA_ONFOOT_MINUTES: dict[int, int] = {
    1: 4,   # Dan Butch
    2: 5,   # Dave Rock
    3: 5,   # Rob Krull
    4: 6,   # Bill Drune
    5: 5,   # Mike Metak
    6: 3,   # Kevin Zak
    7: 8,   # Bob Devio
    8: 5,   # Don John
    9: 8,   # Mike Grubb
    10: 7,  # Cam Davie
    11: 9,  # D.O.A. King Pin
}

# Revised on-foot mission times (minutes, seconds) = half of vanilla displayed minutes, now in real time
ONFOOT_MISSION_TIMES: dict[int, tuple[int, int]] = {
    1:  (2,  0),  # Dan Butch       (vanilla 4 -> 2:00)
    2:  (2, 30),  # Dave Rock       (vanilla 5 -> 2:30)
    3:  (2, 30),  # Rob Krull       (vanilla 5 -> 2:30)
    4:  (3,  0),  # Bill Drune      (vanilla 6 -> 3:00)
    5:  (3,  0),  # Mike Metak      (vanilla 5 -> 2:30, +0:30 playtest -> 3:00)
    6:  (1, 30),  # Kevin Zak       (vanilla 3 -> 1:30)
    7:  (4,  0),  # Bob Devio       (vanilla 8 -> 4:00)
    8:  (2, 30),  # Don John        (vanilla 5 -> 2:30)
    9:  (4,  0),  # Mike Grubb      (vanilla 8 -> 4:00)
    10: (3, 30),  # Cam Davie       (vanilla 7 -> 3:30)
    11: (4, 30),  # D.O.A. King Pin (vanilla 9 -> 4:30)
}


def apply(rom: RomImage) -> None:
    for name, val in [
        ("ONFOOT_TICKS_PER_SECOND_MINUS_1", ONFOOT_TICKS_PER_SECOND_MINUS_1),
        ("DRIVING_TICKS_PER_SECOND_MINUS_1", DRIVING_TICKS_PER_SECOND_MINUS_1),
    ]:
        if not (0 <= val <= 0xFFFF):
            raise ValueError(f"Invalid {name}: {val}")

    # Vanilla minute lookup tables (1-indexed by $FF1734 = 1..11, byte 0 unused)
    vanilla_drv_tbl = rom.alloc(12, align=2)
    rom.write_bytes(
        vanilla_drv_tbl,
        bytes([0] + [VANILLA_DRIVING_MINUTES[m] for m in range(1, 12)]),
    )
    vanilla_foot_tbl = rom.alloc(12, align=2)
    rom.write_bytes(
        vanilla_foot_tbl,
        bytes([0] + [VANILLA_ONFOOT_MINUTES[m] for m in range(1, 12)]),
    )

    # 1. Hook on-foot timer tick ($02F9E4):
    #    - Off (2): skip countdown/expiry and jump straight to $02FA7A so the rest of the
    #      wrist-computer HUD update (including $02FBAC timer blanking) still runs normally.
    #    - Boss located ($FF1798 != 0, if FREEZE_TIMER_ON_BOSS_LOCATED): freeze countdown and
    #      jump to $02FA7A so the frozen remaining time stays displayed on the wrist HUD.
    #    - Original (1) / Adjusted (0): normal logic, with sub-tick reload at $02FA16 hooked.
    boss_freeze_asm = (
        """
        tst.w   0x00FF1798.l
        bne.b   .timer_off
        """
        if FREEZE_TIMER_ON_BOSS_LOCATED
        else ""
    )
    onfoot_timer_entry = rom.alloc_asm(f"""
        clr.w   0x00FF2606.l
        cmpi.w  #2, 0x{RAM_OPT_TIME_LIMIT:08X}.l
        beq.b   .timer_off{boss_freeze_asm}
        jmp     0x0002F9EA.l
    .timer_off:
        jmp     0x0002FA7A.l
    """)
    rom.patch_jmp(0x02F9E4, onfoot_timer_entry, expected=bytes.fromhex("427900FF2606"))

    onfoot_subtick_reload = rom.alloc_asm(f"""
        cmpi.w  #1, 0x{RAM_OPT_TIME_LIMIT:08X}.l
        beq.b   .orig
        move.w  #{ONFOOT_TICKS_PER_SECOND_MINUS_1}, 0x00FF264C.l
        rts
    .orig:
        move.w  #{VANILLA_ONFOOT_SUBTICK}, 0x00FF264C.l
        rts
    """)
    rom.patch_jsr(0x02FA16, onfoot_subtick_reload, expected=bytes.fromhex("33FC000400FF"))
    rom.nop_range(0x02FA1C, 0x02FA1E, expected=bytes.fromhex("264C"))

    # 2. Hook driving timer tick ($027BB8):
    #    - Off (2): skip straight to $027C0E (distance still ticks down, timer never moves).
    #    - Original (1): reload $FF17B6 = 2 (5x real time).
    #    - Adjusted (0): reload $FF17B6 = 14 (1x real time).
    driving_timer_tick = rom.alloc_asm(f"""
        cmpi.w  #2, 0x{RAM_OPT_TIME_LIMIT:08X}.l
        beq.b   .skip_timer
        subi.w  #1, 0x00FF17B6.l
        bge.b   .skip_timer
        cmpi.w  #1, 0x{RAM_OPT_TIME_LIMIT:08X}.l
        beq.b   .orig
        move.w  #{DRIVING_TICKS_PER_SECOND_MINUS_1}, 0x00FF17B6.l
        jmp     0x00027BCC.l
    .orig:
        move.w  #{VANILLA_DRIVING_SUBTICK}, 0x00FF17B6.l
        jmp     0x00027BCC.l
    .skip_timer:
        jmp     0x00027C0E.l
    """)
    rom.patch_jmp(0x027BB8, driving_timer_tick, expected=bytes.fromhex("0479000100FF"))
    rom.nop_range(0x027BBE, 0x027BCC, expected=bytes.fromhex("17B66C00004C33FC000200FF17B6"))

    # 3. Write revised driving (minutes, seconds) for all 11 missions into $02A4A2 bytes (+4, +7)
    for mission_num, (minutes, seconds) in DRIVING_MISSION_TIMES.items():
        if mission_num not in VANILLA_DRIVING_MINUTES:
            raise ValueError(f"Unknown driving mission number: {mission_num} (expected 1..11)")
        if not (0 <= minutes <= 9):
            raise ValueError(f"Driving HUD displays 1 digit for minutes (0..9), got {minutes}")
        if not (0 <= seconds <= 59):
            raise ValueError(f"Driving seconds must be 0..59, got {seconds}")
        base = MISSION_TABLE_ADDR + mission_num * 8
        rom.write_u8(base + 4, minutes, expected=VANILLA_DRIVING_MINUTES[mission_num])
        rom.write_u8(base + 7, seconds, expected=0x00)

    # 4. Hook $025700 (`clr.w $ff177a.l`) to load driving timer according to RAM_OPT_TIME_LIMIT.
    #    On entry at $025700: a6 = &$02A4A2[mission*8], a0 = road ptr (must preserve), d0 free.
    load_driving_seconds = rom.alloc_asm(f"""
        move.w  0x{RAM_OPT_TIME_LIMIT:08X}.l, d0
        cmpi.w  #1, d0
        beq.b   .orig
        cmpi.w  #2, d0
        beq.b   .off
        moveq   #0, d0
        move.b  7(a6), d0
        move.w  d0, 0x00FF177A.l
        move.w  #{DRIVING_TICKS_PER_SECOND_MINUS_1}, 0x00FF17B6.l
        rts
    .orig:
        move.l  a1, -(sp)
        move.w  0x00FF1734.l, d0
        lea.l   0x{vanilla_drv_tbl:08X}.l, a1
        moveq   #0, d0
        move.w  0x00FF1734.l, d0
        move.b  0(a1, d0.w), d0
        andi.w  #0x00FF, d0
        move.w  d0, 0x00FF1778.l
        clr.w   0x00FF177A.l
        move.w  #{VANILLA_DRIVING_SUBTICK}, 0x00FF17B6.l
        move.l  (sp)+, a1
        rts
    .off:
        move.w  #9, 0x00FF1778.l
        move.w  #59, 0x00FF177A.l
        move.w  #{DRIVING_TICKS_PER_SECOND_MINUS_1}, 0x00FF17B6.l
        rts
    """)
    rom.patch_jsr(0x025700, load_driving_seconds, expected=bytes.fromhex("427900FF177A"))

    # 5. Write revised on-foot (minutes, seconds) for all 11 missions into $02A4A2 bytes (+5, +6)
    for mission_num, (minutes, seconds) in ONFOOT_MISSION_TIMES.items():
        if mission_num not in VANILLA_ONFOOT_MINUTES:
            raise ValueError(f"Unknown mission number: {mission_num} (expected 1..11)")
        if not (0 <= minutes <= 9):
            raise ValueError(f"On-foot HUD displays 1 digit for minutes (0..9), got {minutes}")
        if not (0 <= seconds <= 59):
            raise ValueError(f"Seconds must be 0..59, got {seconds}")
        base = MISSION_TABLE_ADDR + mission_num * 8
        rom.write_u8(base + 5, minutes, expected=VANILLA_ONFOOT_MINUTES[mission_num])
        rom.write_u8(base + 6, seconds, expected=0x00)

    # 6. Hook $02AA6E (`clr.w $ff177a.l`) to load on-foot timer according to RAM_OPT_TIME_LIMIT.
    #    On entry at $02AA6E: a0 = $02A4A2, d0 = mission * 8, $FF1778 already set.
    load_onfoot_seconds = rom.alloc_asm(f"""
        move.w  0x{RAM_OPT_TIME_LIMIT:08X}.l, d1
        cmpi.w  #1, d1
        beq.b   .orig
        cmpi.w  #2, d1
        beq.b   .off
        moveq   #0, d1
        move.b  6(a0, d0.w), d1
        move.w  d1, 0x00FF177A.l
        move.w  #{ONFOOT_TICKS_PER_SECOND_MINUS_1}, 0x00FF264C.l
        rts
    .orig:
        move.l  a1, -(sp)
        move.w  0x00FF1734.l, d1
        lea.l   0x{vanilla_foot_tbl:08X}.l, a1
        move.b  0(a1, d1.w), d1
        andi.w  #0x00FF, d1
        move.w  d1, 0x00FF1778.l
        clr.w   0x00FF177A.l
        move.w  #{VANILLA_ONFOOT_SUBTICK}, 0x00FF264C.l
        move.l  (sp)+, a1
        rts
    .off:
        move.w  #9, 0x00FF1778.l
        move.w  #59, 0x00FF177A.l
        move.w  #{ONFOOT_TICKS_PER_SECOND_MINUS_1}, 0x00FF264C.l
        rts
    """)
    rom.patch_jsr(0x02AA6E, load_onfoot_seconds, expected=bytes.fromhex("427900FF177A"))

    # 7. Hide all timer UI text/digits/colon when RAM_OPT_TIME_LIMIT == 2 (Off):
    #    - Driving monitor ($027D4E): swap the 72-byte monitor template ($032B6C) for a copy
    #      with rows 0..1 ("REQUIRED TIME OF / ARRIVAL: 00:00") blanked to spaces, leaving
    #      rows 2..3 ("DISTANCE TO SCENE / OF CRIME: 00.0") intact.
    #    - Driving monitor digits ($027DC2): skip drawing the 3 timer digits and jump straight
    #      to distance digits ($027DF8) with a0 = $FFFFCCB8 ($FFFFCA78 + $20 + $20 + $200).
    #    - On-foot HUD timer ($02FBAC): fill all 4 character cells (M, ':', S1, S0 at $FF8BD2
    #      and $FF8BF2) with space ($20 -> #$BBBB HUD background) so neither digits nor ':' show.
    no_time_monitor_str = (b" " * 36) + bytes(rom.data[0x032B90:0x032BB4])
    assert len(no_time_monitor_str) == 72
    no_time_str_addr = rom.alloc(len(no_time_monitor_str), align=2)
    rom.write_bytes(no_time_str_addr, no_time_monitor_str)

    driving_monitor_label_hook = rom.alloc_asm(f"""
        cmpi.w  #2, 0x{RAM_OPT_TIME_LIMIT:08X}.l
        beq.b   .no_time
        lea.l   0x00032B6C.l, a6
        rts
    .no_time:
        lea.l   0x{no_time_str_addr:08X}.l, a6
        rts
    """)
    rom.patch_jsr(0x027D4E, driving_monitor_label_hook, expected=bytes.fromhex("4DF900032B6C"))

    driving_monitor_digits_hook = rom.alloc_asm(f"""
        cmpi.w  #2, 0x{RAM_OPT_TIME_LIMIT:08X}.l
        beq.b   .skip_time_digits
        lea.l   0xFFFFCA78.l, a0
        jmp     0x00027DC8.l
    .skip_time_digits:
        lea.l   0xFFFFCCB8.l, a0
        jmp     0x00027DF8.l
    """)
    rom.patch_jmp(0x027DC2, driving_monitor_digits_hook, expected=bytes.fromhex("41F9FFFFCA78"))

    onfoot_timer_draw_hook = rom.alloc_asm(f"""
        lea.l   0x00FF8BD2.l, a0
        cmpi.w  #2, 0x{RAM_OPT_TIME_LIMIT:08X}.l
        bne.b   .draw_normal
        moveq   #0x20, d0
        moveq   #0, d1
        jsr     0x000013A8.l
        moveq   #0x20, d0
        moveq   #2, d1
        jsr     0x000013A8.l
        adda.w  #0x20, a0
        moveq   #0x20, d0
        moveq   #0, d1
        jsr     0x000013A8.l
        moveq   #0x20, d0
        moveq   #2, d1
        jmp     0x000013A8.l
    .draw_normal:
        jmp     0x0002FBB2.l
    """)
    rom.patch_jmp(0x02FBAC, onfoot_timer_draw_hook, expected=bytes.fromhex("41F900FF8BD2"))
