#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 lols11
# SPDX-License-Identifier: MIT AND Beerware
"""Build a mirror-fold V4 package from compatible VW CC door PFlash."""

import argparse
import binascii
import hashlib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
import zlib

VERSION = "1.0"
FREE_TEXT = "FREE FOR ALL."
AUTHOR_TEXT = f"BY LOLS11   v{VERSION}"
SUPPORT_URL = "https://linktr.ee/lols11"
DISCLAIMER = (
    "This software is provided as is, without warranty. Use it at your own risk. "
    "The author accepts no liability for any damage or loss resulting from its use."
)
BANNER = (
    f"{FREE_TEXT} {AUTHOR_TEXT}\n"
    f"{DISCLAIMER}\n"
    f"If you want to support me or check out my work, visit {SUPPORT_URL}"
)
LICENSE_TEXT = """Both MIT and Beerware terms apply to the tools in this release.

MIT License

Copyright (c) 2026 lols11

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

"THE BEER-WARE LICENSE" (Revision 42)

lols11 wrote this software. As long as you retain this notice, you can
do whatever you want with this software. If we meet some day and you
think this software is worth it, you can buy me a beer in return.

lols11
"""

PFLASH_SIZE = 0x18000
APP_SIZE = 0x14000
CHECKSUM_OFFSET = 0xFE50
# Factory checksum descriptors at $7E25. Each end offset is exclusive.
CHECKSUM_RANGES = (
    (0x0000, 0x3FF4),
    (0x4000, 0x7FFD),
    (0x8000, 0xBF43),
    (0xC000, 0xFE25),
    (0xFF7C, 0xFFFA),
    (0x10000, 0x13DC2),
)
BOOTLOADER_SHA256 = "e5d327fc138d94c987527ee0b786f55a187f2b25fa005324850fd03d57ba7dfb"
TEMPLATE_SHA256 = "bee918c54e68715aa5c4378ccff299662449d76041c550a3dc7b0515d3e121af"
TEMPLATE_NAME = "FL_3C8959701_0555_ORIGINAL_DRIVER_FIXED_OFFLINE.odx"
ODX_APP_DATA = ".//FLASHDATA[@ID='EMEM_3C89597010555.FD_1DATA']/DATA"
ODX_APP_CRC = ".//SECURITY[VALIDITY-FOR='DB_1DATA']/FW-CHECKSUM"
PATCHED_NAME = "pflash_v4.bin"

# Stock-to-V4 replacements at PFlash file offsets, built from the verified V4 BIN.
# The first four locations are hooks. The last range is the assembled payload.
PATCHES = (
    (0x6257, bytes.fromhex("4abee30e")),
    (0x69EB, bytes.fromhex("4abdc20ea7a7a7")),
    (0x6F51, bytes.fromhex("4abe0c0ea7a7")),
    (0x13CAA, bytes.fromhex("4abe4c0ea7")),
    (0x13DC2, bytes.fromhex(
        "374e1b012c4e1f80281e326c0223f63091f14bc2241b1e323640161e323702111f"
        "323680194ef340184cf3404cf32020104df3201f323680054cf34020034df34033"
        "1d31ef207930a00a4df3204d07054d08050a4ff3202c4df3204e1b01254e1f8021"
        "1e326c021cf63091f14bc22414f630cdc104240d4f2c03094df3044cf3024dee20"
        "f630cdc1040a070df6351ac1a526034df32006be163b4f3880624e39805e4e310c"
        "5af62a3dc1022753f62a3b2709c104244acc00012048fc38fe273ec300018c02f0"
        "253bcc00007c38fef62a49c1052429f630cdc1042222270ef6351ac1a52719180b"
        "a5351a200af6351ac1a5260b79351a35c6014abeca0e313a3dcc00007c38fe20"
        "f6f6351ac1a52705cc0b0f2003cc072d7c3900c6014abf170a0a3bb72036b639"
        "00272a4eb8042073390126157339002710f6351ac1a52704c60f2002c62d7b39"
        "0185012611200acc00007c39004feb100532b7023a0a32b7023a180081a29c0a"
    )),
)
CONTEXT_SIZE = 32

# PFlash file offsets, with exclusive ends. The injected code also depends
# on fixed RAM fields, factory routines, and the checksum table.
APP_CONTEXT = (
    (0x3F17, 0x3F39, "NVM queue"),
    (0x6257, 0x62A7, "LED output"),
    (0x6402, 0x64B0, "T15 / CAN575 input"),
    (0x69E2, 0x6C2F, "CAN291 / CAN391 decoder"),
    (0x8A7C, 0x8AFC, "mirror selector decoder"),
    (0x8E00, 0x9090, "NVM read"),
    (0xC046, 0xC08E, "ADC and checksum tables"),
    (0xCBC2, 0xCBC3, "T15 timeout threshold"),
    (0xD481, 0xD4F2, "application checksum routine"),
    (0xD970, 0xD9FE, "mirror and LED scheduling"),
    (0xF040, 0xF250, "rear-window lock button input"),
    (0xFBD0, 0xFC20, "NVM serialization"),
    (0xFE25, CHECKSUM_OFFSET, "application checksum descriptors"),
    (0x137D6, 0x13DA9, "mirror motor control and folding logic"),
)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def application_checksum(image):
    checksum = 0
    for start, end in CHECKSUM_RANGES:
        for byte in image[start:end]:
            checksum = (((checksum << 1) | (checksum >> 7)) & 0xFF) ^ byte
    return checksum


