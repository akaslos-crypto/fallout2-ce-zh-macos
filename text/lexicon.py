"""Read text records from DAT2 and reconcile their identifiers across editions."""

import codecs
from contextlib import nullcontext
import re
import struct
import zlib

MSG = re.compile(r"\{\s*(-?\d+)\s*\}\s*\{[^{}]*\}\s*\{([^{}]*)\}")
CUE = re.compile(r"^\s*(\d+)\s*[:：](.*)$")
REL = r"(?:dialog|game)/[a-z0-9_-]+\.msg|cuts/[a-z0-9_-]+\.(?:sve|txt)"
BIO = r"premade/[a-z0-9_-]+\.bio"
TEXT = re.compile(rf"(?:{REL}|{BIO})")
PACK_TEXT = re.compile(
    rf"(?:^|/)(?:text/(?:cht|chinese|traditional|zh[-_]tw)/({REL})|({BIO}))$"
)
ORIGINAL = "resources/patch_orig/patch000.dat"
HAN = re.compile(r"[\u3400-\u9fff]")
FMT = re.compile(
    r"%(?:%|(?:\d+\$)?[-+#0]*(?:\d+|\*)?(?:\.(?:\d*|\*))?"
    r"(?:hh|ll|[hljztL])?[diuoxXfFeEgGaAcspn])"
)
CONTROLS = re.compile(r"\*\*END-(?:PAR|DISK)\*\*|\\[ntr]")
MAX_SIZE = 3_000_000


def norm(name):
    return name.replace("\\", "/").lower()


def check(ok, desc):
    if not ok:
        raise ValueError(desc)


