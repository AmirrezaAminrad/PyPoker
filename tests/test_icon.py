"""App icon: drawn at any size, and the .ico packs one valid PNG per size."""
from __future__ import annotations

import os
import struct
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from gfx.icon import ICO_SIZES, ico_bytes, make_icon  # noqa: E402


class TestIcon(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()

    def test_sizes_and_transparent_corners(self):
        for n in (16, 32, 64, 256):
            icon = make_icon(n)
            self.assertEqual(icon.get_size(), (n, n))
            self.assertEqual(icon.get_at((0, 0)).a, 0)        # round chip, clear corners
            self.assertGreater(icon.get_at((n // 2, n // 2)).a, 200)

    def test_ico_entries(self):
        """PNG only at 256 px; smaller sizes are 32-bit DIBs whose top row
        (stored last) has the chip's transparent corner."""
        data = ico_bytes()
        reserved, kind, count = struct.unpack_from("<HHH", data)
        self.assertEqual((reserved, kind, count), (0, 1, len(ICO_SIZES)))
        for i, n in enumerate(ICO_SIZES):
            w, h, _, _, _, bpp, size, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * i)
            self.assertEqual((w, h, bpp), (n % 256, n % 256, 32))
            self.assertLessEqual(offset + size, len(data))
            if n >= 256:
                self.assertEqual(data[offset:offset + 8], b"\x89PNG\r\n\x1a\n")
                continue
            hdr, dw, dh, planes, dbpp = struct.unpack_from("<IiiHH", data, offset)
            self.assertEqual((hdr, dw, dh, planes, dbpp), (40, n, 2 * n, 1, 32))
            mask = ((n + 31) // 32) * 4 * n
            self.assertEqual(size, 40 + n * n * 4 + mask)
            top_left = offset + 40 + (n - 1) * n * 4      # last stored row = top
            self.assertEqual(data[top_left + 3], 0)        # alpha of the corner pixel
            centre = offset + 40 + (n // 2 * n + n // 2) * 4
            self.assertGreater(data[centre + 3], 200)


if __name__ == "__main__":
    unittest.main()
