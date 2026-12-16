#!/usr/bin/env python3
"""
Headless MAME verification runner for Technocop-Reslopped.

Checks:
  1. Sega Genesis ROM header checksum ($018E) matches calculated checksum.
  2. Boots ROM headlessly in MAME using tools/mame_verify.lua.
  3. Confirms no CPU/RAM freeze (red-screen / exception hang) and captures snapshots.
"""

import argparse
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROM = ROOT / "build" / "Technocop-Reslopped.md"
LUA_SCRIPT = ROOT / "tools" / "mame_verify.lua"


def verify_genesis_checksum(rom_path: Path) -> tuple[bool, int, int]:
    data = rom_path.read_bytes()
    if len(data) < 0x200 or len(data) % 2 != 0:
        raise ValueError(f"Invalid Genesis ROM size: {len(data)} bytes")
    header_csum = struct.unpack(">H", data[0x18E:0x190])[0]
    words = struct.unpack(f">{(len(data) - 0x200) // 2}H", data[0x200:])
    calc_csum = sum(words) & 0xFFFF
    return header_csum == calc_csum, header_csum, calc_csum


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a Technocop Genesis ROM headlessly in MAME.")
    parser.add_argument("rom", nargs="?", default=str(DEFAULT_ROM), help="Path to Genesis ROM (.md)")
    parser.add_argument("--frames", type=int, default=1000, help="Frames to run (default: 1000)")
    parser.add_argument("--snaps", default="500,960", help="Comma-separated frame numbers to snapshot")
    parser.add_argument("--watch", default="", help="Comma-separated RAM watch list (e.g. 0xFF0000:2)")
    parser.add_argument("--watch-changes", action="store_true", help="Log watched RAM whenever any value changes")
    parser.add_argument("--watch-range", default="", help="Log watched RAM every frame in START:END (e.g. 950:1020)")
    parser.add_argument("--scenario", default="", help="Optional Lua file returning input events table")
    parser.add_argument("--snap-dir", default=str(ROOT / "build" / "verify_snaps"), help="Directory for snapshots")
    parser.add_argument("--timeout", type=int, default=45, help="MAME -seconds_to_run safety timeout")
    args = parser.parse_args()

    rom_path = Path(args.rom).resolve()
    if not rom_path.is_file():
        print(f"[VERIFY] FAIL: ROM not found: {rom_path}", file=sys.stderr)
        return 1

    # 1. Check Genesis checksum
    ok_csum, hdr_csum, calc_csum = verify_genesis_checksum(rom_path)
    if not ok_csum:
        print(f"[VERIFY] FAIL: Genesis checksum mismatch! Header=0x{hdr_csum:04X}, Calculated=0x{calc_csum:04X}", file=sys.stderr)
        return 1
    print(f"[VERIFY] Checksum OK (0x{hdr_csum:04X}) for {rom_path.name}")

    # 2. Prepare clean snapshot & temp MAME dirs
    snap_dir = Path(args.snap_dir).resolve()
    snap_dir.mkdir(parents=True, exist_ok=True)
    for old_png in snap_dir.rglob("*.png"):
        old_png.unlink()

    tmp_cfg = Path("/tmp/mame_technocop_cfg")
    tmp_nvram = Path("/tmp/mame_technocop_nvram")
    tmp_cfg.mkdir(parents=True, exist_ok=True)
    tmp_nvram.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["VERIFY_MAX_FRAMES"] = str(args.frames)
    env["VERIFY_SNAP_FRAMES"] = args.snaps
    env["VERIFY_WATCH_ADDRS"] = args.watch
    env["VERIFY_WATCH_CHANGES"] = "1" if args.watch_changes else "0"
    env["VERIFY_WATCH_RANGE"] = args.watch_range
    if args.scenario:
        env["VERIFY_SCENARIO"] = str(Path(args.scenario).resolve())

    mame_bin = shutil.which("mame")
    if not mame_bin:
        print("[VERIFY] FAIL: 'mame' not found in PATH.", file=sys.stderr)
        return 1

    cmd = [
        mame_bin, "genesis",
        "-cart", str(rom_path),
        "-video", "none",
        "-sound", "none",
        "-keyboardprovider", "none",
        "-mouseprovider", "none",
        "-joystickprovider", "none",
        "-nothrottle",
        "-seconds_to_run", str(args.timeout),
        "-skip_gameinfo",
        "-nosamples",
        "-autoboot_script", str(LUA_SCRIPT),
        "-cfg_directory", str(tmp_cfg),
        "-nvram_directory", str(tmp_nvram),
        "-snapshot_directory", str(snap_dir),
    ]

    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)

    # Filter out noisy macOS NSXPC log lines, print relevant lines
    passed = False
    for line in (proc.stdout + "\n" + proc.stderr).splitlines():
        if any(tag in line for tag in ("[VERIFY]", "[SNAP]", "[WATCH]", "[LUA ERROR]", "Average speed")):
            print(line)
        if "[VERIFY] PASS:" in line:
            passed = True

    if proc.returncode != 0 or not passed:
        print(f"[VERIFY] FAIL: MAME exited with code {proc.returncode} (passed={passed})", file=sys.stderr)
        return 1

    snaps = sorted(snap_dir.glob("*.png"))
    print(f"[VERIFY] Saved {len(snaps)} snapshot(s) in {snap_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
