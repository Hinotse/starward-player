"""Read-only inspection of Starward's loaded Unity runtime.

Uses PROCESS_VM_READ and PROCESS_QUERY_LIMITED_INFORMATION only. It does not
inject code, invoke game functions, write process memory, or change game files.
"""

from __future__ import annotations

import argparse
import ctypes as C
from dataclasses import dataclass
from functools import cached_property
import hashlib
import json
from pathlib import Path
import re
import struct

GAME_ROOT = Path(r"C:\SteamLibrary\steamapps\common\StarWings")
K32 = C.WinDLL("kernel32", use_last_error=True)


@dataclass(frozen=True)
class RuntimeLayout:
    assemblies: int
    image_masks: int
    image_table: int


# The three IL2CPP metadata tables move independently between native builds.
# Only use addresses belonging to the exact GameAssembly loaded by Starward.
RUNTIME_LAYOUTS = {
    "e197897d9a6c61366f319b5eb215fa711753d61f4c9e66cb880a4085ddf8b1c7":
        RuntimeLayout(0x8E6F018, 0x84AFEC8, 0x8EAFBA0),
    # Steam 3.4.0
    "691e7153b6c5f3047557669ff9f75cca13fdd8bd8ca92d269ae57b31c2aeeb61":
        RuntimeLayout(0x928E0A8, 0x88BCAB0, 0x92CBD40),
}


class UnsupportedBuild(RuntimeError):
    pass


def runtime_layout(binary):
    with Path(binary).open("rb") as source:
        fingerprint = hashlib.file_digest(source, "sha256").hexdigest()
    if fingerprint not in RUNTIME_LAYOUTS:
        raise UnsupportedBuild("Game version not supported; using log results")
    return RUNTIME_LAYOUTS[fingerprint]


class W:
    """Win32 types used here, including in a minimal packaged Python runtime."""

    DWORD = C.c_ulong
    BOOL = C.c_int
    HANDLE = C.c_void_p
    HMODULE = C.c_void_p
    WCHAR = C.c_wchar
    LONG = C.c_long


class MODULEENTRY32W(C.Structure):
    _fields_ = [
        ("dwSize", W.DWORD), ("th32ModuleID", W.DWORD),
        ("th32ProcessID", W.DWORD), ("GlblcntUsage", W.DWORD),
        ("ProccntUsage", W.DWORD), ("modBaseAddr", C.c_void_p),
        ("modBaseSize", W.DWORD), ("hModule", W.HMODULE),
        ("szModule", W.WCHAR * 256), ("szExePath", W.WCHAR * 260),
    ]


K32.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
K32.OpenProcess.restype = W.HANDLE
K32.CloseHandle.argtypes = [W.HANDLE]
K32.CloseHandle.restype = W.BOOL
K32.ReadProcessMemory.argtypes = [W.HANDLE, C.c_void_p, C.c_void_p, C.c_size_t, C.POINTER(C.c_size_t)]
K32.ReadProcessMemory.restype = W.BOOL
K32.CreateToolhelp32Snapshot.argtypes = [W.DWORD, W.DWORD]
K32.CreateToolhelp32Snapshot.restype = W.HANDLE
K32.Module32FirstW.argtypes = [W.HANDLE, C.POINTER(MODULEENTRY32W)]
K32.Module32NextW.argtypes = [W.HANDLE, C.POINTER(MODULEENTRY32W)]


