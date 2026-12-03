"""Core tests (no UI needed). Run with:  python -m unittest discover tests"""
import json
import pytest
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from modshot.core import files
from modshot.core.export import encode
from modshot.core.fonts import FontResolver, scan_fonts
from modshot.core.model import (MAX_UPLOAD_BYTES, Border, Crop, LogoLayer, TextLine, new_project,
                                 remembered_style)
from modshot.core.render import clamp_crop, crop_rect, render


def noisy_image(w, h):
    """A detailed test image (hard to compress, like a real screenshot)."""
    import os
    img = Image.frombytes("RGB", (w, h), os.urandom(w * h * 3))
    return img


def circle_logo(size=200):
    logo = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(logo).ellipse([0, 0, size - 1, size - 1], fill=(30, 140, 220, 255))
    return logo


class CropTests(unittest.TestCase):
    def test_square_crop_of_wide_image_uses_full_height(self):
        l, t, r, b = crop_rect(1920, 1080, 1.0, Crop())
        self.assertAlmostEqual(b - t, 1080)
        self.assertAlmostEqual(r - l, 1080)
        self.assertAlmostEqual((l + r) / 2, 960)

    def test_crop_never_leaves_the_image(self):
        c = Crop(zoom=2.0, cx=0.0, cy=1.0)
        clamp_crop(c, 1920, 1080, 1.0)
        l, t, r, b = crop_rect(1920, 1080, 1.0, c)
        self.assertGreaterEqual(l, 0)
        self.assertLessEqual(b, 1080)

    def test_zoom_below_one_is_clamped(self):
        c = Crop(zoom=0.3)
        clamp_crop(c, 1920, 1080, 1.0)
        self.assertEqual(c.zoom, 1.0)


