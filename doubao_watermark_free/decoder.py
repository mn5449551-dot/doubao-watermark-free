from __future__ import annotations

import base64
import hashlib
import os
import struct
from dataclasses import dataclass
from pathlib import Path


PACKAGE_DIR = Path(__file__).resolve().parent
BUNDLED_SO_PATH = (
    PACKAGE_DIR
    / "vendor"
    / "ttsdk-ttplayer_standard-1.21.1.9"
    / "arm64-v8a"
    / "libvideodec.so"
)
DEFAULT_SO_PATH = Path(os.environ.get("DOUBAO_VIDEODEC_PATH", BUNDLED_SO_PATH)).expanduser()
OFFICIAL_121_SHA256 = "a4dd305ebaaac4d72c574ebe70fae6f35af1bd6429df0dab26b82be9723df4a9"


class VideoDecodeError(RuntimeError):
    pass


@dataclass(frozen=True)
class DecoderConfig:
    name: str
    so_path: Path
    entry: int
    raw_offset: int
    plt_imports: dict[str, int]


OFFICIAL_121_CONFIG = DecoderConfig(
    name="ttsdk-ttplayer_standard-1.21.1.9",
    so_path=DEFAULT_SO_PATH,
    entry=0x1454,
    raw_offset=0,
    plt_imports={
        "srand": 0xBE0,
        "time": 0xBF0,
        "rand": 0xC00,
        "__stack_chk_fail": 0xC10,
        "malloc": 0xC30,
        "memcpy": 0xC40,
        "memset": 0xC50,
        "free": 0xC60,
    },
)


def _align_down(value: int, alignment: int = 0x1000) -> int:
    return value & ~(alignment - 1)


def _align_up(value: int, alignment: int = 0x1000) -> int:
    return (value + alignment - 1) & ~(alignment - 1)


def _decode_b64(value: str) -> bytes:
    text = (value or "").strip()
    return base64.b64decode(text + "=" * (-len(text) % 4))


def _write_u64(uc, addr: int, value: int) -> None:
    uc.mem_write(addr, struct.pack("<Q", value & 0xFFFFFFFFFFFFFFFF))


def _read_u64(uc, addr: int) -> int:
    return struct.unpack("<Q", bytes(uc.mem_read(addr, 8)))[0]


