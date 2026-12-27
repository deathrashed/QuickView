"""Read file and section headers without loading executable or database contents."""

import os
import struct

KINDS = {
    ".he5": "HDF5",
    ".hdf": "HDF4",
    ".nc": "netCDF",
    ".fits": "FITS",
    **dict.fromkeys((".o", ".so", ".bin", ".exe"), "ELF"),
    ".class": "Java Class",
    ".wasm": "WebAssembly",
    ".db-wal": "SQLite WAL",
    ".mdb": "Microsoft Access",
    ".accdb": "Microsoft Access",
}

_MACHINES = {
    3: "x86",
    8: "MIPS",
    20: "PowerPC",
    21: "PowerPC64",
    22: "S390",
    40: "ARM",
    62: "x86-64",
    183: "AArch64",
    243: "RISC-V",
    258: "LoongArch",
}


def _elf(header, size):
    if (
        len(header) < 16
        or header[:4] != b"\x7fELF"
        or header[4] not in (1, 2)
        or header[5] not in (1, 2)
        or header[6] != 1
    ):
        raise ValueError("Invalid ELF identification.")
    wide = header[4] == 2
    little = header[5] == 1
    layout = struct.Struct(
        ("<" if little else ">") + ("HHIQQQI6H" if wide else "HHIIIII6H")
    )
    if len(header) < 16 + layout.size:
        raise ValueError("Truncated ELF header.")
    (
        kind,
        machine,
        version,
        _,
        phoff,
        shoff,
        _,
        length,
        phsize,
        phnum,
        shsize,
        shnum,
        _,
    ) = layout.unpack_from(header, 16)
    if version != 1 or length != 16 + layout.size:
        raise ValueError("Invalid ELF header size or version.")
    for offset, width, count, expected in (
        (phoff, phsize, phnum, 56 if wide else 32),
        (shoff, shsize, shnum, 64 if wide else 40),
    ):
        if count and (
            offset < length or width != expected or offset + width * count > size
        ):
            raise ValueError("Invalid ELF table bounds.")
    return {
        "Type": {1: "Relocatable", 2: "Executable", 3: "Shared Object", 4: "Core"}.get(
            kind, f"Type {kind}"
        ),
        "Architecture": _MACHINES.get(machine, f"Machine {machine}"),
        "Class": "64-bit" if wide else "32-bit",
        "Byte Order": "Little Endian" if little else "Big Endian",
        "Program Headers": phnum,
        "Sections": shnum,
    }


def _java(header, size):
    if len(header) < 10 or header[:4] != b"\xca\xfe\xba\xbe":
        raise ValueError("Invalid Java class header.")
    minor, major, pool = struct.unpack_from(">HHH", header, 4)
    if major < 45 or not pool or size < 24 + 3 * (pool - 1):
        raise ValueError("Invalid Java version or constant pool size.")
    return {
        "Java Release": major - 44,
        "Class Version": f"{major}.{minor}",
        "Constant Pool Slots": pool - 1,
    }


def _wasm(fd, size):
    if os.pread(fd, 8, 0) != b"\0asm\1\0\0\0":
        raise ValueError("Expected a WebAssembly version 1 module.")
    sections = custom = 0
    offset = 8
    while offset < size:
        header = os.pread(fd, 6, offset)
        if sections >= 1024 or not header or header[0] > 13:
            raise ValueError("Unsupported WebAssembly section.")
        length = 0
        for index, byte in enumerate(header[1:]):
            length |= (byte & 127) << (7 * index)
            if byte < 128:
                offset += index + 2 + length
                break
        else:
            raise ValueError("Incomplete WebAssembly section length.")
        if not length or length > 0xFFFFFFFF or offset > size:
            raise ValueError("Invalid WebAssembly section bounds.")
        sections += 1
        custom += header[0] == 0
    return {"Version": 1, "Sections": sections, "Custom Sections": custom}


def _wal(header, size):
    if len(header) < 32:
        raise ValueError("Truncated SQLite WAL header.")
    magic, version, page, checkpoint = struct.unpack_from(">4I", header)
    if magic not in (0x377F0682, 0x377F0683) or version != 3007000:
        raise ValueError("Invalid SQLite WAL header.")
    if not 512 <= page <= 65536 or page & (page - 1) or (size - 32) % (page + 24):
        raise ValueError("Invalid WAL page size or incomplete frame.")
    return {
        "Frames": (size - 32) // (page + 24),
        "Page Size": f"{page} bytes",
        "Checkpoint Sequence": checkpoint,
        "Format Version": version,
    }