def load_template():
    path = Path(__file__).resolve().with_name(TEMPLATE_NAME)
    template = path.read_bytes()
    if sha256(template) != TEMPLATE_SHA256:
        raise ValueError(f"ODX template SHA-256 mismatch: {path}")
    return template, bytes.fromhex(ET.fromstring(template).findtext(ODX_APP_DATA))


def manifest_version(manifest_path, image):
    try:
        data = manifest_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        manifest = json.loads(data)
        identity = manifest["identity"]
        pflash = manifest["regions"]["pflash"]
        complete = manifest["status"] == "COMPLETE"
        matching_dump = pflash["size"] == len(image) and pflash["sha256"] == sha256(image)
        version = identity["F189"]
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("Invalid manifest.json next to the input BIN.") from error
    if not complete or not matching_dump:
        raise ValueError("manifest.json does not match a complete dump of this BIN.")
    if identity.get("F187") != "3C8959701" or identity.get("F191") != "3C0959793C":
        raise ValueError("The ECU in manifest.json does not match the 3C8959701 / 3C0959793C door module family.")
    if manifest.get("identity_after_default_session", identity) != identity:
        raise ValueError("The door ECU identification changed during the UDS dump.")
    if not isinstance(version, str) or re.fullmatch(r"[0-9A-Za-z]{4}", version) is None:
        raise ValueError("Manifest F189 must contain four letters or digits.")
    return version


def dflash_version(path):
    with path.open("rb") as stream:
        image = stream.read(0x1001)
    if len(image) != 0x1000:
        raise ValueError("Expected a full 4096-byte DFlash BIN.")

    # Bootloader tables at $FB87 and $FB59. Native $0B00 maps to BIN $0700.
    # $C1C3 selects status-1 records of the requested type, lowest sequence
    # byte first. Equal sequences select the last sector in table order.
    active = [
        offset for offset in range(0x700, 0x1000, 0x100)
        if image[offset + 2] == 0x0B
        and image[offset + 0xFA:offset + 0x100] == bytes.fromhex("AAAAAAAAFFFF")
    ]
    if not active:
        raise ValueError("DFlash has no active type 0B identification record.")
    start = min(active, key=lambda offset: (image[offset + 3], -offset)) + 4
    end = start + 242
    record = image[start:end]
    if binascii.crc_hqx(record, 0x1D0F) != int.from_bytes(image[end:end + 2], "big"):
        raise ValueError("DFlash identification record CRC16 mismatch.")
    if (record[0x1F:0x2A].rstrip(b" ") != b"3C8959701"
            or record[0x32:0x3D].rstrip(b" ") != b"3C0959793C"
            or record[0x4A:0x4D] != b"002"):
        raise ValueError("DFlash does not match the 3C8959701 / 3C0959793C 002 door module.")
    version = record[0x66:0x6A]
    if re.fullmatch(rb"[0-9A-Za-z]{4}", version) is None:
        raise ValueError("DFlash F189 must contain four letters or digits.")
    return version.decode("ascii")


def software_version(path, image, explicit, dflash=None):
    version = manifest_version(path.parent / "manifest.json", image)
    if dflash is not None:
        stored = dflash_version(dflash)
        if version is not None and version != stored:
            raise ValueError("DFlash F189 does not match the version in manifest.json.")
        version = stored
    elif version is None and explicit is None:
        try:
            version = dflash_version(path.parent / "dflash.bin")
        except FileNotFoundError:
            pass
    if explicit is not None:
        if version is not None and explicit != version:
            raise ValueError("The supplied software version does not match F189 in the dump.")
        version = explicit
    if not isinstance(version, str) or re.fullmatch(r"[0-9A-Za-z]{4}", version) is None:
        raise ValueError("Provide the four-character F189 from ODIS, manifest.json, or a DFlash BIN.")
    return version


