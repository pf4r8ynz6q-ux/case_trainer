"""QR codes without a library: a short text as a picture (byte mode, error correction level M).

The page for two-factor login shows one (web/twofactor.py). It is drawn here because the text holds
the user's secret key, which must not go to another service. The standard is ISO/IEC 18004; this is
the part of it for up to 213 bytes (versions 1 to 10).
"""
import re

# version: (error correction bytes per block, data bytes in each block), level M
BLOCKS = {1: (10, (16,)), 2: (16, (28,)), 3: (26, (44,)), 4: (18, (32,) * 2), 5: (24, (43,) * 2),
          6: (16, (27,) * 4), 7: (18, (31,) * 4), 8: (22, (38,) * 2 + (39,) * 2),
          9: (22, (36,) * 3 + (37,) * 2), 10: (26, (43,) * 4 + (44,))}
# version: centers of the small squares that help a camera with a bent picture
ALIGN = {1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30), 6: (6, 34), 7: (6, 22, 38),
         8: (6, 24, 42), 9: (6, 26, 46), 10: (6, 28, 50)}
# The eight patterns that may be laid over the data; a field is inverted where the result is 0
MASKS = (lambda x, y: (x + y) % 2, lambda x, y: y % 2, lambda x, y: x % 3,
         lambda x, y: (x + y) % 3, lambda x, y: (x // 3 + y // 2) % 2,
         lambda x, y: x * y % 2 + x * y % 3, lambda x, y: (x * y % 2 + x * y % 3) % 2,
         lambda x, y: ((x + y) % 2 + x * y % 3) % 2)
BORDER = 4  # white fields around the code: without them it cannot be read


# ---------- the bytes ----------
def _times(left, right):
    """Multiply two numbers of the field GF(256) the error correction works in."""
    result = 0
    while right:
        if right & 1:
            result ^= left
        left, right = left << 1, right >> 1
        if left & 256:
            left ^= 0x11D
    return result


def _correction(data, count):
    """The ``count`` Reed-Solomon bytes for a block of data."""
    divisor, root = [1], 1
    for _ in range(count):  # (x - 1)(x - 2)(x - 4) ...
        divisor = [a ^ _times(b, root) for a, b in zip(divisor + [0], [0] + divisor)]
        root = _times(root, 2)
    rest = list(data) + [0] * count
    for start in range(len(data)):
        factor = rest[start]
        for offset, value in enumerate(divisor):
            rest[start + offset] ^= _times(value, factor)
    return rest[-count:]


def _smallest_version(length):
    """The smallest code that holds this many bytes."""
    for version, (_count, sizes) in BLOCKS.items():
        if sum(sizes) >= length + (3 if version > 9 else 2):  # 2 or 3 bytes say how long it is
            return version
    raise ValueError("This text is too long for a QR code.")


def _all_bits(content, version):
    """Data and error correction as a text of 0 and 1, in the order they are drawn."""
    count, sizes = BLOCKS[version]
    bits = f"0100{len(content):0{16 if version > 9 else 8}b}" + "".join(
        f"{byte:08b}" for byte in content) + "0000"
    bits = bits[:8 * sum(sizes)]
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(sum(sizes) - len(data))]
    blocks = [data[sum(sizes[:i]):sum(sizes[:i + 1])] for i in range(len(sizes))]
    extra = [_correction(block, count) for block in blocks]
    order = [block[i] for i in range(max(sizes)) for block in blocks if i < len(block)]
    order += [block[i] for i in range(count) for block in extra]
    return "".join(f"{byte:08b}" for byte in order)


# ---------- the picture ----------
def _with_check(value, bits, divisor):
    """A number followed by its check bits (used for the version and the pattern)."""
    rest = value << bits
    while rest.bit_length() > bits:
        rest ^= divisor << (rest.bit_length() - divisor.bit_length())
    return value << bits | rest


