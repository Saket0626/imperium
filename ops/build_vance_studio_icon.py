"""Export the original Studio V-mark as a multi-size Windows icon (stdlib only)."""

from pathlib import Path
import struct
import zlib


SIZES = (16, 32, 48, 64, 128, 256)
INK = (32, 31, 28, 255)
PAPER = (249, 247, 242, 255)
ACCENT = (220, 66, 26, 255)
MARK = ((44, 59), (86, 59), (124, 157), (162, 59), (204, 59), (145, 196), (103, 196))


def inside_polygon(x, y):
    inside = False
    previous = MARK[-1]
    for current in MARK:
        ax, ay = previous
        bx, by = current
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
        previous = current
    return inside


def color(x, y):
    if (x - 195) ** 2 + (y - 192) ** 2 <= 15**2:
        return ACCENT
    if inside_polygon(x, y):
        return INK
    dx, dy = max(37 - x, x - 219, 0), max(37 - y, y - 219, 0)
    return PAPER if dx * dx + dy * dy <= 31**2 else (0, 0, 0, 0)


def chunk(kind, data):
    return struct.pack("!I", len(data)) + kind + data + struct.pack("!I", zlib.crc32(kind + data))


def png(size):
    raw = bytearray()
    for y in range(size):
        raw.append(0)
        for x in range(size):
            pixels = [
                color((x + (sx + 0.5) / 3) * 256 / size, (y + (sy + 0.5) / 3) * 256 / size)
                for sy in range(3)
                for sx in range(3)
            ]
            alpha = sum(pixel[3] for pixel in pixels)
            raw.extend(
                [
                    round(sum(pixel[channel] * pixel[3] for pixel in pixels) / alpha) if alpha else 0
                    for channel in range(3)
                ]
                + [round(alpha / len(pixels))]
            )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack("!IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def build(path):
    images = [(size, png(size)) for size in SIZES]
    offset = 6 + 16 * len(images)
    header = bytearray(struct.pack("<HHH", 0, 1, len(images)))
    for size, data in images:
        width = size if size < 256 else 0
        header.extend(struct.pack("<BBBBHHII", width, width, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(header) + b"".join(data for _, data in images))


if __name__ == "__main__":
    build(Path(__file__).resolve().parent / "assets" / "vance-studio.ico")
