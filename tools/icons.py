"""Generate the same download mark in each installer's native icon format."""
from functools import lru_cache
from struct import pack
from zlib import compress, crc32


def chunk(kind, data):
    return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))


def pixel(x, y):
    # Rounded navy tile with a mint arrow and white tray on a 100-unit grid.
    dx, dy = max(abs(x - 50) - 25, 0), max(abs(y - 50) - 25, 0)
    if dx * dx + dy * dy > 20 * 20:
        return (0, 0, 0, 0)
    u = abs(x - 50)
    if (u <= 5 and 23 < y < 56) or (u <= 20 and 51 < y + u < 65 and y - u > 25):
        return (76, 236, 193, 255)
    if (20 <= u <= 27 and 61 < y <= 76) or (u <= 27 and 69 < y <= 76):
        return (239, 245, 255, 255)
    return (16, int(30 + y * .16), int(56 + x * .21), 255)


@lru_cache
def png(size):
    scale = 100 / size
    raw = bytearray()
    for j in range(size):
        raw.append(0)
        for i in range(size):
            if size >= 256:
                raw.extend(pixel((i + .5) * scale, (j + .5) * scale))
            else:
                samples = [pixel((i + dx) * scale, (j + dy) * scale)
                           for dx in (.25, .75) for dy in (.25, .75)]
                raw.extend(sum(c) // 4 for c in zip(*samples))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", compress(raw, 9)) + chunk(b"IEND", b""))


def ico():
    sizes = [16, 32, 48, 64, 128, 256]
    offsets = 6 + 16 * len(sizes)
    header = pack("<HHH", 0, 1, len(sizes))
    data = b""
    for size in sizes:
        image = png(size)
        header += pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image), offsets + len(data))
        data += image
    return header + data


def icns():
    images = b""
    for tag, size in [(b"icp4", 16), (b"icp5", 32), (b"icp6", 64), (b"ic07", 128),
                      (b"ic08", 256), (b"ic09", 512), (b"ic10", 1024)]:
        data = png(size)
        images += tag + pack(">I", 8 + len(data)) + data
    return b"icns" + pack(">I", len(images) + 8) + images
