"""
patches/manifest.py — Ordered registry of Technocop-Reslopped patches.

Each entry is (module_name, enabled):
  - module_name: Python module inside patches/ exporting:
        NAME: str
        DESCRIPTION: str
        def apply(rom: RomImage) -> None: ...
  - enabled: bool — flip to False to disable a patch cleanly for A/B testing.
"""

PATCHES: list[tuple[str, bool]] = [
    ("snappy_hold_duck", True),
    ("snappy_shoot", True),
    ("no_reload", True),
    ("tighter_scroll_deadzone", True),
    ("shoot_while_walking", True),
    ("realtime_mission_timer", True),
    ("unlimited_stamina", True),
    ("driving_arrival_polish", True),
]
