#!/usr/bin/env python3
"""
tools/build.py — Build Technocop-Reslopped ROM and IPS patch from modular patches/.

Usage:
    python3 tools/build.py                          # Build ROM + IPS into build/
    python3 tools/build.py --verify                 # Build, then run headless MAME verification
    python3 tools/build.py --reload-mode unlimited  # Quick-switch Magnum reload mode (animated|unlimited)
"""

from __future__ import annotations

import argparse
import importlib
import json
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.rom_lib import BASE_ROM_CRC32, FREE_SPACE_START, RomImage  # noqa: E402

BASE_ROM = ROOT / "Technocop (USA).md"
BUILD_DIR = ROOT / "build"
OUT_ROM = BUILD_DIR / "Technocop-Reslopped.md"
OUT_IPS = BUILD_DIR / "Technocop-Reslopped.ips"
OUT_MANIFEST = BUILD_DIR / "build_manifest.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build patched Technocop ROM and IPS patch.")
    parser.add_argument("--verify", action="store_true", help="Run tools/verify.py after building")
    parser.add_argument(
        "--reload-mode",
        choices=("animated", "unlimited"),
        default=None,
        help="Quickly override Magnum reload mode without editing patches/manifest.py",
    )
    args = parser.parse_args()

    if not BASE_ROM.is_file():
        print(f"[BUILD] ERROR: Base ROM not found: {BASE_ROM}", file=sys.stderr)
        return 1

    base_bytes = BASE_ROM.read_bytes()
    base_crc = zlib.crc32(base_bytes) & 0xFFFFFFFF
    if base_crc != BASE_ROM_CRC32:
        print(
            f"[BUILD] ERROR: Base ROM CRC32 mismatch! Expected 0x{BASE_ROM_CRC32:08X}, got 0x{base_crc:08X}. "
            "Never modify Technocop (USA).md!",
            file=sys.stderr,
        )
        return 1

    rom = RomImage(base_bytes)

    import patches.manifest as manifest

    applied = []
    skipped = []
    for mod_name, enabled in manifest.PATCHES:
        if args.reload_mode == "unlimited":
            if mod_name == "no_reload":
                enabled = True
            elif mod_name == "animated_reload":
                enabled = False
        elif args.reload_mode == "animated":
            if mod_name == "no_reload":
                enabled = False
            elif mod_name == "animated_reload":
                enabled = True
        if not enabled:
            skipped.append(mod_name)
            continue
        mod = importlib.import_module(f"patches.{mod_name}")
        patch_name = getattr(mod, "NAME", mod_name)
        patch_desc = getattr(mod, "DESCRIPTION", "")
        rom.set_current_patch(patch_name)
        mod.apply(rom)
        applied.append({"module": mod_name, "name": patch_name, "description": patch_desc})
        print(f"[BUILD] Applied patch: {patch_name} ({mod_name})")

    csum = rom.fix_checksum()
    ips_bytes = rom.build_ips()

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    OUT_ROM.write_bytes(rom.data)
    OUT_IPS.write_bytes(ips_bytes)

    manifest_data = {
        "base_rom": BASE_ROM.name,
        "base_crc32": f"0x{base_crc:08X}",
        "output_rom": str(OUT_ROM.relative_to(ROOT)),
        "output_size": len(rom.data),
        "output_crc32": f"0x{rom.crc32():08X}",
        "header_checksum": f"0x{csum:04X}",
        "free_space_used": rom.free_cursor - FREE_SPACE_START,
        "applied_patches": applied,
        "skipped_patches": skipped,
    }
    OUT_MANIFEST.write_text(json.dumps(manifest_data, indent=2) + "\n")

    print(
        f"[BUILD] Done -> {OUT_ROM.relative_to(ROOT)} "
        f"({len(rom.data)} bytes, checksum=0x{csum:04X}, CRC32=0x{rom.crc32():08X}, "
        f"{len(applied)} patch(es), IPS={len(ips_bytes)} bytes)"
    )

    if args.verify:
        print("[BUILD] Running headless MAME verification...")
        res = subprocess.run([sys.executable, str(ROOT / "tools" / "verify.py"), str(OUT_ROM)])
        return res.returncode

    return 0


if __name__ == "__main__":
    sys.exit(main())