def patch_image(image, stock_app):
    if len(image) != PFLASH_SIZE:
        raise ValueError(f"Expected {PFLASH_SIZE} bytes of PFlash. Read {len(image)} bytes.")
    for offset, replacement in PATCHES:
        start = offset - CONTEXT_SIZE
        end = offset + len(replacement) + CONTEXT_SIZE
        if image[start:end] != stock_app[start:end]:
            raise ValueError(f"Patch context mismatch at BIN offset 0x{offset:05X} "
                             f"(checked 0x{start:05X} to 0x{end - 1:05X}).")
    for start, end, description in APP_CONTEXT:
        if image[start:end] != stock_app[start:end]:
            raise ValueError(f"Firmware context mismatch ({description}) at "
                             f"BIN offsets 0x{start:05X} to 0x{end - 1:05X}.")
    if application_checksum(image) != image[CHECKSUM_OFFSET]:
        raise ValueError(f"Input application checksum mismatch at BIN offset 0x{CHECKSUM_OFFSET:04X}.")
    if sha256(image[APP_SIZE:]) != BOOTLOADER_SHA256:
        raise ValueError("Bootloader at 0x3C000 to 0x3FFFF does not match the ODX RAM driver's target.")

    patched = bytearray(image)
    for offset, replacement in PATCHES:
        patched[offset:offset + len(replacement)] = replacement
    patched[CHECKSUM_OFFSET] = application_checksum(patched)
    return bytes(patched)


def build_odx(template, image, version, *, patched):
    app = image[:APP_SIZE]
    root = ET.fromstring(template)
    root.find(ODX_APP_DATA).text = app.hex().upper()
    root.find(ODX_APP_CRC).text = f"{zlib.crc32(app):08X}"
    root.find(".//DOC-REVISION/REVISION-LABEL").text = version
    if patched:
        root.find(".//DOC-REVISION/DATE").text = "2026-11-28T19:07:33"

    target_id = f"3C8959701{version}"
    for node in root.iter():
        for attribute in ("ID", "ID-REF", "SHORT-NAME"):
            if attribute in node.attrib:
                node.set(attribute, node.attrib[attribute].replace("3C89597010555", target_id))
        if node.tag in ("SHORT-NAME", "LONG-NAME"):
            node.text = node.text.replace("3C89597010555", target_id)
    ET.register_namespace("xsi", "http://www.w3.org/2001/XMLSchema-instance")
    declaration, body = ET.tostring(root, encoding="utf-8", xml_declaration=True).split(b"\n", 1)
    credit = ET.tostring(ET.Comment(f" Free for all by lols11. {SUPPORT_URL} "), encoding="utf-8")
    return b"\n".join((declaration, credit, body))


def save_outputs(directory, outputs):
    directory.mkdir()
    try:
        for name, data in outputs.items():
            (directory / (name + ".part")).write_bytes(data)
        for name in outputs:
            (directory / (name + ".part")).rename(directory / name)
    except OSError:
        for name in outputs:
            (directory / (name + ".part")).unlink(missing_ok=True)
            (directory / name).unlink(missing_ok=True)
        directory.rmdir()
        raise


def build_patch(bin_path, directory=None, version=None, dflash=None):
    directory = directory or bin_path.parent / "doors-v4"
    with bin_path.open("rb") as stream:
        image = stream.read(PFLASH_SIZE + 1)
    if len(image) > PFLASH_SIZE:
        raise ValueError(f"Expected {PFLASH_SIZE} bytes of PFlash. The input file is too large.")
    template, stock_app = load_template()
    patched = patch_image(image, stock_app)
    version = software_version(bin_path, image, version, dflash)
    patch_name = f"FL_3C8959701_{version}_auto_mirror_fold_patch.odx"
    original_name = f"FL_3C8959701_{version}_ORIGINAL_DRIVER_FIXED_OFFLINE.odx"
    save_outputs(directory, {
        PATCHED_NAME: patched,
        original_name: build_odx(template, image, version, patched=False),
        patch_name: build_odx(template, patched, version, patched=True),
    })
    return "\n".join((
        f"Software version (F189): {version}",
        f"PFlash: {directory / PATCHED_NAME}",
        f"ODX:    {directory / patch_name}",
        f"Rollback ODX: {directory / original_name}",
        f"Application checksum: {patched[CHECKSUM_OFFSET]:02X}. CRC32: {zlib.crc32(patched[:APP_SIZE]):08X}.",
    ))


def main():
    if sys.platform == "win32" and not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(
        description="VW CC mirror-fold V4 patch and ODX generator.",
        epilog=BANNER,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("bin", nargs="?", type=Path, help="original pflash.bin (98304 bytes)")
    parser.add_argument("-o", "--output", type=Path,
                        help="new output directory (default: doors-v4 next to the input BIN)")
    parser.add_argument("--dflash", type=Path, help="DFlash BIN from the same module for reading F189")
    parser.add_argument("--sw-version",
                        help="four-character F189 (letters and digits) from ODIS")
    parser.add_argument("--version", action="version", version=f"%(prog)s v{VERSION}")
    parser.add_argument("--license", action="store_true", help="print the MIT and Beerware license texts")
    args = parser.parse_args()
    if args.license:
        print(LICENSE_TEXT, end="")
        return 0
    if args.bin is None:
        parser.error("provide the original pflash.bin")
    print(BANNER, flush=True)
    try:
        print(build_patch(args.bin, args.output, args.sw_version, args.dflash))
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