class FileTests(unittest.TestCase):
    def test_naming_and_numbering(self):
        with tempfile.TemporaryDirectory() as d:
            base = files.default_basename("Thumbnail", "Zwolle")
            self.assertEqual(base, "Thumbnail_Zwolle")
            first = files.unique_path(d, base, "jpg")
            self.assertEqual(first.name, "Thumbnail_Zwolle.jpg")
            first.write_bytes(b"x")
            self.assertEqual(files.unique_path(d, base, "jpg").name, "Thumbnail_Zwolle_2.jpg")

    def test_sanitize_keeps_spaces_removes_illegal(self):
        self.assertEqual(files.sanitize_name('Pine: Cabin/Pack?'), "Pine CabinPack")
        self.assertEqual(files.sanitize_name("   "), "Untitled")

    def test_export_detection(self):
        self.assertTrue(files.is_export_name("Thumbnail_Zwolle.jpg"))
        self.assertTrue(files.is_export_name("preview_Zwolle_2.png"))
        self.assertFalse(files.is_export_name("01-October-20-18-07-01.png"))

    def test_listing_and_sorting(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("b.png", "a.jpg", "Thumbnail_X.jpg", "notes.txt"):
                (Path(d) / n).write_bytes(b"x")
            entries = files.list_images(d)
            self.assertEqual(len(entries), 3)
            names = [e.name for e in files.sort_entries(entries, "name_asc")]
            self.assertEqual(names, ["a.jpg", "b.png", "Thumbnail_X.jpg"])


class ExportTests(unittest.TestCase):
    def test_auto_quality_fits_under_limit(self):
        img = noisy_image(1024, 1024)
        enc = encode(img, "jpg", auto_quality=True)
        self.assertLessEqual(enc.size, MAX_UPLOAD_BYTES)
        self.assertFalse(enc.over_limit)

    def test_png_over_limit_is_flagged(self):
        enc = encode(noisy_image(1024, 1024), "png")
        self.assertTrue(enc.over_limit)


class RenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts = FontResolver(scan_fonts())

    def test_render_size_and_hits(self):
        p = new_project(None, "", False)
        p.lines[0].text = "Zwolle"
        p.logos = [LogoLayer(logo_id="logo1", anchor="tl")]
        out, hits = render(p, Image.new("RGB", (1920, 1080), (60, 120, 60)), 1024, 1024, self.fonts,
                           {"logo1": circle_logo()})
        self.assertEqual(out.size, (1024, 1024))
        kinds = sorted(h.kind for h in hits)
        self.assertEqual(kinds, ["logo", "text"])
        logo_hit = next(h for h in hits if h.kind == "logo")
        self.assertAlmostEqual(logo_hit.x0, 0.04, delta=0.01)  # margin honoured

    def test_white_outline_is_drawn(self):
        p = new_project(None, "", False)
        p.lines = []
        p.logos = [LogoLayer(logo_id="logo1", anchor="mc", size_pct=0.3, outline_pct=0.02)]
        out, _ = render(p, Image.new("RGB", (1024, 1024), (0, 0, 0)), 1024, 1024, self.fonts,
                        {"logo1": circle_logo()})
        # just outside the logo's left edge should be white (the ring)
        x = int(1024 / 2 - 0.15 * 1024 - 0.01 * 1024)
        r, g, b = out.getpixel((x, 512))
        self.assertGreater(min(r, g, b), 200)

    def _two_banner_lines(self, join):
        p = new_project(None, "", False)
        p.banner_join = join
        a = p.lines[0]
        a.text, a.cy, a.size_pct = "Lyons Bay", 0.5, 0.12
        a.effects.banner_on, a.effects.banner_h_pct = True, 0.2
        b = TextLine(text="Subtitle", cy=0.62, size_pct=0.05)
        b.effects.banner_on, b.effects.banner_h_pct = True, 0.12
        p.lines.append(b)
        out, _ = render(p, Image.new("RGB", (1000, 1000), (200, 200, 200)), 1000, 1000, self.fonts, {})
        return out

    def test_joined_banners_do_not_darken_where_they_overlap(self):
        out = self._two_banner_lines(join=True)
        single = out.getpixel((20, 420))      # only the first banner
        overlap = out.getpixel((20, 590))     # where both banners overlap
        self.assertEqual(single, overlap)

    def test_unjoined_banners_add_up(self):
        out = self._two_banner_lines(join=False)
        self.assertLess(out.getpixel((20, 590))[0], out.getpixel((20, 420))[0])

    def test_rounded_border_fills_corners(self):
        p = new_project(None, "", False)
        p.lines = []
        p.border = Border(on=True, color="#FFFFFF", thickness_pct=0.01, radius_pct=0.1)
        out, _ = render(p, Image.new("RGB", (1000, 1000), (0, 0, 0)), 1000, 1000, self.fonts, {})
        self.assertEqual(out.getpixel((25, 25)), (255, 255, 255))   # corner outside the curve
        self.assertEqual(out.getpixel((500, 500)), (0, 0, 0))       # image inside

    def test_remembered_style_round_trip(self):
        p = new_project(None, "Arial", False)
        p.logos = [LogoLayer(logo_id="logo1", anchor="br")]
        p.lines[0].effects.banner_on = True
        p.border.on = True
        style = remembered_style(p, include_text_style=False)
        q = new_project(style, "Arial", False)
        self.assertEqual(q.logos[0].anchor, "br")
        self.assertTrue(q.lines[0].effects.banner_on)
        self.assertTrue(q.border.on)
        self.assertEqual(q.export.width, 1024)   # export always resets to CS2 defaults
        self.assertEqual(q.lines[0].text, "")


if __name__ == "__main__":
    unittest.main()


class ProfileTests(unittest.TestCase):
    def test_fresh_install_has_effects_banner_and_border_off(self):
        from modshot.core.model import new_project
        p = new_project(None, "Arial", False)
        e = p.lines[0].effects
        self.assertFalse(e.outline_on or e.shadow_on or e.banner_on)
        self.assertFalse(p.border.on)

    def test_profile_keeps_branding_text_and_refills_name(self):
        from modshot.core.model import apply_profile, profile_style
        p = new_project(None, "Arial", False)
        p.name = "Zwolle"
        p.lines[0].text = "Zwolle"
        p.lines.append(TextLine(text="Netherlands Region Packs", font_key="Arial"))
        p.logos = [LogoLayer(logo_id="logo1", anchor="tl"), LogoLayer(logo_id="nl", anchor="bl")]
        style = profile_style(p)
        self.assertEqual(style["lines"][0]["text"], "")   # map name is not part of the profile
        q = new_project(None, "Arial", False)
        q.name = "Lyons Bay"
        apply_profile(q, style)
        self.assertEqual([l.text for l in q.lines], ["Lyons Bay", "Netherlands Region Packs"])
        self.assertEqual([l.logo_id for l in q.logos], ["logo1", "nl"])

    def test_profile_export_folder(self):
        from modshot.core.settings import Settings
        s = Settings(dest_dir="D:/exports")
        prof = s.save_profile("NL", {})
        self.assertEqual(s.export_dir(), "D:/exports")
        s.active_profile = prof["id"]
        self.assertEqual(s.export_dir(), "D:/exports")       # no folder of its own: default
        prof["dest_dir"] = "D:/nl"
        self.assertEqual(s.export_dir(), "D:/nl")


class LogoAndPathTests(unittest.TestCase):
    def test_crop_circle_is_transparent_outside(self):
        from modshot.core.logo import crop_circle
        out = crop_circle(Image.new("RGB", (600, 400), (255, 0, 0)), 300, 200, 150)
        self.assertEqual(out.size, (300, 300))
        self.assertEqual(out.getpixel((0, 0))[3], 0)
        self.assertEqual(out.getpixel((150, 150)), (255, 0, 0, 255))

    def test_display_path_hides_user_folder(self):
        import os
        full = os.path.join(str(Path.home()), "AppData", "LocalLow")
        shown = files.display_path(full)
        self.assertTrue(shown.startswith("~"))
        self.assertNotIn(Path.home().name, shown)
        self.assertEqual(files.expand_path(shown), full)


FIXTURES = Path(__file__).parent / "fixtures"


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts = FontResolver(scan_fonts())

    def test_snap_angle(self):
        from modshot.core.model import snap_angle
        self.assertEqual(snap_angle(12.4), 10)
        self.assertEqual(snap_angle(13), 15)
        self.assertEqual(snap_angle(13, free=True), 13)
        self.assertEqual(snap_angle(190), -170)

    def test_rotated_hit_follows_shape(self):
        from modshot.core.render import Hit
        h = Hit("text", 0, 0.4, 0.45, 0.6, 0.55, 0.5, 0.5, angle=90, aspect=1.0)
        self.assertTrue(h.contains(0.5, 0.41))      # inside once turned upright
        self.assertFalse(h.contains(0.41, 0.5))     # was inside before turning

    def test_layer_order_controls_what_is_on_top(self):
        from modshot.core.model import bring_to_front
        p = new_project(None, "", False)
        line = p.lines[0]
        # An opaque full-width banner covers the centre with any font (Arial Black, for
        # one, has no block characters, so glyph-based checks fail on Windows).
        line.text, line.size_pct, line.color, line.cy = "Hi", 0.3, "#FF0000", 0.5
        fx = line.effects
        fx.banner_on, fx.banner_color, fx.banner_opacity = True, "#FF0000", 1.0
        fx.banner_h_pct, fx.banner_w_pct = 0.4, 1.0
        p.logos = [LogoLayer(logo_id="b", anchor="mc", size_pct=0.6, outline_on=False)]
        blue = Image.new("RGBA", (100, 100), (0, 0, 255, 255))
        src = Image.new("RGB", (500, 500), (0, 0, 0))
        out, _ = render(p, src, 500, 500, self.fonts, {"b": blue})
        self.assertEqual(out.getpixel((250, 250)), (0, 0, 255))       # logo in front by default
        bring_to_front(p, line)
        out, _ = render(p, src, 500, 500, self.fonts, {"b": blue})
        self.assertEqual(out.getpixel((250, 250))[2], 0)              # text now on top

    def test_left_aligned_text_starts_at_anchor(self):
        p = new_project(None, "", False)
        line = p.lines[0]
        line.text, line.align, line.cx, line.size_pct = "Wide\nlines here", "left", 0.2, 0.08
        _, hits = render(p, Image.new("RGB", (1000, 500)), 1000, 500, self.fonts, {})
        self.assertAlmostEqual(hits[0].x0, 0.2, delta=0.02)
        self.assertGreater(hits[0].y1 - hits[0].y0, 0.15)            # two lines tall

    def test_missing_logo_gets_placeholder(self):
        p = new_project(None, "", False)
        p.lines = []
        p.logos = [LogoLayer(logo_id="shared:gone.png", anchor="mc", outline_on=False)]
        out, hits = render(p, Image.new("RGB", (400, 400)), 400, 400, self.fonts, {})
        self.assertEqual(len(hits), 1)
        self.assertNotEqual(out.getpixel((200, 200)), (0, 0, 0))


class SharedFileTests(unittest.TestCase):
    def setUp(self):
        self.fonts = scan_fonts()

    def test_layout_fixture_loads(self):
        from modshot.core import layout
        doc = layout.load(FIXTURES / "YTShot_Riverbend_3.json")
        lines, logos, _warn = layout.to_layers(doc, self.fonts)
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(logos), 1)
        self.assertEqual(lines[0].align, "left")
        self.assertEqual(lines[0].rotation, -5)
        self.assertTrue(lines[0].follow_name)
        self.assertEqual(lines[1].text, "Episode 4\nThe new harbour")
        self.assertEqual(logos[0].logo_id, "shared:channel-logo.png")
        self.assertGreater(logos[0].z, lines[1].z)                    # back-to-front order kept

    def test_layout_round_trip_keeps_ids_and_unknown_fields(self):
        from modshot.core import layout
        doc = layout.load(FIXTURES / "YTShot_Riverbend_3.json")
        doc["future_setting"] = 42
        doc["layers"][0]["sparkle"] = True
        doc["layers"].insert(1, {"type": "sticker", "name": "arrow"})
        lines, logos, warn = layout.to_layers(doc, self.fonts)
        self.assertTrue(any("sticker" in w for w in warn))
        p = new_project(None, "", False)
        p.name, p.lines, p.logos = "Riverbend", lines, logos
        out = layout.make_doc(p, self.fonts, base=doc)
        self.assertEqual(out["future_setting"], 42)
        self.assertEqual(out["layers"][0]["id"], "title")
        self.assertTrue(out["layers"][0]["sparkle"])
        self.assertEqual(out["layers"][1]["type"], "sticker")
        self.assertEqual(out["layers"][-1]["file"], "channel-logo.png")
        self.assertAlmostEqual(out["layers"][-1]["outline"]["width"], 0.006, places=5)
        self.assertEqual(out["image"]["width"], 2560)

    def test_preset_has_no_image_or_name_text(self):
        from modshot.core import layout
        lines, logos, _ = layout.to_layers(layout.load(FIXTURES / "YTShot_Riverbend_3.json"), self.fonts)
        p = new_project(None, "", False)
        p.name, p.lines, p.logos = "Riverbend", lines, logos
        doc = layout.make_doc(p, self.fonts, preset="Bold title left", for_preset=True)
        self.assertIsNone(doc["image"])
        self.assertEqual(doc["map_name"], "")
        self.assertEqual(doc["layers"][0]["text"], "")
        with tempfile.TemporaryDirectory() as d:
            path = layout.preset_path(d, 'Bold: title?')
            path.parent.mkdir(parents=True)
            layout.save(path, doc)
            self.assertEqual(path.name, "Bold title.json")
            self.assertEqual(layout.list_presets(d)[0][0], "Bold title left")

    def test_too_new_layout_is_refused(self):
        from modshot.core import layout
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            p.write_text('{"format_version": 9, "layers": []}')
            with self.assertRaises(layout.LayoutError):
                layout.load(p)

    def test_locations_merge_keeps_other_apps_change(self):
        from modshot.core import locations
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ModsData" / "Video Thumbnail Overlay" / "locations.json"
            locations.write_locations("C:/shots", "C:/data", path=path)
            # The mod changes the data folder; then ModShot changes only the screenshots folder.
            raw = locations.read_locations(path)
            raw["data_dir"] = "D:/mod-data"
            path.write_text(__import__("json").dumps(raw))
            locations.write_locations(screenshots_dir="E:/shots", path=path)
            final = locations.read_locations(path)
            self.assertEqual(final["data_dir"], "D:/mod-data")
            self.assertEqual(final["screenshots_dir"], "E:/shots")
            self.assertFalse(path.with_name("locations.json.tmp").exists())

    def test_locations_fixture_reads(self):
        from modshot.core import locations
        data = locations.read_locations(FIXTURES / "locations.json")
        self.assertTrue(data["data_dir"].endswith("Video Thumbnail Overlay"))