def _fixed(version):
    """The fields that do not depend on the text: {(x, y): dark}."""
    size, fields = 17 + 4 * version, {}
    for left, top in ((0, 0), (size - 7, 0), (0, size - 7)):  # the three large squares
        for x in range(max(left - 1, 0), min(left + 8, size)):
            for y in range(max(top - 1, 0), min(top + 8, size)):
                fields[x, y] = max(abs(x - left - 3), abs(y - top - 3)) in (0, 1, 3)
    centers = [(x, y) for x in ALIGN[version] for y in ALIGN[version] if (x, y) not in fields]
    for x, y in centers:
        for i in range(25):
            right, down = i % 5 - 2, i // 5 - 2
            fields[x + right, y + down] = max(abs(right), abs(down)) != 1
    for i in range(8, size - 8):  # the dotted lines
        fields.setdefault((i, 6), i % 2 == 0)
        fields.setdefault((6, i), i % 2 == 0)
    if version > 6:
        number = _with_check(version, 12, 0x1F25)
        for i in range(18):
            place = size - 11 + i % 3, i // 3
            fields[place] = fields[place[::-1]] = bool(number >> i & 1)
    return fields


def _pattern_fields(size, mask):
    """The two copies of the note which pattern was used."""
    number = _with_check(mask, 10, 0x537) ^ 0x5412  # level M is 00
    first = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)]
    first += [(14 - i, 8) for i in range(9, 15)]
    second = [(size - 1 - i, 8) for i in range(8)] + [(8, size - 15 + i) for i in range(8, 15)]
    fields = {(8, size - 8): True}
    for places in (first, second):
        fields.update({place: bool(number >> i & 1) for i, place in enumerate(places)})
    return fields


def _free_places(size, taken):
    """The fields for the data: two columns at a time from the right, up and down in turn."""
    columns = [x for x in range(size - 1, 0, -2) if x > 6] + [5, 3, 1]
    for turn, right in enumerate(columns):
        for y in range(size) if turn % 2 else range(size - 1, -1, -1):
            for x in (right, right - 1):
                if (x, y) not in taken:
                    yield x, y


def _penalty(rows):
    """How hard a picture is to read: long lines, blocks, look-alikes of the large squares."""
    columns = ["".join(column) for column in zip(*rows)]
    points = 0
    for line in rows + columns:
        points += sum(len(run) - 2 for run in re.findall("0{5,}|1{5,}", line))
        points += 40 * len(re.findall("(?=10111010000|00001011101)", line))
    for upper, lower in zip(rows, rows[1:]):
        points += 3 * sum(upper[x:x + 2] in ("00", "11") and upper[x:x + 2] == lower[x:x + 2]
                          for x in range(len(rows) - 1))
    dark = sum(row.count("1") for row in rows) / len(rows) ** 2
    return points + 10 * int(abs(dark - .5) * 20)


def _pictures(text):
    """The same code with each of the eight patterns, as lists of rows of 1 (dark) and 0."""
    content = text.encode()
    version = _smallest_version(len(content))
    size, fixed = 17 + 4 * version, _fixed(version)
    places = list(_free_places(size, {**fixed, **_pattern_fields(size, 0)}))
    bits = _all_bits(content, version).ljust(len(places), "0")
    for mask, pattern in enumerate(MASKS):
        fields = {**fixed, **_pattern_fields(size, mask)}
        fields.update({place: (bit == "1") != (pattern(*place) == 0)
                       for place, bit in zip(places, bits)})
        yield ["".join("01"[fields[x, y]] for x in range(size)) for y in range(size)]


def rows_of(text):
    """The code that is easiest to read, as rows of 1 (dark) and 0 (light)."""
    return min(_pictures(text), key=_penalty)


def drawing(text):
    """The code for an SVG picture: its ``size`` with the white border, and the ``path``."""
    rows = rows_of(text)
    path = "".join(f"M{run.start() + BORDER} {y + BORDER}h{len(run[0])}v1h-{len(run[0])}z"
                   for y, row in enumerate(rows) for run in re.finditer("1+", row))
    return {"size": len(rows) + 2 * BORDER, "path": path}
