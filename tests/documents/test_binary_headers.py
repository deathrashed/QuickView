"""File-format details from bounded header reads."""

import struct
import tempfile
import unittest


def read(ext, data):
    from qv.documents.binary_headers import decode

    with tempfile.TemporaryFile() as file:
        file.write(data)
        file.flush()
        return decode(file.fileno(), ext)


class BinaryHeaders(unittest.TestCase):
    def test_elf_uses_header_instead_of_extension(self):
        for ext, order, bits, machine, label in (
            (".exe", "<", 64, 62, "x86-64"),
            (".o", ">", 32, 40, "ARM"),
        ):
            with self.subTest(ext=ext):
                size = 64 if bits == 64 else 52
                ident = b"\x7fELF" + bytes([bits // 32, 1 if order == "<" else 2, 1])
                fmt = "HHIQQQI6H" if bits == 64 else "HHIIIII6H"
                header = ident.ljust(16, b"\0") + struct.pack(
                    order + fmt, 1, machine, 1, 0, 0, 0, 0, size, 0, 0, 0, 0, 0
                )
                doc = read(ext, header)
                self.assertEqual(doc["kind"], "ELF")
                self.assertEqual(dict(doc["rows"])["Architecture"], label)
                self.assertEqual(dict(doc["stats"])["Type"], "Relocatable")
                self.assertEqual(dict(doc["rows"])["Class"], f"{bits}-bit")
                with self.assertRaises(ValueError):
                    read(ext, header[:-1])

    def test_jvm_reports_version_and_slots_without_reading_names(self):
        header = struct.pack(">IHHH", 0xCAFEBABE, 0, 52, 5)
        doc = read(".class", header + b"hidden" * 10)
        self.assertEqual(dict(doc["rows"])["Java Release"], "8")
        self.assertEqual(dict(doc["rows"])["Constant Pool Slots"], "4")
        self.assertNotIn("hidden", str(doc))
        with self.assertRaises(ValueError):
            read(".class", header)

    def test_wasm_counts_sections_without_reading_payloads(self):
        header = b"\0asm\1\0\0\0"
        doc = read(".wasm", header + b"\0\x80\x01" + b"\x7f" * 128 + b"\1\1\0")
        self.assertEqual(dict(doc["rows"])["Sections"], "2")
        self.assertEqual(dict(doc["rows"])["Custom Sections"], "1")
        for suffix in (b"\0\xff\xff\xff\xff\x10", b"\1\3\0", b"\0\x80"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                read(".wasm", header + suffix)

    def test_wal_checks_page_size_and_frame_boundaries(self):
        for page_size, tail in ((4096, 0), (3000, 0), (4096, 1)):
            header = struct.pack(">4I", 0x377F0682, 3007000, page_size, 7)
            data = header.ljust(32 + 2 * (24 + page_size) + tail, b"\0")
            if page_size == 4096 and not tail:
                rows = dict(read(".db-wal", data)["rows"])
                self.assertEqual(rows["Frames"], "2")
                self.assertEqual(rows["Checkpoint Sequence"], "7")
            else:
                with self.assertRaises(ValueError):
                    read(".db-wal", data)

    def test_access_engine_and_page_count(self):
        for ext, engine, version, page in (
            (".mdb", "Jet", 0, 2048),
            (".mdb", "Jet", 1, 4096),
            (".accdb", "ACE", 3, 4096),
        ):
            data = b"\0\1\0\0Standard " + engine.encode() + b" DB\0" + bytes([version])
            data = data.ljust(3 * page, b"\0")
            rows = dict(read(ext, data)["rows"])
            self.assertEqual(rows["Engine"], engine)
            self.assertEqual(rows["Pages"], "3")
            with self.assertRaises(ValueError):
                read(ext, data[:-1])

    def test_extensions_alone_never_identify_an_unknown_header(self):
        for ext in (
            ".bin",
            ".exe",
            ".o",
            ".so",
            ".class",
            ".wasm",
            ".db-wal",
            ".mdb",
            ".accdb",
            ".unknown",
        ):
            with self.subTest(ext=ext), self.assertRaises(ValueError):
                read(ext, bytes(4096))

    def test_scientific_headers_identify_format_and_reject_truncation(self):
        for ext, data, kind, field, value in (
            (
                ".he5",
                b"\x89HDF\r\n\x1a\n\0\0\0\0\0\10\10".ljust(96, b"\0"),
                "HDF5",
                "Offset Size",
                "8 bytes",
            ),
            (
                ".he5",
                b"\x89HDF\r\n\x1a\n\3\4\4".ljust(48, b"\0"),
                "HDF5",
                "Length Size",
                "4 bytes",
            ),
            (
                ".hdf",
                struct.pack(">4sHI", b"\x0e\3\x13\1", 2, 0) + bytes(24),
                "HDF4",
                "First Block Slots",
                "2",
            ),
            (
                ".nc",
                struct.pack(">4sIII", b"CDF\1", 7, 10, 3) + bytes(52),
                "netCDF",
                "Dimensions",
                "3",
            ),
        ):
            with self.subTest(ext=ext, value=value):
                doc = read(ext, data)
                self.assertEqual(doc["kind"], kind)
                self.assertEqual(dict(doc["rows"])[field], value)
                for bad in (data[:16], bytes(len(data))):
                    with self.assertRaises(ValueError):
                        read(ext, bad)

    def test_fits_reads_only_structural_cards(self):
        header = b"".join(
            card.ljust(80)
            for card in (
                b"SIMPLE  = T",
                b"BITPIX  = -32",
                b"NAXIS   = 2",
                b"NAXIS1  = 4",
                b"NAXIS2  = 3",
                b"COMMENT private",
                b"END",
            )
        )
        doc = read(".fits", header.ljust(5760, b" "))
        self.assertEqual(dict(doc["rows"])["Dimensions"], "4 × 3")
        self.assertNotIn("private", str(doc))
        for bad in (header[:-80], header.replace(b"-32", b"-12"), bytes(2880)):
            with self.assertRaises(ValueError):
                read(".fits", bad)
