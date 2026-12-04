"""Table layout: seats stay on screen and clear of the log column at the
small desktop size, and the results band never runs into the top seat."""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from gfx import theme  # noqa: E402
from gfx.table import (SEAT_EDGE_GAP, SEAT_LABEL_RISE,  # noqa: E402
                       SEAT_PLATE_HALF_H, SEAT_PLATE_HALF_W, TableRenderer)


class _Stub:
    pass


class TableLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((10, 10))

    def _table(self, size):
        return TableRenderer(_Stub(), size)

    def test_side_seats_stay_inside_the_window_and_clear_the_log(self):
        for size in ((1024, 768), (1366, 768), (1280, 800), (1920, 1031)):
            t = self._table(size)
            log = t.log_panel_rect()
            for n in (3, 4, 6, 7, 9):
                for x, _y in t.seat_anchors(n):
                    self.assertGreaterEqual(x - SEAT_PLATE_HALF_W, 0,
                                            f"{size} {n}p plate off left edge")
                    self.assertLessEqual(
                        x + SEAT_PLATE_HALF_W, log.left - SEAT_EDGE_GAP + 1,
                        f"{size} {n}p plate under the log column")

    def test_results_room_is_tracked_from_the_top_seat(self):
        t = self._table((1024, 768))
        t.seat_anchors(4)
        top = min(y for _x, y in t._anchors)
        self.assertEqual(
            t.results_room(),
            top - SEAT_PLATE_HALF_H - SEAT_LABEL_RISE - theme.RESULTS_Y - 4)

    def test_every_hole_row_reads_as_its_owners(self):
        """A row must sit clearly nearer its own nameplate than any other, or
        carry a tether that starts on the row and ends on its own plate."""
        from gfx.table import OWNER_MARGIN, _plate_rect, _rect_gap
        for size in ((1366, 768), (1366, 800), (1920, 1031)):
            t = self._table(size)
            for n in range(2, 10):
                for count, board in ((2, True), (4, True), (5, False)):
                    t.plan_rows([count] * n, hero=0, board=board)
                    anchors = t.seat_anchors(n)
                    for i, a in enumerate(anchors[1:], 1):
                        row = t.hole_row_rect(a, count)
                        own = _rect_gap(row, _plate_rect(a))
                        nearest = min(_rect_gap(row, _plate_rect(o))
                                      for o in anchors if o != a)
                        ends = t.row_tether(a, count)
                        where = f"{size} {n}p {count} cards seat {i}"
                        if own + OWNER_MARGIN <= nearest:
                            self.assertIsNone(ends, where)
                            continue
                        self.assertIsNotNone(ends, where)
                        start, end = ends
                        self.assertTrue(row.inflate(2, 2).collidepoint(start),
                                        where)
                        self.assertTrue(
                            _plate_rect(a).inflate(2, 2).collidepoint(end),
                            where)


if __name__ == "__main__":
    unittest.main()
