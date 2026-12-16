"""
tools/rom_lib.py — 68000 / Sega Genesis ROM patching primitives.

Provides:
  - assemble_m68k(source, origin) using m68k-elf-as / m68k-elf-ld / m68k-elf-objcopy
  - disassemble_m68k(code, origin) using capstone (Motorola 68000)
  - RomImage with:
      * Safe byte/word/long/asm writes with optional `expected` byte verification
      * Patch-overlap conflict detection
      * Free-space allocator (uses trailing 0xFF at $07FE4C+, auto-expands to 1MB if needed)
      * 68000 helpers: nop_range, patch_jsr, patch_jmp, write_asm, alloc_asm
      * Sega Genesis header checksum recalculation ($018E)
      * Standard IPS patch generation with RLE compression
"""

from __future__ import annotations

import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

BASE_ROM_CRC32 = 0x7459AD06
FREE_SPACE_START = 0x07FE4C  # Verified 436 bytes of trailing 0xFF in Technocop (USA).md
BASE_ROM_SIZE = 0x080000     # 512 KB
EXPANDED_ROM_SIZE = 0x100000 # 1 MB


def assemble_m68k(source: str, origin: int = 0) -> bytes:
    """
    Assemble Motorola 68000 assembly (GNU/Motorola syntax, register prefix optional)
    linked at `origin`, returning raw big-endian machine code bytes.
    """
    as_bin = shutil.which("m68k-elf-as")
    ld_bin = shutil.which("m68k-elf-ld")
    objcopy_bin = shutil.which("m68k-elf-objcopy")
    if not (as_bin and ld_bin and objcopy_bin):
        raise RuntimeError(
            "m68k-elf-binutils not found in PATH (install via `brew install m68k-elf-binutils`)."
        )

    with tempfile.TemporaryDirectory(prefix="m68k_asm_") as td:
        tmp = Path(td)
        src_p = tmp / "patch.s"
        obj_p = tmp / "patch.o"
        elf_p = tmp / "patch.elf"
        bin_p = tmp / "patch.bin"

        # Wrap in .text so instructions land in the text section linked at `origin`
        full_src = ".text\n" + source.strip() + "\n"
        src_p.write_text(full_src, encoding="utf-8")

        res = subprocess.run(
            [as_bin, "-m68000", "--register-prefix-optional", "--bitwise-or", "-o", str(obj_p), str(src_p)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"m68k-elf-as failed:\n{res.stderr}\n--- Source ---\n{full_src}")

        # Use a minimal linker script with SUBALIGN(2) so 2-byte-aligned 68000 origins
        # (4k+2) never get padded with a leading NOP by m68k-elf-ld's default 4-byte .text alignment.
        ld_script = tmp / "patch.ld"
        ld_script.write_text(
            f"SECTIONS {{ . = 0x{origin:X}; .text : SUBALIGN(2) {{ *(.text) }} }}\n",
            encoding="utf-8",
        )

        res = subprocess.run(
            [ld_bin, "-T", str(ld_script), "--no-warn-rwx-segments", "-e", f"0x{origin:X}", "-o", str(elf_p), str(obj_p)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            # Retry without --no-warn-rwx-segments in case an older ld rejects it
            res = subprocess.run(
                [ld_bin, "-T", str(ld_script), "-e", f"0x{origin:X}", "-o", str(elf_p), str(obj_p)],
                capture_output=True,
                text=True,
            )
            if res.returncode != 0:
                raise RuntimeError(f"m68k-elf-ld failed:\n{res.stderr}\n--- Source ---\n{full_src}")

        res = subprocess.run(
            [objcopy_bin, "-O", "binary", str(elf_p), str(bin_p)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"m68k-elf-objcopy failed:\n{res.stderr}")

        return bin_p.read_bytes()


def disassemble_m68k(code: bytes, origin: int = 0) -> list[str]:
    """Disassemble 68000 machine code using capstone for verification/debugging."""
    from capstone import CS_ARCH_M68K, CS_MODE_M68K_000, Cs

    md = Cs(CS_ARCH_M68K, CS_MODE_M68K_000)
    lines = []
    for insn in md.disasm(code, origin):
        lines.append(f"0x{insn.address:06X}: {insn.bytes.hex().upper():<16} {insn.mnemonic} {insn.op_str}".rstrip())
    return lines


class RomImage:
    def __init__(self, base_data: bytes):
        self.original = bytes(base_data)
        self.data = bytearray(base_data)
        self.free_cursor = FREE_SPACE_START
        self._current_patch = "<init>"
        self._owners: dict[int, str] = {}

    def set_current_patch(self, name: str) -> None:
        self._current_patch = name

    def _claim(self, addr: int, length: int) -> None:
        if addr < 0 or addr + length > len(self.data):
            raise ValueError(f"[{self._current_patch}] Write out of bounds: 0x{addr:06X}..0x{addr+length:06X}")
        for i in range(addr, addr + length):
            prev = self._owners.get(i)
            if prev is not None and prev != self._current_patch:
                raise ValueError(
                    f"Patch conflict at 0x{i:06X}: already written by '{prev}', "
                    f"now written by '{self._current_patch}'"
                )
            self._owners[i] = self._current_patch

    def read_bytes(self, addr: int, length: int) -> bytes:
        return bytes(self.data[addr:addr + length])

    def read_u16(self, addr: int) -> int:
        return struct.unpack(">H", self.data[addr:addr + 2])[0]

    def read_u32(self, addr: int) -> int:
        return struct.unpack(">I", self.data[addr:addr + 4])[0]

    def write_bytes(self, addr: int, payload: bytes | bytearray, expected: bytes | None = None) -> None:
        payload = bytes(payload)
        if expected is not None:
            actual = bytes(self.data[addr:addr + len(expected)])
            if actual != expected:
                raise ValueError(
                    f"[{self._current_patch}] Expected bytes mismatch at 0x{addr:06X}: "
                    f"expected {expected.hex().upper()}, found {actual.hex().upper()}"
                )
        self._claim(addr, len(payload))
        self.data[addr:addr + len(payload)] = payload

    def write_u8(self, addr: int, val: int, expected: int | None = None) -> None:
        if not (0 <= val <= 0xFF):
            raise ValueError(f"[{self._current_patch}] write_u8 out of range (0..0xFF): {val}")
        exp = bytes([expected]) if expected is not None else None
        self.write_bytes(addr, bytes([val]), expected=exp)

    def write_u16(self, addr: int, val: int, expected: int | None = None) -> None:
        if not (0 <= val <= 0xFFFF):
            raise ValueError(f"[{self._current_patch}] write_u16 out of range (0..0xFFFF): {val}")
        exp = struct.pack(">H", expected) if expected is not None else None
        self.write_bytes(addr, struct.pack(">H", val), expected=exp)

    def write_u32(self, addr: int, val: int, expected: int | None = None) -> None:
        if not (0 <= val <= 0xFFFFFFFF):
            raise ValueError(f"[{self._current_patch}] write_u32 out of range (0..0xFFFFFFFF): {val}")
        exp = struct.pack(">I", expected) if expected is not None else None
        self.write_bytes(addr, struct.pack(">I", val), expected=exp)

    def write_asm(self, addr: int, source: str, expected: bytes | None = None, max_len: int | None = None) -> bytes:
        """Assemble 68000 code at `addr` and write it into the ROM."""
        code = assemble_m68k(source, origin=addr)
        if max_len is not None and len(code) > max_len:
            raise ValueError(
                f"[{self._current_patch}] Assembled code at 0x{addr:06X} is {len(code)} bytes (max_len={max_len})"
            )
        self.write_bytes(addr, code, expected=expected)
        return code

    def alloc_asm(self, source: str, align: int = 2) -> int:
        """Allocate free ROM space, assemble 68000 code linked at that exact address, and write it."""
        origin = self.free_cursor
        if origin % align != 0:
            origin += align - (origin % align)
        code = assemble_m68k(source, origin=origin)
        addr = self.alloc(len(code), align=align)
        if addr != origin:
            # Re-assemble if alignment/allocation shifted the origin
            code = assemble_m68k(source, origin=addr)
        self.write_bytes(addr, code)
        return addr

    def nop_range(self, start: int, end: int, expected: bytes | None = None) -> None:
        """Fill [start, end) with 68000 NOP (0x4E71) instructions."""
        length = end - start
        if length <= 0 or length % 2 != 0:
            raise ValueError(f"[{self._current_patch}] nop_range must be positive even length: 0x{start:06X}..0x{end:06X}")
        self.write_bytes(start, b"\x4E\x71" * (length // 2), expected=expected)

    def patch_jsr(self, addr: int, target: int, expected: bytes | None = None) -> None:
        """Write 6-byte 68000 JSR abs.l (4EB9 <target>)."""
        self.write_bytes(addr, b"\x4E\xB9" + struct.pack(">I", target), expected=expected)

    def patch_jmp(self, addr: int, target: int, expected: bytes | None = None) -> None:
        """Write 6-byte 68000 JMP abs.l (4EF9 <target>)."""
        self.write_bytes(addr, b"\x4E\xF9" + struct.pack(">I", target), expected=expected)

    def alloc(self, size: int, align: int = 2) -> int:
        """Allocate free ROM space (expanding ROM to 1 MB automatically if needed)."""
        if self.free_cursor % align != 0:
            self.free_cursor += align - (self.free_cursor % align)
        if self.free_cursor + size > len(self.data):
            if len(self.data) < EXPANDED_ROM_SIZE:
                self._expand_to_1mb()
            else:
                raise MemoryError(f"Out of ROM free space allocating {size} bytes")
        addr = self.free_cursor
        self.free_cursor += size
        return addr

    def _expand_to_1mb(self) -> None:
        pad = EXPANDED_ROM_SIZE - len(self.data)
        self.data.extend(b"\xFF" * pad)
        # Update Genesis header ROM end address ($01A4..$01A7) to 0x000FFFFF
        self.data[0x01A4:0x01A8] = struct.pack(">I", EXPANDED_ROM_SIZE - 1)

    def calc_checksum(self) -> int:
        words = struct.unpack(f">{(len(self.data) - 0x200) // 2}H", self.data[0x200:])
        return sum(words) & 0xFFFF

    def fix_checksum(self) -> int:
        csum = self.calc_checksum()
        self.data[0x018E:0x0190] = struct.pack(">H", csum)
        return csum

    def crc32(self) -> int:
        return zlib.crc32(self.data) & 0xFFFFFFFF

    def build_ips(self) -> bytes:
        """Generate a standard IPS patch (with RLE compression) from self.original -> self.data."""
        out = bytearray(b"PATCH")
        orig = self.original
        mod = bytes(self.data)
        max_len = len(mod)

        def is_diff(idx: int) -> bool:
            return (idx >= len(orig)) or (orig[idx] != mod[idx])

        def rle_run_len(idx: int) -> int:
            b = mod[idx]
            limit = min(max_len, idx + 0xFFFF)
            j = idx + 1
            while j < limit and mod[j] == b and is_diff(j):
                j += 1
            return j - idx

        i = 0
        while i < max_len:
            if not is_diff(i):
                i += 1
                continue

            # Emit an IPS RLE record if this diff starts with a run of >= 9 identical bytes
            run = rle_run_len(i)
            if run >= 9:
                start = i
                if start == 0x454F46:
                    # Avoid "EOF" sentinel offset: emit 2 raw bytes at start-1..start, then RLE the rest
                    out.extend((start - 1).to_bytes(3, "big"))
                    out.extend((2).to_bytes(2, "big"))
                    out.extend(mod[start - 1:start + 1])
                    i += 1
                    continue
                out.extend(start.to_bytes(3, "big"))
                out.extend(b"\x00\x00")
                out.extend(run.to_bytes(2, "big"))
                out.append(mod[start])
                i += run
                continue

            # Otherwise collect a raw record, stopping before a long RLE run (>= 14 identical bytes)
            start = i
            while i < max_len and (i - start) < 0xFFFF:
                if is_diff(i):
                    if (i > start) and rle_run_len(i) >= 14:
                        break
                    i += 1
                else:
                    # Merge tiny identical gaps (<= 5 bytes) to avoid 5-byte record header overhead
                    gap = 0
                    while (i + gap) < max_len and gap < 6 and not is_diff(i + gap):
                        gap += 1
                    if gap < 6 and (i + gap) < max_len and (i + gap - start) < 0xFFFF and rle_run_len(i + gap) < 14:
                        i += gap
                    else:
                        break

            if start == 0x454F46:
                start -= 1
            chunk = mod[start:i]
            out.extend(start.to_bytes(3, "big"))
            out.extend(len(chunk).to_bytes(2, "big"))
            out.extend(chunk)

        out.extend(b"EOF")
        return bytes(out)
