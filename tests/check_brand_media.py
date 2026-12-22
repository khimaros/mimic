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
COLORS_LIGHT_XML = ROOT / "app/src/main/res/values/colors.xml"
COLORS_DARK_XML = ROOT / "app/src/main/res/values-night/colors.xml"
COLORS_V31_XML = ROOT / "app/src/main/res/values-v31/colors.xml"
COLORS_NIGHT_V31_XML = ROOT / "app/src/main/res/values-night-v31/colors.xml"
THEMES_LIGHT_XML = ROOT / "app/src/main/res/values/themes.xml"
THEMES_DARK_XML = ROOT / "app/src/main/res/values-night/themes.xml"
PALETTE_KT = ROOT / "app/src/main/kotlin/com/khimaros/mimic/Palette.kt"
MAIN_ACTIVITY_KT = ROOT / "app/src/main/kotlin/com/khimaros/mimic/MainActivity.kt"
MIMIC_SERVICE_KT = ROOT / "app/src/main/kotlin/com/khimaros/mimic/MimicService.kt"
RES_DIR = ROOT / "app/src/main/res"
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

        fg = FG_XML.read_text(encoding="utf-8")
        ET.fromstring(fg)
        self.assertIn('android:viewportWidth="108"', fg)
        self.assertIn('android:viewportHeight="108"', fg)
        # 48x48 color master scaled to 1/phi (61.8%) of 108dp -> scale=1.3905, translate=20.628.
        self.assertIn('android:scaleX="1.3905"', fg)
        self.assertIn('android:scaleY="1.3905"', fg)
        self.assertIn('android:translateX="20.628"', fg)
        self.assertIn('android:translateY="20.628"', fg)

        mono = MONO_XML.read_text(encoding="utf-8")
        mono_root = ET.fromstring(mono)
        self.assertIn('android:viewportWidth="108"', mono)
        self.assertIn('android:viewportHeight="108"', mono)
        # 48x48 monochrome master at 1:1 centered at (54, 54) -> ~61% of visible 72dp circle.
        self.assertIn('android:translateX="30"', mono)
        self.assertIn('android:translateY="30"', mono)
        self.assertNotIn("android:scaleX", mono)
        self.assertNotIn("android:scaleY", mono)
        android_ns = "{http://schemas.android.com/apk/res/android}"
        paths = mono_root.findall(".//path")
        self.assertTrue(paths, "ic_launcher_monochrome.xml must define vector paths")
        for p in paths:
            self.assertEqual(
                p.get(f"{android_ns}strokeWidth"),
                "1.2",
                "monochrome paths must use uniform 1.2dp arcticons strokeWidth",
            )

    def test_android_brand_tokens_and_material_you_dynamic_colors(self):
        # API < 31 dark OLED fallback keeps #09090b / #121215 / #232329 / #4caf50.
        self.assertTrue(COLORS_DARK_XML.is_file(), "values-night/colors.xml missing")
        dark_colors = COLORS_DARK_XML.read_text(encoding="utf-8").lower()
        for name, value in (
            ("bg", "#09090b"),
            ("surface", "#121215"),
            ("border", "#232329"),
            ("accent", "#4caf50"),
            ("icon_bg", "#09090b"),
        ):
            self.assertRegex(
                dark_colors,
                rf'<color\s+name="{name}"\s*>{value}</color>',
                f"values-night/colors.xml missing {name}={value}",
            )

        # API < 31 light fallback exists with readable light canvas.
        light_colors = COLORS_LIGHT_XML.read_text(encoding="utf-8").lower()
        self.assertRegex(light_colors, r'<color\s+name="bg"\s*>#f2f2f5</color>')

        # API 31+ light + dark dynamic Material You tokens use built-in platform resources
        # and must not leak hardcoded green (#4caf50 / #4ade80) onto UI accents.
        for path, expected_accent in (
            (COLORS_V31_XML, "@android:color/system_accent1_600"),
            (COLORS_NIGHT_V31_XML, "@android:color/system_accent1_200"),
        ):
            self.assertTrue(path.is_file(), f"{path.relative_to(ROOT)} missing")
            text = path.read_text(encoding="utf-8").lower()
            ET.fromstring(text)
            self.assertIn(expected_accent, text)
            self.assertIn("@android:color/system_neutral1_", text)
            self.assertNotIn("#4caf50", text, f"{path.name} must not hardcode green accent")
            self.assertNotIn("#4ade80", text, f"{path.name} must not hardcode green status")

        night_v31 = COLORS_NIGHT_V31_XML.read_text(encoding="utf-8").lower()
        self.assertRegex(night_v31, r'<color\s+name="bg"\s*>#09090b</color>')

        # both light and dark themes disable decorative window animations.
        for theme_path in (THEMES_LIGHT_XML, THEMES_DARK_XML):
            self.assertTrue(theme_path.is_file(), f"{theme_path.relative_to(ROOT)} missing")
            self.assertIn("windowAnimationStyle", theme_path.read_text(encoding="utf-8"))

        # runtime Palette helper resolves platform Material You colors on API 31+
        # and styles both MainActivity and MimicService permission overlays.
        self.assertTrue(PALETTE_KT.is_file(), "Palette.kt missing")
        palette_src = PALETTE_KT.read_text(encoding="utf-8")
        self.assertIn("Build.VERSION_CODES.S", palette_src)
        self.assertIn("android.R.color.system_accent1_", palette_src)
        self.assertIn("android.R.color.system_neutral1_", palette_src)
        self.assertIn("Palette.", MAIN_ACTIVITY_KT.read_text(encoding="utf-8"))
        self.assertIn("Palette.", MIMIC_SERVICE_KT.read_text(encoding="utf-8"))

        # UI drawables and layouts must not hardcode green accent hex codes.
        for xml_path in (*((RES_DIR / "drawable").glob("bg_*.xml")), *((RES_DIR / "layout").glob("*.xml"))):
            body = xml_path.read_text(encoding="utf-8").lower()
            self.assertNotIn("#4caf50", body, f"{xml_path.name} hardcodes green")
            self.assertNotIn("#4ade80", body, f"{xml_path.name} hardcodes green")

    def test_hero_media_and_makefile_target(self):
        mk = MAKEFILE.read_text(encoding="utf-8")
        self.assertRegex(mk, r"(?m)^media:")

        script = (ROOT / "scripts/render_media.py").read_text(encoding="utf-8")
        self.assertIn("screencap", script, "render_media.py must capture real Android screenshots")
        self.assertIn("MONOCHROMATIC", script, "render_media.py must apply MONOCHROMATIC Material You preset")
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
