#!/usr/bin/env python3
"""
tools/qa_suite.py — Automated Multi-Tier QA Suite for Technocop-Reslopped.

Executes docs/QA_PLAN.md Tiers 0–6:
  - Tier 0: Base ROM CRC32, build/checksum, exact IPS round-trip, & --reload-mode unlimited variant
  - Tier 1: Continuous 68000 exception trap, SP sanity, freeze detection, SAT/pickup/PSG/VDP invariants
  - Tier 2: Title Screen RE-SLOPPED wordmark & Options Menu full navigation/wrap
  - Tier 3: Full 22-stage sweep (1D..11D driving + 1F..11F on-foot outdoor, building entry & pause mini-map)
  - Tier 4: Deep driving & on-foot mechanics + cross-patch interactions
  - Tier 5: Stock ROM bugfix regression tests
  - Tier 6: End-to-end Stage 1 Boss -> Stage 2, Timers/Timeout, Game Over -> Starfield -> Restart, & Stage 11 Ending

Usage:
    python3 tools/qa_suite.py                    # Run full QA suite
    python3 tools/qa_suite.py --filter tier3     # Run matching tests only
    python3 tools/qa_suite.py --workers 4        # Parallel headless MAME workers
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import struct
import subprocess
import sys
import time
import zlib
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.rom_lib import BASE_ROM_CRC32  # noqa: E402
from tools.verify import verify_genesis_checksum  # noqa: E402

BASE_ROM = ROOT / "Technocop (USA).md"
BUILD_ROM = ROOT / "build" / "Technocop-Reslopped.md"
BUILD_IPS = ROOT / "build" / "Technocop-Reslopped.ips"
HARNESS_LUA = ROOT / "tools" / "qa_harness.lua"
SNAP_DIR = ROOT / "build" / "qa_snaps"
REPORT_PATH = ROOT / "build" / "qa_report.json"


@dataclass
class TestResult:
    job_id: str
    tier: str
    passed: bool
    duration_s: float
    summary: str
    snaps: list[str]
    info_logs: list[str]


def apply_ips(base: bytes, ips: bytes) -> bytes:
    """Apply a standard IPS patch (including RLE records & ROM expansion) to base bytes."""
    if not ips.startswith(b"PATCH"):
        raise ValueError("IPS missing PATCH header")
    out = bytearray(base)
    pos = 5
    while pos < len(ips):
        if ips[pos : pos + 3] == b"EOF":
            pos += 3
            if pos + 3 == len(ips):
                # Optional IPS truncate extension
                trunc_len = int.from_bytes(ips[pos : pos + 3], "big")
                out = out[:trunc_len]
            return bytes(out)
        offset = int.from_bytes(ips[pos : pos + 3], "big")
        pos += 3
        size = int.from_bytes(ips[pos : pos + 2], "big")
        pos += 2
        if size == 0:
            rle_len = int.from_bytes(ips[pos : pos + 2], "big")
            rle_byte = ips[pos + 2]
            pos += 3
            if offset + rle_len > len(out):
                out.extend(b"\x00" * (offset + rle_len - len(out)))
            out[offset : offset + rle_len] = bytes([rle_byte]) * rle_len
        else:
            payload = ips[pos : pos + size]
            pos += size
            if offset + size > len(out):
                out.extend(b"\x00" * (offset + size - len(out)))
            out[offset : offset + size] = payload
    raise ValueError("IPS missing EOF marker")


def run_mame_job(
    job_id: str,
    tier: str,
    qa_test: str,
    rom_path: Path = BUILD_ROM,
    stage: int = 1,
    mode: int = 0,
    max_frames: int = 3500,
    timeout_s: int = 75,
) -> TestResult:
    t0 = time.monotonic()
    mame_bin = shutil.which("mame")
    if not mame_bin:
        return TestResult(job_id, tier, False, 0.0, "mame binary not found", [], [])

    tmp_root = Path(f"/tmp/mame_qa_{job_id}")
    tmp_cfg = tmp_root / "cfg"
    tmp_nvram = tmp_root / "nvram"
    tmp_cfg.mkdir(parents=True, exist_ok=True)
    tmp_nvram.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["QA_TEST"] = qa_test
    env["QA_JOB_ID"] = job_id
    env["QA_STAGE"] = str(stage)
    env["QA_MODE"] = str(mode)
    env["QA_MAX_FRAMES"] = str(max_frames)
    env["QA_SNAPS"] = "1"

    cmd = [
        mame_bin,
        "genesis",
        "-cart",
        str(rom_path),
        "-video",
        "none",
        "-sound",
        "none",
        "-keyboardprovider",
        "none",
        "-mouseprovider",
        "none",
        "-joystickprovider",
        "none",
        "-nothrottle",
        "-seconds_to_run",
        str(timeout_s),
        "-skip_gameinfo",
        "-nosamples",
        "-autoboot_script",
        str(HARNESS_LUA),
        "-cfg_directory",
        str(tmp_cfg),
        "-nvram_directory",
        str(tmp_nvram),
        "-snapshot_directory",
        str(SNAP_DIR),
    ]

    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    dt = time.monotonic() - t0

    passed = False
    summary = ""
    snaps: list[str] = []
    infos: list[str] = []

    for line in (proc.stdout + "\n" + proc.stderr).splitlines():
        if "[QA_PASS]" in line:
            passed = True
            summary = line.split("[QA_PASS]", 1)[1].strip()
        elif "[QA_FAIL]" in line:
            passed = False
            summary = line.split("[QA_FAIL]", 1)[1].strip()
        elif "[QA_SNAP]" in line:
            parts = line.split()
            if parts:
                snaps.append(parts[-1])
        elif "[QA_INFO]" in line:
            infos.append(line.split("[QA_INFO]", 1)[1].strip())
        elif "[LUA ERROR]" in line or "error running" in line.lower():
            infos.append(line.strip())

    if not summary:
        summary = f"MAME exited code={proc.returncode} without PASS/FAIL marker"
        passed = False

    return TestResult(job_id, tier, passed, round(dt, 2), summary, snaps, infos)


def run_tier0() -> list[TestResult]:
    results: list[TestResult] = []

    # T0.1: Base ROM integrity
    t0 = time.monotonic()
    if not BASE_ROM.is_file():
        results.append(TestResult("t0_1_base_rom", "tier0", False, 0.0, "Base ROM missing", [], []))
        return results
    base_bytes = BASE_ROM.read_bytes()
    base_crc = zlib.crc32(base_bytes) & 0xFFFFFFFF
    ok = (len(base_bytes) == 524288) and (base_crc == BASE_ROM_CRC32)
    results.append(
        TestResult(
            "t0_1_base_rom",
            "tier0",
            ok,
            round(time.monotonic() - t0, 2),
            f"size={len(base_bytes)} crc32=0x{base_crc:08X}",
            [],
            [],
        )
    )

    # T0.2: Fresh build & checksum
    t0 = time.monotonic()
    res = subprocess.run([sys.executable, str(ROOT / "tools" / "build.py")], capture_output=True, text=True)
    ok_build = res.returncode == 0 and BUILD_ROM.is_file() and BUILD_IPS.is_file()
    ok_csum, hdr_c, calc_c = verify_genesis_checksum(BUILD_ROM) if ok_build else (False, 0, 0)
    results.append(
        TestResult(
            "t0_2_build_checksum",
            "tier0",
            ok_build and ok_csum,
            round(time.monotonic() - t0, 2),
            f"rc={res.returncode} checksum=0x{hdr_c:04X} (calc=0x{calc_c:04X}) size={BUILD_ROM.stat().st_size if ok_build else 0}",
            [],
            [],
        )
    )

    # T0.3: IPS round-trip verification
    t0 = time.monotonic()
    try:
        patched_via_ips = apply_ips(base_bytes, BUILD_IPS.read_bytes())
        rom_bytes = BUILD_ROM.read_bytes()
        exact = patched_via_ips == rom_bytes
        if not exact:
            # Find first mismatch offset for clear diagnostics
            first_diff = next(
                (i for i in range(min(len(patched_via_ips), len(rom_bytes))) if patched_via_ips[i] != rom_bytes[i]),
                min(len(patched_via_ips), len(rom_bytes)),
            )
            msg = f"IPS mismatch at 0x{first_diff:06X} (ips_len={len(patched_via_ips)} rom_len={len(rom_bytes)})"
        else:
            msg = f"IPS round-trip 100% byte-identical ({len(rom_bytes)} B, IPS={BUILD_IPS.stat().st_size} B)"
        results.append(TestResult("t0_3_ips_roundtrip", "tier0", exact, round(time.monotonic() - t0, 2), msg, [], []))
    except Exception as exc:
        results.append(TestResult("t0_3_ips_roundtrip", "tier0", False, round(time.monotonic() - t0, 2), str(exc), [], []))

    # T0.4: --reload-mode unlimited build + boot + shoot verify, then cleanly restore default build
    t0 = time.monotonic()
    tmp_unlim_rom = Path("/tmp/Technocop-Reslopped-unlimited-qa.md")
    res_u = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "build.py"), "--reload-mode", "unlimited"],
        capture_output=True,
        text=True,
    )
    ok_u = res_u.returncode == 0
    if ok_u:
        shutil.copy2(BUILD_ROM, tmp_unlim_rom)
        ok_uc, uhdr, ucalc = verify_genesis_checksum(tmp_unlim_rom)
        # Immediately restore default animated build so parallel workers see the default ROM!
        res_restore = subprocess.run([sys.executable, str(ROOT / "tools" / "build.py")], capture_output=True, text=True)
        if res_restore.returncode != 0:
            ok_u = False
        if ok_u and ok_uc:
            r_mame = run_mame_job(
                "t0_4_unlimited_variant",
                "tier0",
                "t0_unlimited_variant",
                rom_path=tmp_unlim_rom,
                max_frames=2000,
            )
            r_mame.duration_s = round(time.monotonic() - t0, 2)
            results.append(r_mame)
        else:
            results.append(
                TestResult(
                    "t0_4_unlimited_variant",
                    "tier0",
                    False,
                    round(time.monotonic() - t0, 2),
                    f"Unlimited build/checksum/restore failed (uc={ok_uc})",
                    [],
                    [],
                )
            )
        if tmp_unlim_rom.exists():
            tmp_unlim_rom.unlink()
    else:
        results.append(
            TestResult(
                "t0_4_unlimited_variant",
                "tier0",
                False,
                round(time.monotonic() - t0, 2),
                f"--reload-mode unlimited build failed: {res_u.stderr.strip()}",
                [],
                [],
            )
        )

    return results


def build_mame_jobs() -> list[dict]:
    jobs: list[dict] = []

    # Tier 2: Title & Options Menu
    jobs.append(dict(job_id="t2_1_title_options", tier="tier2", qa_test="t2_title_options", max_frames=2500))

    # Tier 3: Full 22-stage matrix (1D..11D + 1F..11F)
    for st in range(1, 12):
        jobs.append(
            dict(
                job_id=f"t3_1_driving_{st:02d}D",
                tier="tier3",
                qa_test="t3_driving_stage",
                stage=st,
                max_frames=2400,
            )
        )
    for st in range(1, 12):
        jobs.append(
            dict(
                job_id=f"t3_2_onfoot_{st:02d}F",
                tier="tier3",
                qa_test="t3_onfoot_stage",
                stage=st,
                max_frames=3600,
            )
        )

    # Tier 4: Deep Gameplay & Feature Interactions
    jobs.append(dict(job_id="t4_1_driving_mech_arrival", tier="tier4", qa_test="t4_driving_mechanics", max_frames=6500, timeout_s=120))
    jobs.append(dict(job_id="t4_2_driving_signs_motos", tier="tier4", qa_test="t4_driving_signs_motos_rams", mode=0, max_frames=5000, timeout_s=100))
    jobs.append(dict(job_id="t4_3_driving_wheel_rams_5D", tier="tier4", qa_test="t4_driving_signs_motos_rams", mode=1, max_frames=4000, timeout_s=90))
    for m, lbl in ((0, "adjusted"), (1, "original"), (2, "off")):
        jobs.append(dict(job_id=f"t4_5_driving_timer_{lbl}", tier="tier4", qa_test="t4_driving_timers", mode=m, max_frames=2400))
    jobs.append(dict(job_id="t4_6_onfoot_controls_reload_cam", tier="tier4", qa_test="t4_onfoot_controls_reload_camera", max_frames=3600))
    jobs.append(dict(job_id="t4_7_onfoot_reload_none", tier="tier4", qa_test="t4_onfoot_reload_none", max_frames=2400))
    jobs.append(dict(job_id="t4_8_duck_throws_dmg_bugfixes", tier="tier4", qa_test="t4_duck_throws_damage_bugfixes", max_frames=4500))
    jobs.append(dict(job_id="t4_9_elevator_3floor_hint", tier="tier4", qa_test="t4_elevator_hint", max_frames=5000, timeout_s=100))

    # Tier 5: Stock Bugfixes Targeted Stress
    jobs.append(dict(job_id="t5_1_death_respawn_guard", tier="tier5", qa_test="t5_stock_bugfixes_stress", max_frames=4500))

    # Tier 6: End-to-End Lifecycles & Edge States
    jobs.append(dict(job_id="t6_1_stage1_boss_to_stage2", tier="tier6", qa_test="t6_stage1_boss_and_stage2", max_frames=9500, timeout_s=180))
    for m, lbl in ((0, "adjusted_timeout"), (1, "original"), (2, "off")):
        jobs.append(dict(job_id=f"t6_2_onfoot_timer_{lbl}", tier="tier6", qa_test="t6_onfoot_timers_and_timeout", mode=m, max_frames=4500))
    jobs.append(dict(job_id="t6_3_gameover_starfield_restart", tier="tier6", qa_test="t6_gameover_starfield_restart", max_frames=6500, timeout_s=130))
    jobs.append(dict(job_id="t6_4_stage11_ending", tier="tier6", qa_test="t6_stage11_ending", max_frames=8500, timeout_s=150))

    return jobs


def main() -> int:
    parser = argparse.ArgumentParser(description="Run automated Technocop-Reslopped QA suite.")
    parser.add_argument("--filter", default="", help="Substring filter on job_id or tier (e.g. tier3, boss, driving)")
    parser.add_argument("--workers", type=int, default=4, help="Max parallel headless MAME workers (default: 4)")
    parser.add_argument("--skip-tier0", action="store_true", help="Skip Tier 0 build/IPS/variant checks")
    args = parser.parse_args()

    SNAP_DIR.mkdir(parents=True, exist_ok=True)
    if not args.filter:
        for old in SNAP_DIR.glob("*.png"):
            old.unlink()

    all_results: list[TestResult] = []
    t_suite_start = time.monotonic()

    flt = args.filter.lower()
    if not args.skip_tier0 and (not flt or "tier0" in flt or "t0" in flt):
        print("=== TIER 0: Build, Checksum, IPS & Variant Integrity ===")
        for r in run_tier0():
            all_results.append(r)
            status = "PASS" if r.passed else "FAIL"
            print(f"  [{status}] {r.job_id:<34} ({r.duration_s:5.1f}s) {r.summary}")

    jobs = build_mame_jobs()
    if flt:
        jobs = [j for j in jobs if flt in j["job_id"].lower() or flt in j["tier"].lower()]

    if jobs:
        print(f"\n=== RUNNING {len(jobs)} HEADLESS MAME QA TESTS (workers={args.workers}) ===")
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            futs = {pool.submit(run_mame_job, **j): j for j in jobs}
            for fut in concurrent.futures.as_completed(futs):
                r = fut.result()
                all_results.append(r)
                status = "PASS" if r.passed else "FAIL"
                print(f"  [{status}] {r.job_id:<34} ({r.duration_s:5.1f}s) {r.summary}")
                if not r.passed and r.info_logs:
                    for info in r.info_logs[-4:]:
                        print(f"         info: {info}")

    # Sort deterministically by job_id for report
    all_results.sort(key=lambda r: r.job_id)
    total = len(all_results)
    n_pass = sum(1 for r in all_results if r.passed)
    n_fail = total - n_pass
    dt_total = round(time.monotonic() - t_suite_start, 2)

    report = {
        "total": total,
        "passed": n_pass,
        "failed": n_fail,
        "duration_s": dt_total,
        "results": [asdict(r) for r in all_results],
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n")

    print(f"\n=== QA SUMMARY: {n_pass}/{total} PASSED, {n_fail} FAILED in {dt_total:.1f}s ===")
    print(f"Report: {REPORT_PATH.relative_to(ROOT)} | Snapshots: {SNAP_DIR.relative_to(ROOT)}")

    if n_fail > 0:
        print("\nFailed tests:")
        for r in all_results:
            if not r.passed:
                print(f"  - {r.job_id}: {r.summary}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