class Reader:
    def __init__(self, pid: int):
        self.pid = pid
        self.handle = K32.OpenProcess(0x1000 | 0x0010, False, pid)
        if not self.handle:
            raise C.WinError(C.get_last_error())
        snapshot = K32.CreateToolhelp32Snapshot(0x08 | 0x10, pid)
        if snapshot == C.c_void_p(-1).value:
            self.close()
            raise C.WinError(C.get_last_error())
        self.modules = {}
        try:
            entry = MODULEENTRY32W()
            entry.dwSize = C.sizeof(entry)
            ok = K32.Module32FirstW(snapshot, C.byref(entry))
            while ok:
                self.modules[entry.szModule.lower()] = {
                    "base": entry.modBaseAddr,
                    "size": entry.modBaseSize,
                    "path": entry.szExePath,
                }
                ok = K32.Module32NextW(snapshot, C.byref(entry))
        finally:
            K32.CloseHandle(snapshot)
        if "gameassembly.dll" not in self.modules:
            self.close()
            raise ValueError("Starward's game runtime is not loaded yet")
        self.base = self.modules["gameassembly.dll"]["base"]

    @cached_property
    def layout(self):
        return runtime_layout(self.modules["gameassembly.dll"]["path"])

    def close(self):
        if self.handle:
            K32.CloseHandle(self.handle)
            self.handle = None

    def read(self, address: int, size: int) -> bytes:
        if not 0 <= size <= 32 * 1024 * 1024:
            raise ValueError("Read exceeds inspection limit")
        buf = C.create_string_buffer(size)
        count = C.c_size_t()
        if not K32.ReadProcessMemory(self.handle, address, buf, size, C.byref(count)):
            raise C.WinError(C.get_last_error())
        return buf.raw[:count.value]

    def u64(self, address: int) -> int:
        return struct.unpack("<Q", self.read(address, 8))[0]

    def u32(self, address: int) -> int:
        return struct.unpack("<I", self.read(address, 4))[0]

    def string(self, address: int, limit: int = 512) -> str:
        if not address:
            return ""
        # Avoid crossing a page when reading a short metadata string.
        size = min(limit, 0x1000 - address % 0x1000)
        return self.read(address, size).split(b"\0", 1)[0].decode("utf-8", errors="replace")

    def assemblies(self):
        # Derived from il2cpp_domain_get_assemblies -> GetAllAssemblies.
        vector = self.u64(self.base + self.layout.assemblies)
        begin, end, capacity = struct.unpack("<3Q", self.read(vector, 24))
        if not begin <= end <= capacity or (end - begin) % 8 or not 0 < (end - begin) // 8 < 1000:
            raise ValueError("Unexpected assembly vector; this game build is unsupported")
        for assembly in struct.unpack("<" + "Q" * ((end - begin) // 8), self.read(begin, end - begin)):
            image = self.u64(assembly)
            yield {"assembly": assembly, "image": image, "name": self.string(self.u64(image)), "type_count": self.u32(image + 0x18)}

    def image_runtime(self, image):
        index = self.u32(image + 0x40)
        if index == 0xFFFFFFFF or not index & 0xF0000000:
            return None
        mask = self.u32(self.base + self.layout.image_masks + (index >> 30) * 4)
        image_id = ((~mask & 0xFFFFFFFF) >> 22) & (index >> 22)
        return self.u64(self.base + self.layout.image_table + image_id * 8)

    def classes(self, assembly):
        runtime = self.image_runtime(assembly["image"])
        if not runtime:
            return
        if not 0 < assembly["type_count"] <= 100000:
            raise ValueError("Unexpected runtime type count")
        cache = self.u64(runtime + 0x308)
        pointers = struct.unpack("<" + "Q" * assembly["type_count"], self.read(cache, assembly["type_count"] * 8))
        for index, address in enumerate(pointers):
            if address:
                try:
                    yield {"address": address, "index": index, "name": self.string(self.u64(address + 0x10)), "namespace": self.string(self.u64(address + 0x18))}
                except OSError:
                    continue

    def class_details(self, klass, *, include_methods=True):
        address = klass["address"]
        data = self.read(address, 0x140)
        u64 = lambda offset: struct.unpack_from("<Q", data, offset)[0]
        method_count, property_count, field_count = struct.unpack_from("<3H", data, 0x120)
        if method_count > 10000 or field_count > 10000:
            raise ValueError("Unexpected class layout")
        result = dict(klass, methods=[], fields=[], static_fields=u64(0xB8), parent=u64(0x58))
        methods = u64(0x98)
        if include_methods and methods:
            for pointer in struct.unpack("<" + "Q" * method_count, self.read(methods, method_count * 8)):
                if not pointer:
                    continue
                m = self.read(pointer, 0x58)
                fn, virtual, invoker, name = struct.unpack_from("<4Q", m)
                result["methods"].append({"name": self.string(name), "info": pointer, "pointer": fn, "rva": fn-self.base if self.base <= fn < self.base+self.modules["gameassembly.dll"]["size"] else None})
        fields = u64(0x80)
        if fields:
            for index in range(field_count):
                f = self.read(fields + index * 32, 32)
                name, type_pointer, parent, offset, token = struct.unpack("<QQQiI", f)
                type_data, bits = struct.unpack("<QI", self.read(type_pointer, 12))
                result["fields"].append({"name": self.string(name), "offset": offset, "type_data": type_data, "type_code": (bits >> 16) & 0xFF, "attributes": bits & 0xFFFF})
        return result


def pe_image():
    import pefile

    pe = pefile.PE(str(GAME_ROOT / "GameAssembly.dll"), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
    return pe


def disassemble(pe, rva: int, size: int = 256):
    import capstone

    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True
    base = pe.OPTIONAL_HEADER.ImageBase
    for instruction in md.disasm(pe.get_data(rva, size), base + rva):
        print(f"{instruction.address-base:09x}  {instruction.mnemonic:8s} {instruction.op_str}")
        if instruction.mnemonic == "ret":
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int)
    parser.add_argument("--disassemble", nargs="*", default=[])
    parser.add_argument("--bytes", type=lambda v: int(v, 0), default=256)
    parser.add_argument("--read-rva", type=lambda v: int(v, 0))
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--filter", default=r"Battle|Result|World|Match|Team|Life|GameFlow")
    args = parser.parse_args()
    pe = pe_image()
    exports = {symbol.name.decode(): symbol.address for symbol in pe.DIRECTORY_ENTRY_EXPORT.symbols if symbol.name}
    for name in args.disassemble:
        rva = exports[name] if name in exports else int(name, 0)
        print(f"\n{name}: RVA {rva:#x}")
        disassemble(pe, rva, args.bytes)
    if args.pid:
        reader = Reader(args.pid)
        try:
            print(json.dumps({"pid": args.pid, "GameAssembly_base": hex(reader.base), "module_count": len(reader.modules)}))
            if args.read_rva is not None:
                address = reader.base + args.read_rva
                print("Read at", hex(address), reader.read(address, args.bytes).hex())
            if args.catalog:
                catalog = []
                for assembly in reader.assemblies():
                    if assembly["name"] not in {"Game.dll", "xWorld.dll", "WorldCore.dll", "GameProto.dll", "BattleProto.dll", "Gbs.Battle.View.dll", "Gbs.Audio.dll"}:
                        continue
                    classes = list(reader.classes(assembly))
                    print(assembly["name"], "cached types", len(classes), "of", assembly["type_count"])
                    for klass in classes:
                        if re.search(args.filter, klass["namespace"] + "." + klass["name"], re.I):
                            detail = reader.class_details(klass)
                            detail["assembly"] = assembly["name"]
                            catalog.append(detail)
                args.catalog.parent.mkdir(parents=True, exist_ok=True)
                args.catalog.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
                print("Saved", len(catalog), "classes to", args.catalog)
        finally:
            reader.close()


if __name__ == "__main__":
    main()