class PreviewPackTests(unittest.TestCase):
    def test_numbering_continues_and_replace_lists_files(self):
        from modshot.core.preview import plan_files
        with tempfile.TemporaryDirectory() as d:
            for n in (1, 2, 5):
                (Path(d) / f"Preview_Lyons Bay_{n}.png").write_bytes(b"x")
            (Path(d) / "preview_lyons bay_3.JPG").write_bytes(b"x")
            (Path(d) / "Preview_Lyons Bay Extra_9.png").write_bytes(b"x")   # different name: ignored
            targets, replaced = plan_files(d, "Lyons Bay", 2, "png")
            self.assertEqual([t.name for t in targets], ["Preview_Lyons Bay_6.png", "Preview_Lyons Bay_7.png"])
            self.assertEqual(replaced, [])
            targets, replaced = plan_files(d, "Lyons Bay", 3, "png", replace=True)
            self.assertEqual(targets[0].name, "Preview_Lyons Bay_1.png")
            self.assertEqual(sorted(p.name for p in replaced),
                             ["Preview_Lyons Bay_1.png", "Preview_Lyons Bay_2.png"])   # old _3.JPG is kept

    def test_pack_overlays_per_image(self):
        from modshot.core.preview import PreviewPack
        thumb = new_project(None, "Arial", False)
        thumb.name = "Lyons Bay"
        thumb.lines[0].text = "Lyons Bay"
        thumb.logos = [LogoLayer(logo_id="a"), LogoLayer(logo_id="b")]
        pack = PreviewPack(name="Lyons Bay")
        pack.take_overlays(thumb)
        one, two = pack.add("1.png"), pack.add("2.png")
        two.logo_on = [False, True]
        two.title_on = False
        two.captions.lines.append(TextLine(text="Harbour District"))
        p1, map1, t1 = pack.project_for(one)
        p2, map2, t2 = pack.project_for(two)
        self.assertEqual([l.logo_id for l in p1.logos], ["a", "b"])
        self.assertEqual(map2, [1])
        self.assertEqual((t1, t2), (1, 0))
        self.assertEqual([l.text for l in p2.lines], ["Harbour District"])
        self.assertEqual(p1.export.width, 1920)
        pack.apply_to_all(two)
        self.assertEqual(one.logo_on, [False, True])
        pack.clear_all()
        self.assertEqual(pack.project_for(one)[0].logos, [])
        pack.set_name("Riverbend")
        self.assertEqual(pack.titles[0].text, "Riverbend")
        pack.reorder(["2.png", "1.png"])
        self.assertEqual([i.path for i in pack.items], ["2.png", "1.png"])


