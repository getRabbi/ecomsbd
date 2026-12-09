"""A QR code encoder for short links (ISO/IEC 18004), so no client needs a QR library.

Byte mode (UTF-8), error correction level M (15 % of the symbol can be damaged:
enough for a QR burned into a video), versions 1-10 (up to 213 bytes; a
``/go/{code}`` link is about 31). The mask with the lowest penalty is chosen as the
standard describes. The answer is the module matrix; the web (canvas) and the phone
(``CustomPainter``) draw it, so both print the same code. Checked module by module
against the Dart ``qr`` package in ``test/features/overlay_studio_test.dart``.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["QrMatrix", "encode"]

#: Level M per version: (EC codewords per block, [(blocks, data codewords per block)]).
_BLOCKS_M: dict[int, tuple[int, list[tuple[int, int]]]] = {
    1: (10, [(1, 16)]),
    2: (16, [(1, 28)]),
    3: (26, [(1, 44)]),
    4: (18, [(2, 32)]),
    5: (24, [(2, 43)]),
    6: (16, [(4, 27)]),
    7: (18, [(4, 31)]),
    8: (22, [(2, 38), (2, 39)]),
    9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
_ALIGN: dict[int, list[int]] = {
    1: [],
    2: [6, 18],
    3: [6, 22],
    4: [6, 26],
    5: [6, 30],
    6: [6, 34],
    7: [6, 22, 38],
    8: [6, 24, 42],
    9: [6, 26, 46],
    10: [6, 28, 50],
}
_FORMAT_M = 0  # the two level bits of M


@dataclass(frozen=True, slots=True)
class QrMatrix:
    version: int
    mask: int
    #: Rows top to bottom; ``"1"`` is a dark module. No quiet zone.
    rows: tuple[str, ...]

    @property
    def size(self) -> int:
        return len(self.rows)


# ----------------------------------------------------------- Reed-Solomon ---

_EXP = [0] * 512
_LOG = [0] * 256
_value = 1
for _i in range(255):
    _EXP[_i] = _value
    _LOG[_value] = _i
    _value <<= 1
    if _value & 0x100:
        _value ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _mul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def _generator(degree: int) -> list[int]:
    poly = [1]
    for i in range(degree):
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _mul(coef, _EXP[i])
        poly = nxt
    return poly


def _ec(data: list[int], degree: int) -> list[int]:
    gen = _generator(degree)
    rem = [*data, *([0] * degree)]
    for i in range(len(data)):
        coef = rem[i]
        if coef:
            for j in range(1, len(gen)):
                rem[i + j] ^= _mul(gen[j], coef)
    return rem[len(data) :]


# --------------------------------------------------------------- codewords ---


def _capacity(version: int) -> int:
    _, groups = _BLOCKS_M[version]
    return sum(n * size for n, size in groups)


def _codewords(payload: bytes, version: int) -> list[int]:
    count_bits = 8 if version < 10 else 16
    bits: list[int] = []

    def put(value: int, length: int) -> None:
        bits.extend((value >> (length - 1 - i)) & 1 for i in range(length))

    put(0b0100, 4)
    put(len(payload), count_bits)
    for byte in payload:
        put(byte, 8)
    capacity = _capacity(version) * 8
    put(0, min(4, capacity - len(bits)))
    put(0, (-len(bits)) % 8)
    data = [int("".join(map(str, bits[i : i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0xEC
    while len(data) < _capacity(version):
        data.append(pad)
        pad ^= 0xEC ^ 0x11
    degree, groups = _BLOCKS_M[version]
    blocks: list[list[int]] = []
    start = 0
    for n, size in groups:
        for _ in range(n):
            blocks.append(data[start : start + size])
            start += size
    ecs = [_ec(block, degree) for block in blocks]
    out: list[int] = []
    for i in range(max(len(b) for b in blocks)):
        out.extend(b[i] for b in blocks if i < len(b))
    for i in range(degree):
        out.extend(e[i] for e in ecs)
    return out


# ---------------------------------------------------------------- symbol ---


class _Symbol:
    def __init__(self, version: int) -> None:
        self.version = version
        self.size = version * 4 + 17
        self.dark = [[False] * self.size for _ in range(self.size)]
        self.fixed = [[False] * self.size for _ in range(self.size)]

    def set(self, x: int, y: int, dark: bool) -> None:
        self.dark[y][x] = dark
        self.fixed[y][x] = True

    def functions(self) -> None:
        size = self.size
        for i in range(size):
            self.set(6, i, i % 2 == 0)
            self.set(i, 6, i % 2 == 0)
        for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
            for dy in range(-4, 5):
                for dx in range(-4, 5):
                    x, y = cx + dx, cy + dy
                    if 0 <= x < size and 0 <= y < size:
                        dist = max(abs(dx), abs(dy))
                        self.set(x, y, dist not in (2, 4))
        spots = _ALIGN[self.version]
        last = len(spots) - 1
        for i, ay in enumerate(spots):
            for j, ax in enumerate(spots):
                if (i, j) in ((0, 0), (0, last), (last, 0)):
                    continue
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self.set(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)
        self.format_bits(0)
        if self.version >= 7:
            rem = self.version
            for _ in range(12):
                rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
            bits = self.version << 12 | rem
            for i in range(18):
                bit = (bits >> i) & 1 == 1
                a, b = size - 11 + i % 3, i // 3
                self.set(a, b, bit)
                self.set(b, a, bit)

    def format_bits(self, mask: int) -> None:
        data = _FORMAT_M << 3 | mask
        rem = data
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        bits = (data << 10 | rem) ^ 0x5412
        size = self.size

        def bit(i: int) -> bool:
            return (bits >> i) & 1 == 1

        for i in range(6):
            self.set(8, i, bit(i))
        self.set(8, 7, bit(6))
        self.set(8, 8, bit(7))
        self.set(7, 8, bit(8))
        for i in range(9, 15):
            self.set(14 - i, 8, bit(i))
        for i in range(8):
            self.set(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            self.set(8, size - 15 + i, bit(i))
        self.set(8, size - 8, True)

    def place(self, codewords: list[int]) -> None:
        size = self.size
        total = len(codewords) * 8
        i = 0
        right = size - 1
        while right >= 1:
            if right == 6:
                right = 5
            upward = ((right + 1) & 2) == 0
            for vert in range(size):
                y = size - 1 - vert if upward else vert
                for j in range(2):
                    x = right - j
                    if not self.fixed[y][x] and i < total:
                        self.dark[y][x] = (codewords[i >> 3] >> (7 - (i & 7))) & 1 == 1
                        i += 1
            right -= 2

    def apply_mask(self, mask: int) -> None:
        for y in range(self.size):
            for x in range(self.size):
                if not self.fixed[y][x] and _masked(mask, x, y):
                    self.dark[y][x] = not self.dark[y][x]


def _masked(mask: int, x: int, y: int) -> bool:
    if mask == 0:
        return (x + y) % 2 == 0
    if mask == 1:
        return y % 2 == 0
    if mask == 2:
        return x % 3 == 0
    if mask == 3:
        return (x + y) % 3 == 0
    if mask == 4:
        return (x // 3 + y // 2) % 2 == 0
    if mask == 5:
        return x * y % 2 + x * y % 3 == 0
    if mask == 6:
        return (x * y % 2 + x * y % 3) % 2 == 0
    return ((x + y) % 2 + x * y % 3) % 2 == 0


_FINDER_LIKE = ([1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0], [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1])


def _penalty(dark: list[list[bool]]) -> int:
    size = len(dark)
    score = 0
    lines = [row[:] for row in dark] + [[dark[y][x] for y in range(size)] for x in range(size)]
    for line in lines:
        run = 1
        for k in range(1, size + 1):
            if k < size and line[k] == line[k - 1]:
                run += 1
                continue
            if run >= 5:
                score += 3 + (run - 5)
            run = 1
        cells = [1 if c else 0 for c in line]
        for k in range(size - 10):
            if cells[k : k + 11] in _FINDER_LIKE:
                score += 40
    for y in range(size - 1):
        for x in range(size - 1):
            if dark[y][x] == dark[y][x + 1] == dark[y + 1][x] == dark[y + 1][x + 1]:
                score += 3
    total = size * size
    darks = sum(sum(row) for row in dark)
    k = (abs(darks * 20 - total * 10) + total - 1) // total - 1
    return score + 10 * k


def encode(text: str) -> QrMatrix:
    """The smallest version that holds ``text``, with its best mask."""
    payload = text.encode("utf-8")
    version = next(
        (v for v in _BLOCKS_M if 4 + (8 if v < 10 else 16) + 8 * len(payload) <= 8 * _capacity(v)),
        None,
    )
    if version is None:
        raise ValueError("too long for a QR code here (213 bytes at most)")
    codewords = _codewords(payload, version)
    best: tuple[int, int, list[list[bool]]] | None = None
    for mask in range(8):
        symbol = _Symbol(version)
        symbol.functions()
        symbol.place(codewords)
        symbol.apply_mask(mask)
        symbol.format_bits(mask)
        score = _penalty(symbol.dark)
        if best is None or score < best[0]:
            best = (score, mask, symbol.dark)
    if best is None:  # pragma: no cover - eight masks were tried
        raise ValueError("no mask")
    _, mask, dark = best
    rows = tuple("".join("1" if cell else "0" for cell in row) for row in dark)
    return QrMatrix(version=version, mask=mask, rows=rows)
