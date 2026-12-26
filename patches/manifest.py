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
    # Magnum reload mode (mutually exclusive — flip these two booleans or use --reload-mode):
    ("no_reload", False),          # Unlimited Magnum shooting (no reload)
    # Ordering: tighter_scroll_deadzone -> shoot_while_walking -> animated_reload -> magnum_ammo_meter
    ("tighter_scroll_deadzone", True),
    ("shoot_while_walking", True),
    ("animated_reload", True),     # 10-round Magnum mag with 0.67s animated reload + SFX
    ("realtime_mission_timer", True),
    ("unlimited_stamina", True),
    ("magnum_ammo_meter", True),   # Repurpose unused stamina meter as Magnum ammo/reload gauge
    ("driving_arrival_polish", True),
    ("driving_start_polish", True),
    ("hydraulic_wheel_rams", True),
    ("smashable_roadside_signs", True),
    ("dedicated_weapon_buttons", True),
    ("onfoot_start_hint", True),
    ("duck_under_throws", True),
    ("damage_feedback", True),
    # Stock-ROM bugfixes (keep after damage_feedback: respawn i-frames reuse its $FF004C timer)
    ("onfoot_bugfixes", True),
    ("driving_bugfixes", True),
    # Title screen branding & options overlay (keep options_menu after title_reslopped)
    ("title_reslopped", True),
    ("options_menu", True),
    # Boss polish
    ("stage1_boss_behavior", True),
    # Pause mini-map with fog-of-war
    ("pause_minimap", True),
]