class ManageTests(unittest.TestCase):
    def _folder(self, d):
        names = {"01-October-20-18-07-01.png": 100, "Thumbnail_Zwolle.jpg": 10, "Preview_Zwolle_1.png": 20,
                 "YouTube_Riverbend.png": 30, "YTShot_Riverbend_3.png": 40, "YTShot_Riverbend_3.json": 1,
                 "YTShot_Riverbend_3_preview.jpg": 5, "YTShot_Old_Map_1.json": 1,
                 "YTShot_Lonely_2_preview.jpg": 5, "YTShot_NoLayout_4.png": 40, "notes.txt": 3,
                 "YTShot_Writing_5.json.tmp": 1}
        for n, size in names.items():
            (Path(d) / n).write_bytes(b"x" * size)

    def test_classify(self):
        from modshot.core import manage as m
        self.assertEqual(m.classify("ytshot_a_1_PREVIEW.JPG"), m.ROUGH)
        self.assertEqual(m.classify("YTShot_a_1.png"), m.YT_SHOT)
        self.assertEqual(m.classify("YTShot_a_1.json"), m.LAYOUT)
        self.assertEqual(m.classify("youtube_x.png"), m.YT_EXPORT)
        self.assertEqual(m.classify("Thumbnail_x.json"), m.OTHER)
        self.assertEqual(m.classify("shot.png"), m.ORIGINAL)

    def test_groups_orphans_and_summary(self):
        from modshot.core import manage as m
        with tempfile.TemporaryDirectory() as d:
            self._folder(d)
            rows = m.scan(d)
            caps = {g.key: g for g in rows if g.is_capture}
            self.assertEqual(len(caps["ytshot_riverbend_3"].files), 3)
            self.assertEqual(caps["ytshot_riverbend_3"].size, 46)
            self.assertEqual(caps["ytshot_riverbend_3"].orphan, "")
            self.assertEqual(caps["ytshot_old_map_1"].orphan, "Layout with no image")
            self.assertEqual(caps["ytshot_lonely_2"].orphan, "Rough preview with no clean shot")
            self.assertEqual(caps["ytshot_nolayout_4"].orphan, "")    # layout files are optional (mod 0.3.0)
            s = m.summary(rows)
            self.assertEqual(s["All"][0], 11)                   # the .tmp file is ignored
            self.assertEqual(s[m.OTHER], (1, 3))
            self.assertEqual(len(m.cleanup_files(rows, "rough")), 2)
            self.assertEqual(len(m.cleanup_files(rows, "orphans")), 2)
            self.assertIn("YouTube shot", m.describe(caps["ytshot_riverbend_3"].files))

    def test_pickers_hide_drafts_and_incomplete_captures(self):
        with tempfile.TemporaryDirectory() as d:
            self._folder(d)
            names = {e.name for e in files.list_images(d)}
            self.assertIn("YTShot_Riverbend_3.png", names)       # complete capture
            self.assertIn("YTShot_NoLayout_4.png", names)        # complete without a layout (mod 0.3.0)
            shown = {n for n in names if not files.is_export_name(n)}
            self.assertNotIn("YTShot_Riverbend_3_preview.jpg", shown)
            self.assertNotIn("YouTube_Riverbend.png", shown)

    def test_backup_skips_renames_and_marks(self):
        from modshot.core import manage as m
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as b:
            self._folder(d)
            (Path(b) / "Thumbnail_Zwolle.jpg").write_bytes(b"different size")   # name clash
            rows = m.scan(d, b)
            every = [f for g in rows for f in g.files]
            res = m.backup(every, b)
            self.assertEqual(res["copied"], len(every))
            self.assertIn("Thumbnail_Zwolle_2.jpg", res["renamed"])
            again = m.backup([f for g in m.scan(d, b) for f in g.files], b)
            self.assertEqual(again["copied"], 0)    # numbered copies count as backed up
            rows = m.scan(d, b)
            cap = next(g for g in rows if g.key == "ytshot_riverbend_3")
            self.assertTrue(cap.backed_up)
            self.assertTrue((Path(d) / "notes.txt").exists())   # copy never removes originals