class VideoDecoder:
    def __init__(self, config: DecoderConfig = OFFICIAL_121_CONFIG, verify_hash: bool = True):
        self.config = config
        self.so_path = Path(config.so_path)
        if not self.so_path.exists():
            raise FileNotFoundError(f"libvideodec.so not found: {self.so_path}")
        if verify_hash and self.so_path == BUNDLED_SO_PATH:
            digest = hashlib.sha256(self.so_path.read_bytes()).hexdigest()
            if digest != OFFICIAL_121_SHA256:
                raise VideoDecodeError(
                    f"Unexpected libvideodec.so sha256: {digest}; expected {OFFICIAL_121_SHA256}"
                )

    def decode_main_url(self, main_url: str, key_seed: str) -> str:
        text = (main_url or "").strip()
        if text.startswith(("http://", "https://")):
            return text
        if not text or not key_seed:
            return text

        raw = _decode_b64(text)
        seed = _decode_b64(key_seed)
        decoded = self._decode_with_core(raw, seed)
        return decoded if decoded.startswith(("http://", "https://")) else text

    def _decode_with_core(self, raw: bytes, seed: bytes) -> str:
        try:
            from elftools.elf.elffile import ELFFile
            from unicorn import Uc, UC_ARCH_ARM64, UC_HOOK_CODE, UC_MODE_ARM, UC_PROT_ALL
            from unicorn.arm64_const import (
                UC_ARM64_REG_PC,
                UC_ARM64_REG_SP,
                UC_ARM64_REG_TPIDR_EL0,
                UC_ARM64_REG_X0,
                UC_ARM64_REG_X1,
                UC_ARM64_REG_X2,
                UC_ARM64_REG_X3,
                UC_ARM64_REG_X4,
                UC_ARM64_REG_X30,
            )
        except ImportError as exc:
            raise VideoDecodeError("Missing dependency: install unicorn and pyelftools") from exc

        uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        blob = self.so_path.read_bytes()
        with self.so_path.open("rb") as handle:
            elf = ELFFile(handle)
            for segment in elf.iter_segments():
                if segment["p_type"] != "PT_LOAD":
                    continue
                vaddr = segment["p_vaddr"]
                offset = segment["p_offset"]
                filesz = segment["p_filesz"]
                memsz = segment["p_memsz"]
                start = _align_down(vaddr)
                size = _align_up(vaddr + memsz) - start
                uc.mem_map(start, size, UC_PROT_ALL)
                uc.mem_write(vaddr, blob[offset : offset + filesz])

            for section_name in (".rela.dyn", ".rela.plt"):
                section = elf.get_section_by_name(section_name)
                if not section:
                    continue
                symtab = elf.get_section(section["sh_link"]) if section["sh_link"] else None
                for reloc in section.iter_relocations():
                    value = self._relocation_value(reloc, symtab)
                    if value is not None:
                        uc.mem_write(reloc["r_offset"], struct.pack("<Q", value & 0xFFFFFFFFFFFFFFFF))

        stack = 0x70000000
        stack_size = 0x200000
        heap = 0x71000000
        heap_size = 0x400000
        tls = 0x72000000
        data = 0x73000000
        ret_addr = 0xDEAD0000
        for addr, size in (
            (stack, stack_size),
            (heap, heap_size),
            (tls, 0x1000),
            (data, 0x20000),
            (ret_addr, 0x1000),
        ):
            uc.mem_map(addr, size, UC_PROT_ALL)

        uc.mem_write(tls + 0x28, struct.pack("<Q", 0x1122334455667788))
        uc.reg_write(UC_ARM64_REG_TPIDR_EL0, tls)

        heap_next = heap
        import_addresses = set(self.config.plt_imports.values())
        import_names = {addr: name for name, addr in self.config.plt_imports.items()}

        def hook_code(uc, address, _size, _user):
            nonlocal heap_next
            if address not in import_addresses:
                return

            lr = uc.reg_read(UC_ARM64_REG_X30)
            name = import_names[address]
            if name == "malloc":
                amount = uc.reg_read(UC_ARM64_REG_X0)
                ptr = _align_up(heap_next, 16)
                heap_next = ptr + _align_up(amount or 1, 16)
                if heap_next > heap + heap_size:
                    raise VideoDecodeError("videodec heap overflow")
                uc.mem_write(ptr, b"\x00" * _align_up(amount or 1, 16))
                uc.reg_write(UC_ARM64_REG_X0, ptr)
            elif name == "memcpy":
                dst = uc.reg_read(UC_ARM64_REG_X0)
                src = uc.reg_read(UC_ARM64_REG_X1)
                amount = uc.reg_read(UC_ARM64_REG_X2)
                uc.mem_write(dst, bytes(uc.mem_read(src, amount)))
                uc.reg_write(UC_ARM64_REG_X0, dst)
            elif name == "memset":
                dst = uc.reg_read(UC_ARM64_REG_X0)
                value = uc.reg_read(UC_ARM64_REG_X1) & 0xFF
                amount = uc.reg_read(UC_ARM64_REG_X2)
                uc.mem_write(dst, bytes([value]) * amount)
                uc.reg_write(UC_ARM64_REG_X0, dst)
            elif name == "free":
                uc.reg_write(UC_ARM64_REG_X0, 0)
            elif name == "time":
                uc.reg_write(UC_ARM64_REG_X0, 1783394639)
            elif name == "srand":
                uc.reg_write(UC_ARM64_REG_X0, 0)
            elif name == "rand":
                uc.reg_write(UC_ARM64_REG_X0, 0x12345678)
            elif name == "__stack_chk_fail":
                raise VideoDecodeError("videodec stack check failed")
            uc.reg_write(UC_ARM64_REG_PC, lr)

        def hook_stop(uc, address, _size, _user):
            if address == ret_addr:
                uc.emu_stop()

        inp = data
        key = data + 0x1000
        out = data + 0x4000
        out_len = data + 0x9000
        raw_offset = self.config.raw_offset
        uc.mem_write(inp, raw)
        uc.mem_write(key, seed)
        uc.mem_write(out, b"\x00" * 0x4000)
        _write_u64(uc, out_len, max(len(raw) - 4, 0))

        uc.hook_add(UC_HOOK_CODE, hook_code)
        uc.hook_add(UC_HOOK_CODE, hook_stop, begin=ret_addr, end=ret_addr + 4)

        uc.reg_write(UC_ARM64_REG_SP, stack + stack_size - 0x10)
        uc.reg_write(UC_ARM64_REG_X0, inp + raw_offset)
        uc.reg_write(UC_ARM64_REG_X1, max(len(raw) - raw_offset, 0))
        uc.reg_write(UC_ARM64_REG_X2, out)
        uc.reg_write(UC_ARM64_REG_X3, out_len)
        uc.reg_write(UC_ARM64_REG_X4, key)
        uc.reg_write(UC_ARM64_REG_X30, ret_addr)

        try:
            uc.emu_start(self.config.entry, ret_addr, timeout=30_000_000, count=4_000_000)
        except Exception as exc:
            raise VideoDecodeError(f"videodec emulation failed: {exc}") from exc

        result_len = _read_u64(uc, out_len)
        return bytes(uc.mem_read(out, min(result_len, 0x4000))).decode("utf-8", "ignore")

    def _relocation_value(self, reloc, symtab) -> int | None:
        r_type = reloc["r_info_type"]
        addend = reloc["r_addend"] if reloc.is_RELA() else 0
        sym_name = ""
        sym_value = 0
        sym_defined = False
        if symtab is not None and reloc["r_info_sym"]:
            sym = symtab.get_symbol(reloc["r_info_sym"])
            sym_name = sym.name
            sym_value = sym["st_value"]
            sym_defined = sym["st_shndx"] not in ("SHN_UNDEF", 0)

        if r_type == 1027:  # R_AARCH64_RELATIVE
            return addend
        if r_type in (257, 1025, 1026):  # GLOB_DAT / ABS64 / JUMP_SLOT
            if sym_defined:
                return sym_value + addend
            return self.config.plt_imports.get(sym_name, sym_value + addend)
        return None
