#!/usr/bin/env python3
"""Build Chinese message tables, subtitles and biographies in a fresh staging directory."""

import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile
import zlib

sys.dont_write_bytecode = True
import lexicon as lex
from lexicon import check


HERE = Path(__file__).resolve().parent
# Hash only the archive members we use. GitHub's branch/tag filename and ZIP
# compression can change even when the actual data is byte-for-byte identical.
TRANSLATION_COMMIT = "870bcaa58c0d6a4ad46a0dd2da57540425e60ad2"
TEXT_FINGERPRINT = "9b8c22dc747f023d51e5b3dfff6f9b9f8f7da303b2eaf3a6c2dabf5437677a69"
RESOURCE = re.compile(r"\.(?:frm|acm|int|gcd|map|mve|lst|aaf|bio|txt|gam|pro)$", re.I)


def translation_files(path):
    """Read the pinned text subset into memory without unpacking the ZIP."""
    files = {}
    budget = 64 * 1024 * 1024
    check(path.stat().st_size <= 128 * 1024 * 1024, "汉化 ZIP 文件超出预期大小。")
    with ZipFile(path) as archive:
        for member in archive.infolist():
            name = lex.norm(member.filename)
            match = lex.PACK_TEXT.search(name)
            if match:
                key = match[1] or match[2]
            elif name == lex.ORIGINAL or name.endswith("/" + lex.ORIGINAL):
                key = lex.ORIGINAL
            else:
                continue
            budget -= member.file_size
            check(budget >= 0 and member.file_size <= lex.MAX_SIZE, "汉化资源超出预期大小。")
            check(key not in files, f"汉化包存在重名文件 {key}")
            files[key] = archive.read(member)

    digest = hashlib.sha256()
    for name, data in sorted(files.items()):
        digest.update(name.encode("ascii") + b"\0")
        digest.update(hashlib.sha256(data).digest())
    check(digest.hexdigest() == TEXT_FINGERPRINT,
          f"汉化资源版本不匹配。需要 FO2_UPU_TChinese 的 {TRANSLATION_COMMIT} 版本 ZIP。")
    return files


def simplify(entries, tracks):
    """Use Foundation locally. Compile our own helper in a private temp dir."""
    text = json.dumps([entries, tracks], ensure_ascii=False).encode("utf-8")
    with tempfile.TemporaryDirectory(prefix="f2zh-") as tmp:
        binary = Path(tmp) / "simplify"
        subprocess.run(["/usr/bin/clang", "-fobjc-arc", "-framework", "Foundation",
                        str(HERE / "simplify.m"), "-o", str(binary)], check=True)
        result = subprocess.run([str(binary)], input=text, stdout=subprocess.PIPE, check=True)
    simple, captions = json.loads(result.stdout)
    check(simple.keys() == entries.keys() and captions.keys() == tracks.keys(),
          "简繁转换后的文本编号异常。")
    return simple, captions


def corrections():
    """Project-written missing strings and compact combat-log formats."""
    fixes = json.loads((HERE / "corrections.json").read_text(encoding="utf-8"))
    for start in (500, 550, 600, 700):
        for offset in (11, 12, 13, 20, 21, 22, 23, 24, 25, 26, 27, 28):
            who = "%s的%s" if offset in (11, 12, 21, 22, 25, 26) else "%s"
            damage = "%d" if offset <= 20 else ("1" if offset <= 24 else "0")
            crit = "暴击" if offset in (11, 20, 21, 24, 25, 28) else ""
            fixes[f"game/combat.msg:{start + offset}"] = f"{who}受到{damage}点{crit}伤害"
    return fixes


def lookup(game, translation):
    """Only accept translations for the current game's own record IDs."""
    # The original patch archive replaces whole master files, not single lines.
    dat = dict(lex.read_dat(game / "master.dat"))
    dat.update(lex.read_dat(game / "patch000.dat"))
    en = {key: text for name, data in dat.items()
          for key, text in lex.parse(name, data.decode("cp1252", "replace"))}
    check("game/combat.msg:511" in en, "需要英文版 Fallout 2 的 master.dat 和 patch000.dat。")

    files = translation_files(translation)
    base, updated, tracks = {}, {}, {}
    for name, raw in lex.read_dat(BytesIO(files.pop(lex.ORIGINAL)), "cht", historical=True):
        base.update(lex.parse(name, lex.decode(raw)))
    for name, raw in files.items():
        text = lex.decode(raw)
        updated.update(lex.parse(name, text))
        if name.endswith(".sve") and lex.HAN.search(text):
            tracks[name] = text

    chosen = lex.select(en, base, updated)
    blank, names = lex.fix_pipboy(en, base, updated, chosen)
    simple, tracks = simplify(chosen, tracks)
    zh = {}
    for key, text in simple.items():
        issue = lex.reason(key, en[key], text)
        if (not issue or key in blank or key in names or
                (issue == "blank_source" and key.startswith("game/pipboy.msg:"))):
            zh[key] = text
    for key, text in corrections().items():
        if key in en and not lex.reason(key, en[key], text):
            zh[key] = text

    # Keep program control markers, paths and original credits untouched.
    zh.pop("game/misc.msg:20", None)
    for key in list(zh):
        source = en[key]
        if "**END-" in source or "**END_" in source or RESOURCE.search(source):
            del zh[key]
    check(len(zh) > 60000, "有效汉化条目不足。请核对英文游戏数据的版本。")
    return dat, zh, tracks