class YouTubeTests(unittest.TestCase):
    def test_captures_with_or_without_layout_newest_first(self):
        import os
        import time
        from modshot.core import youtube
        with tempfile.TemporaryDirectory() as d:
            for n in ("YTShot_A_1.png", "YTShot_A_1.json", "YTShot_A_1_preview.jpg",
                      "YTShot_B_2.png", "YTShot_B_2.json", "YTShot_C_3.png", "YTShot_D_4.json.tmp"):
                (Path(d) / n).write_bytes(b"x")
            old = time.time() - 3600
            for n in ("YTShot_A_1.json", "YTShot_A_1.png"):
                os.utime(Path(d) / n, (old, old))
            caps = youtube.list_captures(d)
            self.assertEqual(sorted(c.key for c in caps), ["ytshot_a_1", "ytshot_b_2", "ytshot_c_3"])
            if os.name != "nt":
                self.assertEqual(caps[-1].key, "ytshot_a_1")
            a = next(c for c in caps if c.key == "ytshot_a_1")
            self.assertEqual(a.thumb.name, "YTShot_A_1_preview.jpg")
            c = next(c for c in caps if c.key == "ytshot_c_3")    # no layout file: no layers yet
            self.assertFalse(c.has_layout)
            self.assertEqual(c.layout.name, "YTShot_C_3.json")

    def test_size_labels(self):
        from modshot.core import youtube
        opts = youtube.size_options(2560, 1440)
        self.assertEqual(opts[0][1:], (2560, 1440))
        self.assertTrue(opts[0][0].startswith("Original"))
        self.assertIn("(original)", opts[2][0])                  # 1440p
        self.assertIn("upscaled from 2560 × 1440", opts[3][0])  # 2160p
        self.assertNotIn("upscaled", opts[1][0])                # 1080p is smaller

    def test_export_naming(self):
        from modshot.core import youtube
        with tempfile.TemporaryDirectory() as d:
            p, exists = youtube.export_path(d, "Riverbend", "png")
            self.assertEqual((p.name, exists), ("YouTube_Riverbend.png", False))
            p.write_bytes(b"x")
            self.assertTrue(youtube.export_path(d, "Riverbend", "png")[1])
            self.assertEqual(youtube.next_free(d, "Riverbend", "png").name, "YouTube_Riverbend_2.png")


