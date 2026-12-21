#!/usr/bin/env python3
"""static checks on mimic brand identity, adaptive icons, and media captures."""

import pathlib
import re
import struct
import unittest
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
ICON_COLOR = ROOT / "docs/media/icon.svg"
ICON_MONO = ROOT / "docs/media/icon-mono.svg"
HERO_PNG = ROOT / "docs/media/hero.png"
HERO_WEBP = ROOT / "docs/media/hero.webp"
COLORS_XML = ROOT / "app/src/main/res/values/colors.xml"
THEMES_XML = ROOT / "app/src/main/res/values/themes.xml"
ADAPTIVE_XML = ROOT / "app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml"
FG_XML = ROOT / "app/src/main/res/drawable/ic_launcher_foreground.xml"
BG_XML = ROOT / "app/src/main/res/drawable/ic_launcher_background.xml"
MONO_XML = ROOT / "app/src/main/res/drawable/ic_launcher_monochrome.xml"
MAKEFILE = ROOT / "Makefile"

MAX_ICON_BYTES = 10 * 1024
MAX_HERO_BYTES = 500 * 1024
EXPECTED_HERO_SIZE = (1280, 800)


def read_png_size(path: pathlib.Path) -> tuple[int, int]:
    """read width and height from a PNG IHDR chunk without external dependencies."""
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{path} is not a valid PNG")
    width, height = struct.unpack(">II", raw[16:24])
    return width, height


class BrandAndMediaTest(unittest.TestCase):
    def test_svg_icons_exist_valid_and_hygienic(self):
        for path in (ICON_COLOR, ICON_MONO):
            self.assertTrue(path.is_file(), f"missing {path}")
            raw = path.read_bytes()
            self.assertLessEqual(len(raw), MAX_ICON_BYTES, f"{path} exceeds 10 KB")
            text = raw.decode("utf-8")
            self.assertTrue(text.isascii(), f"{path} must be ASCII only")
            self.assertIn('viewBox="0 0 48 48"', text)
            self.assertNotIn("<text", text)
            self.assertNotIn("<image", text)
            self.assertNotIn("<filter", text)
            ET.fromstring(text)

        mono_text = ICON_MONO.read_text(encoding="utf-8")
        self.assertIn('fill="none"', mono_text)
        self.assertIn('stroke="currentColor"', mono_text)

    def test_android_adaptive_icon_layers_and_phi_scale(self):
        self.assertTrue(ADAPTIVE_XML.is_file())
        adaptive = ADAPTIVE_XML.read_text(encoding="utf-8")
        self.assertIn("<background", adaptive)
        self.assertIn("<foreground", adaptive)
        self.assertIn("<monochrome", adaptive)
        ET.fromstring(adaptive)

        self.assertTrue(BG_XML.is_file(), "ic_launcher_background.xml missing")
        ET.fromstring(BG_XML.read_text(encoding="utf-8"))

        for vec in (FG_XML, MONO_XML):
            text = vec.read_text(encoding="utf-8")
            ET.fromstring(text)
            self.assertIn('android:viewportWidth="108"', text)
            self.assertIn('android:viewportHeight="108"', text)
            # 48x48 master scaled to 1/phi (61.8%) -> scale=1.3905, translate=20.628.
            self.assertIn('android:scaleX="1.3905"', text)
            self.assertIn('android:scaleY="1.3905"', text)
            self.assertIn('android:translateX="20.628"', text)
            self.assertIn('android:translateY="20.628"', text)

    def test_android_brand_tokens_aligned(self):
        colors = COLORS_XML.read_text(encoding="utf-8").lower()
        for name, value in (
            ("bg", "#09090b"),
            ("surface", "#121215"),
            ("border", "#232329"),
            ("accent", "#4caf50"),
            ("icon_bg", "#09090b"),
        ):
            self.assertRegex(
                colors,
                rf'<color\s+name="{name}"\s*>{value}</color>',
                f"colors.xml missing {name}={value}",
            )
        themes = THEMES_XML.read_text(encoding="utf-8")
        self.assertIn("windowAnimationStyle", themes)

    def test_hero_media_and_makefile_target(self):
        mk = MAKEFILE.read_text(encoding="utf-8")
        self.assertRegex(mk, r"(?m)^media:")

        script = (ROOT / "scripts/render_media.py").read_text(encoding="utf-8")
        self.assertIn("screencap", script, "render_media.py must capture real Android screenshots")
        self.assertNotIn(
            "mimic dump --filter",
            script,
            "render_media.py must not splice fabricated CLI output into phone screens",
        )

        hero = HERO_PNG if HERO_PNG.is_file() else HERO_WEBP
        self.assertTrue(hero.is_file(), "missing docs/media/hero.png or docs/media/hero.webp")
        size_bytes = hero.stat().st_size
        self.assertGreater(size_bytes, 0)
        self.assertLessEqual(size_bytes, MAX_HERO_BYTES, f"{hero} exceeds 500 KB")
        if hero.suffix == ".png":
            self.assertEqual(read_png_size(hero), EXPECTED_HERO_SIZE)


if __name__ == "__main__":
    unittest.main()