def encode_text(zh, tracks, out):
    """Encode the same two-byte character indices as the CE renderer."""
    strings = [*zh.values(), *tracks.values(), "背包地图人物终端技能•"]
    book = sorted({c for text in strings for c in text if ord(c) > 127})
    check(0 < len(book) <= 94 * 126, "字表长度超出引擎限制。")
    table = {c: bytes((0xA1 + i // 126, 0x81 + i % 126)) for i, c in enumerate(book)}

    def encode(text):
        return b"".join(table[c] if c in table else c.encode("ascii") for c in text)

    records = {}
    for key, value in zh.items():
        if ".msg:" not in key:
            continue
        data = encode(value.replace("\r", "").replace("\n", ""))
        check(0 < len(key) <= 192 and 0 < len(data) < 1024 and b"\0" not in data,
              f"消息长度或编码异常 {key}")
        records[key.encode("ascii")] = data
    check(len(records) <= 150000, "消息总数超出引擎限制。")
    with (out / "zh" / "local.pak").open("xb") as f:
        f.write(b"F2ZH" + struct.pack("<II", len(book), len(records)))
        for c in book:
            f.write(c.encode("utf-8").ljust(4, b"\0"))
        for key, data in sorted(records.items()):
            f.write(struct.pack("<HH", len(key), len(data)) + key + data)
    print(f"中文消息 {len(records):,} 条，非 ASCII 字符 {len(book):,} 个。")
    return encode


def write_lines(path, rows):
    with path.open("xb") as f:
        f.write(b"\r\n".join(rows) + b"\r\n")


def subtitles(dat, zh, tracks, encode, out):
    cuts = out / "data/text/english/cuts"
    cuts.mkdir(parents=True)
    # SVE tracks contain their own timing and sometimes additional cues.
    for name, track in tracks.items():
        rows = []
        for line in track.splitlines():
            cue = re.fullmatch(r"\s*([0-9]+)[:：](.*)", line)
            if cue:
                encoded = encode(cue[1] + ":" + cue[2].strip())
                check(len(encoded) < 250 and b"\0" not in encoded, f"字幕过长或编码异常 {name}")
                rows.append(encoded)
        if rows:
            write_lines(cuts / Path(name).name, rows)
    for name, raw in dat.items():
        if not name.startswith("cuts/") or not name.endswith(".txt"):
            continue
        rows = []
        changed = False
        for i, row in enumerate(raw.splitlines(), 1):
            match = re.match(rb"^(\s*([0-9]+):)(.*)", row)
            index = int(match[2]) if match else i
            text = zh.get(f"{name}:{index}")
            if text:
                changed = True
                row = (match[1] if match else b"") + encode(text)
            rows.append(row)
        if changed:
            write_lines(cuts / Path(name).name, rows)
    for key, text in zh.items():
        if key.startswith("premade/"):
            filename = Path(key.split(":")[0]).name
            lines = [encode(line.strip()) for line in text.splitlines()]
            write_lines(out / "data/premade" / filename, lines)
    print(f"生成字幕 {len(list(cuts.iterdir()))} 份，预设人物传记 {len(list((out / 'data/premade').iterdir()))} 份。")


def build(game, translation, out):
    root = out.resolve()
    source = game.resolve()
    check(root != source and source not in root.parents, "请选择游戏目录以外的构建目录。")
    check(not out.is_symlink() and not (out / "data").is_symlink(), "输出目录不能是符号链接。")
    folders = ("zh", "data/text", "data/premade")
    for name in folders:
        target = out / name
        check(not target.is_symlink() and
              (not target.exists() or (target.is_dir() and not any(target.iterdir()))),
              f"拒绝覆盖现有内容 {target}")
    dat, zh, tracks = lookup(source, translation)
    out.mkdir(parents=True, exist_ok=True)
    (out / "data").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        pending = Path(tmp)
        (pending / "zh").mkdir()
        (pending / "data/premade").mkdir(parents=True)
        encode = encode_text(zh, tracks, pending)
        subtitles(dat, zh, tracks, encode, pending)
        for name in folders:
            (pending / name).rename(out / name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", type=Path, required=True, help="英文游戏目录")
    parser.add_argument("--translation", type=Path, required=True, help="FO2_UPU_TChinese ZIP")
    parser.add_argument("--out", type=Path, required=True, help="生成本地资源的目录")
    args = parser.parse_args()
    try:
        build(args.game, args.translation, args.out)
    except (OSError, ValueError, BadZipFile, struct.error, zlib.error, subprocess.CalledProcessError) as error:
        sys.exit(f"中文资源构建失败。{error}")