class V17Tests(unittest.TestCase):
    def test_images_folder_migration_and_fallback(self):
        from modshot.core import locations
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "Logos").mkdir()
            (Path(d) / "Logos" / "a.png").write_bytes(b"x")
            locations.ensure_data_dirs(d)
            self.assertTrue((Path(d) / "Images" / "a.png").exists())
            self.assertFalse((Path(d) / "Logos").exists())
            (Path(d) / "Logos").mkdir()                     # both exist: read both, Images first
            (Path(d) / "Logos" / "a.png").write_bytes(b"old")
            (Path(d) / "Logos" / "b.png").write_bytes(b"x")
            found = locations.list_shared_logos(d)
            self.assertEqual([p.name for p in found], ["a.png", "b.png"])
            self.assertEqual(found[0].parent.name, "Images")

    def test_version_compare(self):
        from modshot.core import updates
        self.assertTrue(updates.is_newer("v1.10.0", "1.9.3"))
        self.assertTrue(updates.is_newer("1.7.1", "1.7"))
        self.assertFalse(updates.is_newer("1.7.0", "1.7.0"))
        self.assertFalse(updates.is_newer("v1.6.9-beta", "1.7.0"))
        self.assertFalse(updates.is_newer("nonsense", "1.0"))
        saved = updates.GITHUB_REPO
        updates.GITHUB_REPO = ""
        try:
            self.assertFalse(updates.check(force=True)["checked"])     # off when no repo is set
        finally:
            updates.GITHUB_REPO = saved

    def test_undo_redo(self):
        from modshot.core.history import History
        h = History(limit=3)
        state = {"x": 1}
        h.reset(state)
        self.assertFalse(h.record({"x": 1}))                       # no change, nothing stored
        for v in (2, 3, 4, 5):
            h.record({"x": v})
        self.assertEqual(h.undo(), {"x": 4})
        self.assertEqual(h.undo(), {"x": 3})
        self.assertEqual(h.undo(), {"x": 2})
        self.assertIsNone(h.undo())                                # limit of 3 steps back
        self.assertEqual(h.redo(), {"x": 3})
        h.record({"x": 9})
        self.assertFalse(h.can_redo())                             # a new edit clears redo

    def test_settings_export_import(self):
        import os
        from modshot.core import locations, settings_io
        from modshot.core.settings import Settings
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            old_env = os.environ.get("APPDATA")
            try:
                os.environ["APPDATA"] = a + "/pc1"
                s1 = Settings(source_dir="C:/shots", data_dir=a + "/data1", theme="dark")
                img = Path(a) / "logo.png"
                Image.new("RGBA", (10, 10)).save(img)
                s1.add_logo(img, "Main")
                s1.save_profile("NL", {"logos": []})["dest_dir"] = a      # exists on PC 1 only
                locations.ensure_data_dirs(s1.data_dir)
                (locations.presets_dir(s1.data_dir) / "Bold.json").write_text("{}")
                (locations.logos_dir(s1.data_dir) / "ch.png").write_bytes(b"x")
                zp = Path(b) / "modshot-settings.zip"
                counts = settings_io.export_zip(s1, zp)
                self.assertEqual((counts["images"], counts["presets"], counts["shared_images"]), (1, 1, 1))

                os.environ["APPDATA"] = b + "/pc2"
                s2 = Settings(source_dir="D:/other", data_dir=b + "/data2")
                got = settings_io.import_zip(s2, zp)
                self.assertEqual(s2.source_dir, "D:/other")                # PC paths never imported
                self.assertEqual(s2.theme, "dark")
                self.assertEqual([p["name"] for p in s2.profiles], ["NL"])
                self.assertEqual(s2.profiles[0]["dest_dir"], a)             # folder exists here too
                self.assertTrue((Settings.logos_dir() / s2.logos[0]["file"]).exists())
                self.assertEqual(got["presets"], 1)
                again = settings_io.import_zip(s2, zp)
                self.assertEqual(again["skipped"], 2)                       # shared files not overwritten
                self.assertEqual(len(s2.logos), 1)                          # same image, not duplicated
            finally:
                if old_env is None:
                    os.environ.pop("APPDATA", None)
                else:
                    os.environ["APPDATA"] = old_env


