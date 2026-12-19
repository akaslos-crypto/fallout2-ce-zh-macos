#!/usr/bin/env python3
"""Build static UI overrides from a player's own DAT files and translation ZIP.

Only the vetted single-frame controls below are eligible. Keep the stock FRM
header (anchors, timing and frame layout) and use the translated pixel plane.
The help screen needs its matching palette. No archive path is extracted.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
import sys
import zlib
from zipfile import BadZipFile, ZipFile

FRAMES = tuple(name + '.frm' for name in """
about aggdn aggoff aggup attackdn attackup autodwn automap autoup
barter berdn beroff berup burstdn burstup called chemdn chemup control
cowdn cowoff cowup cusdn cusoff custom cusup defdn defoff defup
di_done1 di_done2 di_talk di_talkp distdn distup endcmbtd endcmbtu
endturnd endturnu helpscrn invbox invmadn invmaup loot movemult
pickchar pip review rundn runup trade use weapdn weapup wm_army
wm_arroy wm_den wm_gecko wm_hills wm_klam wm_mltry wm_modoc wm_navar
wm_ncr wm_red wm_reno wm_sanfn wm_vlt13 wm_vlt15 wm_vltct wmapbox wminfce2
""".split())
PALETTE = 'helpscrn.pal'
WANTED = frozenset((*FRAMES, PALETTE))
MAX_BYTES = 512 * 1024
HEADER = struct.Struct('>IHHH12h7I')
FRAME = struct.Struct('>HHIhh')
PIXEL_START = HEADER.size + FRAME.size


def require(ok, message):
    if not ok:
        raise ValueError(message)


def original_assets(path):
    """Read only matching interface entries from a Fallout 2 DAT2 archive."""
    with path.open('rb') as stream:
        stream.seek(-8, 2)
        tree_size, total = struct.unpack('<II', stream.read(8))
        require(total == stream.tell() and 4 <= tree_size <= total - 8,
                f'Invalid DAT directory in {path.name}')
        tree = total - tree_size - 8
        stream.seek(tree)
        count, = struct.unpack('<I', stream.read(4))
        require(count <= tree_size // 17, 'Invalid DAT record count')
        entries = {}
        for _ in range(count):
            length, = struct.unpack('<I', stream.read(4))
            require(0 < length <= 4096, 'Invalid DAT path length')
            key = stream.read(length).decode('latin-1').lower().replace('\\', '/')
            record = struct.unpack('<BIII', stream.read(13))
            directory, _, name = key.rpartition('/')
            if directory == 'art/intrface' and name in WANTED:
                entries[name] = record
        require(stream.tell() == total - 8, 'Truncated DAT directory')
        for name, (compressed, size, packed, offset) in entries.items():
            require(0 < size <= MAX_BYTES and 0 < packed <= MAX_BYTES
                    and offset + packed <= tree, f'Invalid DAT entry for {name}')
            stream.seek(offset)
            data = stream.read(packed)
            if compressed:
                decoder = zlib.decompressobj()
                data = decoder.decompress(data, size + 1)
                require(decoder.eof and not decoder.unused_data
                        and not decoder.unconsumed_tail, f'Bad DAT stream for {name}')
            require(len(data) == size, f'Incorrect DAT size for {name}')
            yield name, data


def translated_assets(path):
    result = {}
    with ZipFile(path) as archive:
        for info in archive.infolist():
            key = info.filename.lower().replace('\\', '/')
            directory, _, name = key.rpartition('/')
            if name not in WANTED or directory.split('/')[-3:] != ['data', 'art', 'intrface']:
                continue
            require(name not in result, f'Ambiguous ZIP entry for {name}')
            require(0 < info.file_size <= MAX_BYTES, f'Invalid ZIP size for {name}')
            result[name] = archive.read(info)
    return result


def validate_frame(name, data):
    header = HEADER.unpack_from(data)
    version, _, action, frames = header[:4]
    require(version == 4 and frames == 1 and header[16:22] == (0,) * 6,
            f'Expected a static v4 frame for {name}')
    width, height, size, dx, dy = FRAME.unpack_from(data, HEADER.size)
    require(0 < width <= 4096 and 0 < height <= 4096 and width * height == size
            and size + PIXEL_START == len(data) == header[22] + HEADER.size,
            f'Invalid pixel plane for {name}')
    return action, width, height, dx, dy


def build(game, pack, out):
    require(not out.resolve().is_relative_to(game.resolve()),
            'Choose a build directory outside the game folder.')
    stock = {}
    for filename in ('master.dat', 'patch000.dat'):
        stock.update(original_assets(game / filename))
    zh = translated_assets(pack)
    for label, files in [('game', stock), ('translation', zh)]:
        missing = WANTED.difference(files)
        require(not missing, f'Missing {label} assets: {", ".join(sorted(missing))}')
    require(len(zh[PALETTE]) == len(stock[PALETTE]) == 33536, 'Invalid help palette')
    output = {PALETTE: zh[PALETTE]}
    for name in FRAMES:
        original, translated = stock[name], zh[name]
        require(validate_frame(name, original) == validate_frame(name, translated),
                f'Frame layout mismatch for {name}')
        output[name] = original[:PIXEL_START] + translated[PIXEL_START:]
    out.mkdir(parents=True, exist_ok=True)
    require(not any(out.iterdir()), 'Choose an empty interface output directory.')
    for name, data in output.items():
        with (out / name).open('xb') as file:
            file.write(data)
    print(f'Interface ready: {len(FRAMES)} FRMs and one help palette.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game', type=Path, required=True, help='Directory with master.dat and patch000.dat')
    parser.add_argument('--pack', type=Path, required=True, help='FO2_UPU_TChinese ZIP')
    parser.add_argument('--out', type=Path, required=True, help='Empty build directory ending in data/art/intrface')
    args = parser.parse_args()
    try:
        build(args.game, args.pack, args.out)
    except (OSError, ValueError, struct.error, zlib.error, BadZipFile, RuntimeError) as exc:
        sys.exit(f'Interface build failed: {exc}')
