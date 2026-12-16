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
    # Magnum reload mode (mutually exclusive — flip these two booleans to switch instantly):
    ("no_reload", False),         # Unlimited Magnum shooting (no reload)
    ("tighter_scroll_deadzone", True),
    ("shoot_while_walking", True),
    ("animated_reload", True),    # 10-round Magnum mag with 0.67s animated reload + SFX (after shoot_while_walking)
    ("realtime_mission_timer", True),
    ("unlimited_stamina", True),
    ("driving_arrival_polish", True),
    ("driving_start_polish", True),
    ("dedicated_weapon_buttons", True),
    ("onfoot_start_hint", True),
    ("duck_under_throws", True),
    ("damage_feedback", True),
]