# ---- 1.7.1: shared spec alignment ------------------------------------------
def test_locations_too_new_is_left_alone(tmp_path):
    from modshot.core import locations
    p = tmp_path / "locations.json"
    p.write_text(json.dumps({"format_version": 2, "screenshots_dir": "X", "new_field": 1}))
    before = p.read_text()
    assert locations.locations_status(p) == ("too_new", None)
    assert locations.read_locations(p) is None
    with pytest.raises(locations.LocationsTooNew):
        locations.write_locations(screenshots_dir="Y", path=p)
    assert p.read_text() == before
    assert locations.locations_status(tmp_path / "nope.json") == ("missing", None)
    (tmp_path / "bad.json").write_text("{oops")
    assert locations.locations_status(tmp_path / "bad.json")[0] == "broken"


def test_layout_save_refuses_newer_file(tmp_path):
    from modshot.core import layout
    p = tmp_path / "Newer.json"
    p.write_text(json.dumps({"format_version": 2, "preset": "Newer"}))
    before = p.read_text()
    with pytest.raises(layout.LayoutError):
        layout.save(p, {"format_version": 1})
    assert p.read_text() == before
    presets = tmp_path / "data" / "Presets"
    presets.mkdir(parents=True)
    (presets / "Newer.json").write_text(before)
    (presets / "Ok.json").write_text(json.dumps({"format_version": 1, "preset": "Ok"}))
    hidden: list = []
    names = [n for n, _ in layout.list_presets(tmp_path / "data", too_new=hidden)]
    assert names == ["Ok"] and hidden == ["Newer"]


def test_timestamp_zone_matches_spec():
    from modshot.core.layout import TIMESTAMP_ZONE
    assert TIMESTAMP_ZONE == (0.12, 0.12)


def test_import_refuses_newer_settings(tmp_path):
    import zipfile
    from modshot.core import settings_io
    from modshot.core.settings import Settings
    z = tmp_path / "s.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr(settings_io.MANIFEST, json.dumps({"format_version": 2, "settings": {}}))
    with pytest.raises(ValueError):
        settings_io.import_zip(Settings(), z)