def read_dat(src, language="english", historical=False):
    """Read a DAT2 text subset from a path or an open binary stream.

    Older Interwise streams have zeroed Adler trailers. When reading that
    specific archive, require an intact DEFLATE stream, the expected length,
    the known zlib wrapper and four zero trailer bytes. ZipFile checks the
    outer CRC and the caller verifies the translation content fingerprint.
    """
    ctx = nullcontext(src) if hasattr(src, "read") else open(src, "rb")
    with ctx as fp:
        fp.seek(-8, 2)
        size, total = struct.unpack("<II", fp.read(8))
        check(total == fp.tell() and 4 <= size <= total - 8, "Invalid DAT2 length")
        tree = total - size - 8
        fp.seek(tree)
        count, = struct.unpack("<I", fp.read(4))
        check(count <= min(size // 17, 500_000), "Invalid DAT2 item count")
        names = {}
        for _ in range(count):
            length, = struct.unpack("<I", fp.read(4))
            check(0 < length < 4096, "Invalid DAT2 path length")
            name = norm(fp.read(length).decode("latin1"))
            rec = struct.unpack("<B3I", fp.read(13))
            key = name.removeprefix(f"text/{language}/")
            if TEXT.fullmatch(key):
                names[key] = rec
        check(fp.tell() == total - 8, "Invalid DAT2 directory length")

        budget = 64 * 1024 * 1024
        for name, (compressed, rawsize, packed, offset) in names.items():
            budget -= rawsize
            check(budget >= 0, "Unexpectedly large DAT2 text data")
            check(offset + packed <= tree and max(rawsize, packed) <= MAX_SIZE,
                  f"Invalid sizes for {name}")
            fp.seek(offset)
            raw = fp.read(packed)
            if compressed:
                legacy = historical and raw[:2] == b"\x78\xda" and raw[-4:] == b"\0" * 4
                dec = zlib.decompressobj(-15 if legacy else 15)
                data = dec.decompress(raw[2:-4] if legacy else raw, rawsize + 1)
                check(dec.eof and not dec.unused_data and not dec.unconsumed_tail,
                      f"Invalid stream for {name}")
            else:
                data = raw
            check(len(data) == rawsize, f"Invalid data size for {name}")
            yield name, data


def parse(name, content):
    # CE ignores newlines within message fields. Later definitions take
    # precedence, including duplicate zero-number entries.
    if name.endswith(".msg"):
        for match in MSG.finditer(content):
            yield f"{name}:{int(match[1])}", match[2].replace("\r", "").replace("\n", "")
    elif name.startswith("cuts/"):
        for i, line in enumerate(content.rstrip("\x1a").splitlines(), 1):
            match = CUE.match(line)
            if match:
                yield f"{name}:{int(match[1])}", match[2]
            elif line.strip():
                yield f"{name}:{i}", line
    elif name.endswith(".bio"):
        yield f"{name}:1", content.replace("\r", "").strip("\n")


def mixed_quote(exc):
    # Some CP950 files contain Western curly quotes from the original game.
    byte = exc.object[exc.start]
    if byte in (0x85, 0x91, 0x92, 0x93, 0x94, 0x96, 0x97):
        return bytes([byte]).decode("cp1252"), exc.start + 1
    return "\ufffd", exc.start + 1


codecs.register_error("fo2_mixed_quote", mixed_quote)


def decode(raw):
    for encoding in ("utf-8-sig", "cp950", "big5"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    return raw.decode("cp950", "fo2_mixed_quote")


def reason(key, en, val):
    """Return the reason to reject a translation, or an empty string."""
    if not en.strip():
        return "blank_source"
    if en.startswith("**END-") or val.startswith("**END-"):
        return "original_control"
    if not val.strip():
        return "missing"
    if "\ufffd" in val:
        return "bad_encoding"
    if val == en:
        return "unchanged"
    if not HAN.search(val):
        return "nonchinese"
    if FMT.findall(en) != FMT.findall(val) or (FMT.search(en) and en.count("%") != val.count("%")):
        return "placeholder"
    if CONTROLS.findall(en) != CONTROLS.findall(val):
        return "control"
    if any((ord(ch) < 32 and ch not in "\n\t") or ord(ch) == 127 for ch in val):
        return "control"
    if len(val.encode("utf8")) > (1023 if ".msg:" in key else 4095):
        return "length"
    return ""


def prefer_base(key):
    # UPU inserted and renumbered dialogue blocks. Prefer the Interwise ID
    # tables where the vanilla scripts expect the earlier numbering.
    path, number = key.split(":")
    if path.startswith("dialog/"):
        return path not in {"dialog/nccorbro.msg", "dialog/gsterm.msg", "dialog/qiturtrm.msg"}
    if path == "game/worldmap.msg":
        return int(number) >= 1000
    return path in {"game/quests.msg", "game/combatai.msg", "game/cmbatai2.msg"}


def select(entries, base, updated):
    chosen = {}
    for key, text in entries.items():
        candidates = (base, updated) if prefer_base(key) else (updated, base)
        for source in candidates:
            if key in source and not reason(key, text, source[key]):
                chosen[key] = source[key]
                break
    return chosen


def fix_pipboy(en, base, updated, chosen):
    """Keep the original engine's paragraph controls and Chinese line breaks.

    A space in an intentionally blank line suppresses fallback to English.
    """
    prefix = "game/pipboy.msg:"
    lines = {int(k[len(prefix):]): v for k, v in {**base, **updated}.items()
             if k.startswith(prefix)}
    # A translator credit in the original localized text shifted several
    # subsequent blocks. Realign them to the English script's record ranges.
    if lines.get(13057) == "**END-DISK**" and en.get(prefix + "13054") == "**END-DISK**":
        old = lines.copy()
        ranges = ((13020, 13028, 13020, 3), (13030, 13035, 13023, 2),
                  (13037, 13045, 13026, 4), (13047, 13050, 13049, 3),
                  (13052, 13053, 13054, 2))
        for start, last, first, amount in ranges:
            for i in range(last - start + 1):
                lines[start + i] = old.get(first + i, "") if i < amount else ""

    blanks, names = set(), set()
    for num, val in lines.items():
        if num < 1000:
            continue
        key = prefix + str(num)
        if key not in en or en[key].startswith("**END-") or val.startswith("**END-"):
            continue
        if not val.strip():
            if not en[key].strip():
                continue
            context = range(max(num - 15, num // 1000 * 1000), num)
            if not any(HAN.search(lines.get(i, "")) for i in context):
                continue
            blanks.add(key)
            val = "\u3000"
        elif 13000 <= num < 14000 and not HAN.search(val):
            if len(val) > 140 or not val.isprintable() or "%" in val:
                continue
            names.add(key)
        elif reason(key, en[key] or " ", val):
            continue
        chosen[key] = val
    return blanks, names