def _access(header, size, ext):
    engine = "Jet" if ext == ".mdb" else "ACE"
    if (
        len(header) < 21
        or header[:20] != b"\0\1\0\0Standard " + engine.encode() + b" DB\0"
    ):
        raise ValueError("Invalid Access database header.")
    version = header[20]
    page = 2048 if version == 0 else 4096
    if version not in (range(2) if engine == "Jet" else range(2, 7)) or size % page:
        raise ValueError("Invalid Access database version or page boundary.")
    return {
        "Engine": engine,
        "Page Size": f"{page} bytes",
        "Pages": size // page,
        "Format Version": version,
    }


def _scientific(header, size, ext):
    if ext == ".he5" and header.startswith(b"\x89HDF\r\n\x1a\n") and len(header) >= 16:
        version = header[8]
        offset, length = header[13:15] if version < 2 else header[9:11]
        if (
            version <= 3
            and offset in (2, 4, 8, 16)
            and length in (2, 4, 8, 16)
            and size >= 16 + 4 * offset
        ):
            return {
                "Superblock Version": version,
                "Offset Size": f"{offset} bytes",
                "Length Size": f"{length} bytes",
            }
    if ext == ".hdf" and header.startswith(b"\x0e\3\x13\1") and len(header) >= 10:
        slots, following = struct.unpack_from(">HI", header, 4)
        end = 10 + 12 * slots
        if slots and end <= size and (not following or end <= following <= size - 6):
            return {
                "First Block Slots": slots,
                "More Blocks": "Yes" if following else "No",
            }
    if ext == ".nc" and header[:4] in (b"CDF\1", b"CDF\2") and len(header) >= 16:
        records, tag, dimensions = struct.unpack_from(">III", header, 4)
        if (tag == 10 if dimensions else tag == 0) and size >= 32 + 12 * dimensions:
            return {
                "Variant": "Classic" if header[3] == 1 else "64-bit Offset",
                "Dimensions": dimensions,
                "Records": "Streaming" if records == 0xFFFFFFFF else records,
            }
    raise ValueError("Invalid or unsupported scientific data header.")


def _fits(data):
    def value(index, keyword):
        card = data[index * 80 : (index + 1) * 80]
        if len(card) != 80 or not card.startswith(keyword.ljust(8) + b"= "):
            raise ValueError("Missing FITS header card.")
        return card[10:].split(b"/")[0].strip()

    if value(0, b"SIMPLE") != b"T":
        raise ValueError("Expected a FITS primary header.")
    bits, axes = int(value(1, b"BITPIX")), int(value(2, b"NAXIS"))
    if bits not in (8, 16, 32, 64, -32, -64) or not 0 <= axes <= 16:
        raise ValueError("Unsupported FITS pixel type or axis count.")
    dimensions = [int(value(i + 2, f"NAXIS{i}".encode())) for i in range(1, axes + 1)]
    if any(n < 0 for n in dimensions) or not any(
        data[i : i + 80] == b"END".ljust(80)
        for i in range((3 + axes) * 80, len(data), 80)
    ):
        raise ValueError("Invalid or incomplete FITS header.")
    facts = {
        "Axes": axes,
        "Pixel Type": f"{abs(bits)}-bit " + ("Float" if bits < 0 else "Integer"),
    }
    if axes:
        facts["Dimensions"] = " × ".join(map(str, dimensions))
    return facts


def decode(fd, ext):
    kind = KINDS.get(ext)
    size = os.fstat(fd).st_size
    if ext in (".he5", ".hdf", ".nc"):
        facts = _scientific(os.pread(fd, 16, 0), size, ext)
    elif ext == ".fits":
        facts = _fits(os.pread(fd, 80 * 1024, 0))
    elif kind == "ELF":
        facts = _elf(os.pread(fd, 64, 0), size)
    elif ext == ".class":
        facts = _java(os.pread(fd, 10, 0), size)
    elif ext == ".wasm":
        facts = _wasm(fd, size)
    elif ext == ".db-wal":
        facts = _wal(os.pread(fd, 32, 0), size)
    elif ext in (".mdb", ".accdb"):
        facts = _access(os.pread(fd, 21, 0), size, ext)
    else:
        raise ValueError("Unsupported binary format.")
    rows = [[label, str(value)] for label, value in facts.items()]
    return {
        "kind": kind,
        "headers": ["Property", "Value"],
        "rows": rows,
        "stats": rows[:3],
    }