# ---- 1.8.0: Send to YouTube ------------------------------------------------
def test_make_capture_numbers_and_layout(tmp_path):
    from PIL import Image
    from modshot.core import layout, youtube
    shots = tmp_path / "shots"
    shots.mkdir()
    nums = tmp_path / "capture_numbers.json"
    nums.write_text(json.dumps({"format_version": 1, "maps": {"riverbend": 5, "Other": 2}, "keep": True}))
    (shots / "YTShot_Riverbend_3.png").write_bytes(b"x")
    src = shots / "23-September-23-14-43-00.jpg"
    Image.new("RGB", (320, 180), "green").save(src)
    png = youtube.make_capture(src, shots, "Riverbend", numbers=nums)
    assert png.name == "YTShot_Riverbend_6.png"
    doc = layout.load(png.with_suffix(".json"))
    assert doc["map_name"] == "Riverbend" and doc["image"] == {"file": png.name, "width": 320, "height": 180}
    assert doc["layers"][0]["follow_name"] is True
    data = json.loads(nums.read_text())
    assert data["maps"]["Riverbend"] == 6 and data["maps"]["Other"] == 2 and data["keep"] is True
    caps = youtube.list_captures(shots)
    assert any(c.image == png for c in caps)
    # numbers are never reused, even after the files are gone
    png.unlink(); png.with_suffix(".json").unlink()
    assert youtube.make_capture(src, shots, "Riverbend", numbers=nums).name == "YTShot_Riverbend_7.png"
    # no name -> Untitled; a newer numbers file is read but left alone
    nums.write_text(json.dumps({"format_version": 9, "maps": {"Untitled": 4}}))
    before = nums.read_text()
    assert youtube.make_capture(src, shots, "", numbers=nums).name == "YTShot_Untitled_5.png"
    assert nums.read_text() == before


def test_guess_map_name():
    from modshot.core.youtube import guess_map_name
    assert guess_map_name("Thumbnail_Lake Town_2.jpg") == "Lake Town"
    assert guess_map_name("YTShot_Riverbend_3.png") == "Riverbend"
    assert guess_map_name("23-September-23-14-43-00.png") == ""


# ---- 1.8.2: the game's .cid files -------------------------------------------
def test_cid_files_group_with_their_picture(tmp_path):
    from modshot.core import manage
    (tmp_path / "02-December-22-49-53-01.png").write_bytes(b"x")
    (tmp_path / "02-December-22-49-53-01.png.cid").write_bytes(b"0" * 32)
    (tmp_path / "02-December-22-52-53-02.png.cid").write_bytes(b"0" * 32)   # picture gone
    rows = {g.key: g for g in manage.scan(tmp_path)}
    owner = next(g for g in rows.values() if len(g.files) == 2)
    assert owner.main.name.endswith(".png") and not owner.is_capture and owner.type == manage.ORIGINAL
    lone = [g for g in rows.values() if g.orphan == "Game ID file with no picture"]
    assert len(lone) == 1
    assert [f.name for f in manage.cleanup_files(list(rows.values()), "orphans")] == ["02-December-22-52-53-02.png.cid"]



# ---- 1.9.0: mod 0.3.0 ----------------------------------------------------------
def test_final_images_and_blank_layouts(tmp_path):
    from PIL import Image
    from modshot.core import files, manage, youtube
    Image.new("RGB", (640, 360)).save(tmp_path / "YTShot_Fernie_3.png")
    (tmp_path / "YTShot_Fernie_3_final.png").write_bytes(b"x")
    assert manage.classify("YTShot_Fernie_3_final.png") == manage.YT_EXPORT
    assert manage.group_key("YTShot_Fernie_3_final.png") == "ytshot_fernie_3"
    assert files.is_export_name("YTShot_Fernie_3_final.png")
    rows = manage.scan(tmp_path)
    assert len(rows) == 1 and rows[0].main.name == "YTShot_Fernie_3.png" and rows[0].orphan == ""
    caps = youtube.list_captures(tmp_path)
    assert [c.image.name for c in caps] == ["YTShot_Fernie_3.png"]       # _final is never a shot
    doc = youtube.blank_layout(caps[0].image)
    assert doc["layers"] == [] and doc["map_name"] == "Fernie" and doc["image"]["width"] == 640
    # numbers count _final files and the mod's old {"numbers": …} record
    (tmp_path / "YTShot_Fernie_3.png").unlink()
    nums = tmp_path / "n.json"
    assert youtube.next_capture_number(tmp_path, "fernie", nums) == 4
    nums.write_text(json.dumps({"numbers": {"fernie": 9}}))
    assert youtube.next_capture_number(tmp_path, "Fernie", nums) == 10
