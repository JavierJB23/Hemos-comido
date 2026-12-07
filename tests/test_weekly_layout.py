import unittest
from app.weekly_layout import card_geometry, card_width

class WeeklyLayoutTests(unittest.TestCase):
    def test_desktop_four_plus_three(self):
        g=card_geometry(1300,620,170)
        self.assertEqual((g.columns,g.rows),(4,2)); self.assertFalse(g.needs_scroll)
    def test_height_adapts_without_reducing_required_content(self):
        high=card_geometry(1200,650,160); low=card_geometry(1200,400,160)
        self.assertLess(low.height,high.height); self.assertGreaterEqual(low.height,160); self.assertFalse(low.needs_scroll)
    def test_long_content_forces_scroll_instead_of_truncation(self):
        g=card_geometry(1200,300,285); self.assertEqual(g.height,285); self.assertTrue(g.needs_scroll)
    def test_narrow_reflows_three_then_two_then_one(self):
        self.assertEqual([card_width(w)[0] for w in (700,500,250)],[3,2,1])
    def test_width_budget_for_every_supported_configuration(self):
        for w in (250,500,640,700,780,860,1024,1280,1366,1600,1920):
            with self.subTest(w=w):
                g=card_geometry(w,400,160)
                self.assertLessEqual(g.columns*g.width+(g.columns-1)*12+24,w)
                self.assertGreaterEqual(g.width,180); self.assertLessEqual(g.width,340)
    def test_common_height_accounts_for_exact_gap_and_margins(self):
        g=card_geometry(1100,398,170)
        self.assertEqual(g.height,185); self.assertFalse(g.needs_scroll)
    def test_logical_dimensions_at_common_scaling(self):
        for width,height in ((1920,1080),(1600,900),(1366,768)):
            for scale in (1,1.25,1.5):
                w=int(width/scale)-70; h=int(height/scale)-230
                g=card_geometry(w,h,180)
                self.assertGreaterEqual(g.height,180)
                self.assertEqual(g.needs_scroll,g.rows*g.height+(g.rows-1)*12+16>h)
