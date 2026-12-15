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
     (e.g., 4 -> 2:00, 5 -> 2:30, 6 -> 3:00, 3 -> 1:30, 8 -> 4:00, 7 -> 3:30, 9 -> 4:30).

Cross-references: docs/MEMORY_MAP.md ($0256E0, $027BB8, $02A4A2, $02AA5A, $02F9E4, $FF1734, $FF1778, $FF177A, $FF17B6, $FF264C).
"""

from tools.rom_lib import RomImage

NAME = "Real-Time Mission Timers"
DESCRIPTION = "Fixes on-foot (3x) and driving (5x) timers to exact 1:1 real time (60 VBlanks/sec) with rebalanced MM:SS durations for all 11 driving (1:15–1:45) and on-foot (1:30–4:30) stages."

# Tunable: sub-second ticks minus 1 at 15 FPS (14 => 15 ticks * 4 VBlanks = 60 VBlanks = 1.000s NTSC)
ONFOOT_TICKS_PER_SECOND_MINUS_1 = 14   # Vanilla: 4 (20 frames = 3x speed)
DRIVING_TICKS_PER_SECOND_MINUS_1 = 14  # Vanilla: 2 (12 frames = 5x speed)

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
    5:  (2, 30),  # Mike Metak      (vanilla 5 -> 2:30)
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

    # 1. Fix on-foot timer tick rate: `move.w #$4, $ff264c.l` ($02FA16) -> 14 (60 VBlanks/sec)
    rom.write_u16(0x02FA18, ONFOOT_TICKS_PER_SECOND_MINUS_1, expected=0x0004)

    # 2. Fix driving timer tick rate: `move.w #$2, $ff17b6.l` ($027BC4) -> 14 (60 VBlanks/sec)
    rom.write_u16(0x027BC6, DRIVING_TICKS_PER_SECOND_MINUS_1, expected=0x0002)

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

    # 4. Hook $025700 (`clr.w $ff177a.l`) to load driving seconds from byte +7 of $02A4A2[mission*8]
    #    and prime $FF17B6 so the opening second lasts a full 1.000 real second.
    #    On entry at $025700: a6 = &$02A4A2[mission*8], a0 = road ptr (must preserve), d0 free.
    load_driving_seconds = rom.alloc_asm(f"""
        moveq   #0, d0
        move.b  7(a6), d0
        move.w  d0, 0x00FF177A.l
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

    # 6. Hook $02AA6E (`clr.w $ff177a.l`) to load on-foot seconds from byte +6 of $02A4A2[mission*8]
    #    and prime $FF264C so the opening second lasts a full 1.000 real second.
    #    On entry at $02AA6E: a0 = $02A4A2, d0 = mission * 8, $FF1778 already set.
    load_onfoot_seconds = rom.alloc_asm(f"""
        moveq   #0, d1
        move.b  6(a0, d0.w), d1
        move.w  d1, 0x00FF177A.l
        move.w  #{ONFOOT_TICKS_PER_SECOND_MINUS_1}, 0x00FF264C.l
        rts
    """)
    rom.patch_jsr(0x02AA6E, load_onfoot_seconds, expected=bytes.fromhex("427900FF177A"))
