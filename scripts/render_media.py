#!/usr/bin/env python3
"""capture real mimic Android screens via adb screencap and compose docs/media/hero.png."""

import argparse
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
APK = ROOT / "app/build/outputs/apk/debug/app-debug.apk"
ICON_SVG = ROOT / "docs/media/icon.svg"
HERO_PNG = ROOT / "docs/media/hero.png"

PKG = "com.khimaros.mimic"
ACTIVITY = f"{PKG}/{PKG}.MainActivity"
SERVICE = f"{PKG}/{PKG}.MimicService"
DEVICE_PORT = 8473
DEFAULT_ADB_PORT = 5054
DEFAULT_SERIAL = "emulator-5576"
DEFAULT_AVD = "mimic_e2e"
DEFAULT_HOST_PORT = 18473
BOOT_TIMEOUT_S = 180
WIDTH = 1280
HEIGHT = 800
BROWSER_CANDIDATES = ("google-chrome", "chromium", "chromium-browser")
CODE_RE = re.compile(r"\b(\d{6})\b")

COMPOSE_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
html, body {
  width: 1280px;
  height: 800px;
  overflow: hidden;
  background: #09090b;
  color: #ececee;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  -webkit-font-smoothing: antialiased;
}
.canvas {
  width: 1280px;
  height: 800px;
  display: flex;
  flex-direction: column;
  padding: 20px 42px 18px;
  gap: 14px;
}
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.brand {
  display: flex;
  align-items: center;
  gap: 12px;
}
.brand svg { width: 28px; height: 28px; display: block; }
.brand-name { font-size: 19px; font-weight: 700; letter-spacing: -0.01em; }
.brand-sep { color: #3f3f48; }
.brand-sub { font-size: 13px; color: #8b8b92; }
.grid {
  flex: 1;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 28px;
  min-height: 0;
  align-items: center;
}
.col {
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  min-height: 0;
}
.bezel {
  height: 648px;
  background: #09090b;
  border: 1px solid #232329;
  border-radius: 22px;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.bezel img {
  height: 100%;
  width: auto;
  display: block;
}
.caption {
  font-size: 12px;
  color: #8b8b92;
  font-family: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace;
}
"""


def find_sdk() -> pathlib.Path:
    """resolve Android SDK root from env or mise without hardcoding user paths."""
    for var in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        val = os.environ.get(var)
        if val and pathlib.Path(val).is_dir():
            return pathlib.Path(val)
    mise = shutil.which("mise")
    if mise:
        res = subprocess.run([mise, "where", "android-sdk"], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip():
            cand = pathlib.Path(res.stdout.strip())
            if cand.is_dir():
                return cand
    raise RuntimeError("android sdk not found; set ANDROID_HOME or install android-sdk via mise")


class AdbDevice:
    """scoped adb runner bound to one server port and device serial."""

    def __init__(self, adb_bin: pathlib.Path, port: int, serial: str):
        self.adb_bin = str(adb_bin)
        self.port = port
        self.serial = serial
        self.env = {**os.environ, "ADB_LIBUSB": "1"}

    def run(self, *args: str, check: bool = False) -> subprocess.CompletedProcess:
        return subprocess.run(
            [self.adb_bin, "-P", str(self.port), "-s", self.serial, *args],
            capture_output=True,
            text=True,
            env=self.env,
            check=check,
        )

    def server_run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [self.adb_bin, "-P", str(self.port), *args],
            capture_output=True,
            text=True,
            env=self.env,
        )

    def shell(self, *parts: str) -> str:
        return self.run("shell", " ".join(shlex.quote(p) for p in parts)).stdout

    def avd_name(self) -> str:
        res = self.run("emu", "avd", "name")
        if res.returncode != 0:
            return ""
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip() and ln.strip() != "OK"]
        return lines[0] if lines else ""

    def screencap(self, out_path: pathlib.Path) -> None:
        res = subprocess.run(
            [self.adb_bin, "-P", str(self.port), "-s", self.serial, "exec-out", "screencap", "-p"],
            capture_output=True,
            env=self.env,
            check=True,
        )
        if res.stdout[:8] != b"\x89PNG\r\n\x1a\n":
            raise RuntimeError(f"screencap did not return valid PNG ({len(res.stdout)} bytes)")
        out_path.write_bytes(res.stdout)


def ensure_emulator(
    dev: AdbDevice, sdk: pathlib.Path, avd: str
) -> subprocess.Popen | None:
    """ensure the expected AVD is booted on dev.serial; return spawned process if booted here."""
    dev.server_run("--one-device", "MIMIC_EMULATOR_ONLY", "start-server")
    existing = dev.avd_name()
    if existing and existing != avd:
        raise RuntimeError(f"{dev.serial} runs AVD {existing!r}, expected {avd!r}; refusing to touch")
    proc: subprocess.Popen | None = None
    if not existing:
        if not dev.serial.startswith("emulator-"):
            raise RuntimeError(f"device {dev.serial} is not attached and is not an emulator")
        console_port = dev.serial.split("-", 1)[1]
        emu_bin = sdk / "emulator/emulator"
        if not emu_bin.is_file():
            raise RuntimeError(f"emulator binary missing at {emu_bin}")
        proc = subprocess.Popen(
            [
                str(emu_bin),
                "-avd", avd,
                "-port", console_port,
                "-no-window",
                "-no-audio",
                "-no-boot-anim",
                "-gpu", "swiftshader_indirect",
                "-no-snapshot-save",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, "ANDROID_HOME": str(sdk), "ANDROID_SDK_ROOT": str(sdk)},
        )

    deadline = time.monotonic() + BOOT_TIMEOUT_S
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"emulator exited prematurely with code {proc.returncode}")
        name = dev.avd_name()
        if name and name != avd:
            raise RuntimeError(f"port {dev.serial} answered as {name!r}, not {avd!r}")
        if name == avd and dev.shell("getprop", "sys.boot_completed").strip() == "1":
            time.sleep(2.0)
            return proc
        time.sleep(1.5)
    if proc is not None:
        proc.terminate()
    raise TimeoutError(f"emulator {avd} on {dev.serial} did not boot within {BOOT_TIMEOUT_S}s")


def ui_tree(dev: AdbDevice) -> ET.Element:
    """dump uiautomator hierarchy with retry while animations settle."""
    remote = "/sdcard/mimic_media_ui.xml"
    for _ in range(6):
        dev.shell("rm", "-f", remote)
        dev.shell("uiautomator", "dump", remote)
        xml_text = dev.shell("cat", remote).strip()
        if xml_text.startswith("<"):
            return ET.fromstring(xml_text)
        time.sleep(0.5)
    raise RuntimeError("uiautomator dump failed to produce XML")


def find_node(root: ET.Element, needle: str, button_only: bool = False) -> ET.Element | None:
    low = needle.lower()
    for node in root.iter("node"):
        if button_only and not (node.get("class") or "").endswith("Button"):
            continue
        text = (node.get("text") or "").strip().lower()
        desc = (node.get("content-desc") or "").strip().lower()
        if button_only:
            if text == low:
                return node
        elif low in f"{text} {desc}":
            return node
    return None


def tap_node(dev: AdbDevice, node: ET.Element) -> None:
    l, t, r, b = map(int, re.findall(r"\d+", node.get("bounds") or "0,0,0,0"))
    dev.shell("input", "tap", str((l + r) // 2), str((t + b) // 2))
    time.sleep(0.6)


def select_tab(dev: AdbDevice, name: str) -> None:
    node = find_node(ui_tree(dev), name, button_only=True)
    if node is None:
        raise RuntimeError(f"tab button not found: {name}")
    tap_node(dev, node)


def ensure_switch(dev: AdbDevice, label: str, desired: bool) -> None:
    node = find_node(ui_tree(dev), label)
    if node is None:
        raise RuntimeError(f"switch not found: {label}")
    if (node.get("checked") == "true") != desired:
        tap_node(dev, node)


def set_demo_status_bar(dev: AdbDevice, enabled: bool) -> None:
    """freeze status bar clock and battery for deterministic screenshots."""
    if not enabled:
        dev.shell("am", "broadcast", "-a", "com.android.systemui.demo", "-e", "command", "exit")
        return
    dev.shell("settings", "put", "global", "sysui_demo_allowed", "1")
    for args in (
        ("enter",),
        ("clock", "-e", "hhmm", "1200"),
        ("battery", "-e", "level", "100", "-e", "plugged", "false"),
        ("network", "-e", "wifi", "show", "-e", "level", "4", "-e", "mobile", "hide"),
        ("notifications", "-e", "visible", "false"),
    ):
        dev.shell("am", "broadcast", "-a", "com.android.systemui.demo", "-e", "command", *args)


def post_json(host_port: int, path: str, token: str, body: dict, timeout: float = 15.0) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"http://127.0.0.1:{host_port}{path}",
        data=json.dumps(body).encode("utf-8"),
        method="POST",
    )
    req.add_header("content-type", "application/json")
    if token:
        req.add_header("x-mimic-token", token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        return err.code, json.loads(err.read().decode("utf-8"))


def setup_forward(dev: AdbDevice, host_port: int) -> None:
    """forward host_port -> 8473 and prove it landed on dev.serial."""
    dev.run("forward", f"tcp:{host_port}", f"tcp:{DEVICE_PORT}", check=True)
    listed = dev.server_run("forward", "--list").stdout.splitlines()
    expected = f"{dev.serial} tcp:{host_port}"
    if not any(line.startswith(expected) for line in listed):
        raise RuntimeError(f"adb forward tcp:{host_port} did not bind to {dev.serial}")


def capture_live_frames(dev: AdbDevice, frames_dir: pathlib.Path, host_port: int) -> list[pathlib.Path]:
    """install mimic on emulator and capture General, Surfaces, and Permission Prompt screens."""
    if not APK.is_file():
        raise FileNotFoundError(f"debug apk missing ({APK}); run `make build` first")

    dev.shell("input", "keyevent", "KEYCODE_WAKEUP")
    dev.shell("wm", "dismiss-keyguard")
    dev.shell("cmd", "uimode", "night", "yes")
    monochrome = json.dumps({
        "android.theme.customization.theme_style": "MONOCHROMATIC",
        "android.theme.customization.color_source": "preset",
        "android.theme.customization.system_palette": "000000",
        "android.theme.customization.accent_color": "000000",
        "android.theme.customization.color_both": "1",
        "_applied_timestamp": int(time.time() * 1000),
    })
    dev.shell("settings", "put", "secure", "theme_customization_overlay_packages", monochrome)
    set_demo_status_bar(dev, True)
    time.sleep(1.5)

    dev.run("install", "-r", "-g", str(APK), check=True)
    dev.shell("appops", "set", PKG, "SYSTEM_ALERT_WINDOW", "allow")
    current = dev.shell("settings", "get", "secure", "enabled_accessibility_services").strip()
    if SERVICE not in current:
        merged = SERVICE if current in ("", "null") else f"{current}:{SERVICE}"
        dev.shell("settings", "put", "secure", "enabled_accessibility_services", merged)
    dev.shell("settings", "put", "secure", "accessibility_enabled", "1")
    time.sleep(1.5)

    dev.shell("am", "start", "-n", ACTIVITY)
    time.sleep(1.5)

    try:
        # configure general state cleanly and turn on all surfaces.
        select_tab(dev, "general")
        ensure_switch(dev, "require authentication", True)
        ensure_switch(dev, "fine-grained permissions", True)
        ensure_switch(dev, "restart surfaces on boot", False)
        ensure_switch(dev, "enable mimic", True)
        select_tab(dev, "surfaces")
        ensure_switch(dev, "intents", True)
        ensure_switch(dev, "local http", True)
        ensure_switch(dev, "mcp server", True)
        time.sleep(0.8)

        # pair an ephemeral demo client and wait for MimicService to finish binding
        # after reinstall so status and overlays are live before any capture.
        setup_forward(dev, host_port)
        select_tab(dev, "clients")
        revoke_all = find_node(ui_tree(dev), "revoke all")
        if revoke_all is not None:
            tap_node(dev, revoke_all)
        pair_btn = find_node(ui_tree(dev), "start pairing")
        if pair_btn is None:
            raise RuntimeError("start pairing button not found")
        tap_node(dev, pair_btn)
        creds = find_node(ui_tree(dev), "pairing code")
        match = CODE_RE.search((creds.get("text") if creds is not None else "") or "")
        if not match:
            raise RuntimeError("pairing code did not appear in UI")
        status, body = post_json(host_port, "/pair", "", {"code": match.group(1), "label": "demo-agent"})
        if status != 200 or not body.get("ok"):
            raise RuntimeError(f"pairing failed: {status} {body}")
        token = body["data"]["token"]
        # let the 1s pairing countdown clear the redeemed code before capture.
        time.sleep(1.4)

        bound = False
        for _ in range(20):
            st, st_body = post_json(host_port, "/v1/status", token, {})
            if st == 200 and st_body.get("ok") and st_body["data"].get("service_enabled"):
                bound = True
                break
            time.sleep(1.0)
        if not bound:
            raise RuntimeError(f"MimicService did not bind in time: {st} {st_body}")

        # refresh MainActivity so onResume updates accessibility + overlay status lines.
        dev.shell("input", "keyevent", "KEYCODE_HOME")
        time.sleep(0.4)
        dev.shell("am", "start", "-n", ACTIVITY)
        time.sleep(1.0)

        select_tab(dev, "general")
        time.sleep(0.6)
        shot_general = frames_dir / "01-general.png"
        dev.screencap(shot_general)

        select_tab(dev, "surfaces")
        time.sleep(0.6)
        shot_surfaces = frames_dir / "02-surfaces.png"
        dev.screencap(shot_surfaces)

        select_tab(dev, "clients")
        time.sleep(0.6)

        req_done = threading.Event()
        req_result: list[str] = []

        def trigger_prompt() -> None:
            try:
                s, b = post_json(host_port, "/v1/dump", token, {"filter": "interactive"}, timeout=25.0)
                req_result.append(f"{s} {b}")
            except Exception as exc:
                req_result.append(repr(exc))
            finally:
                req_done.set()

        worker = threading.Thread(target=trigger_prompt, daemon=True)
        worker.start()

        prompt_seen = False
        for _ in range(25):
            if req_done.is_set():
                raise RuntimeError(f"/v1/dump returned before prompt appeared: {req_result}")
            wins = dev.shell("dumpsys", "window", "windows")
            if any(PKG in blk and "OVERLAY" in blk for blk in wins.split("Window #")):
                prompt_seen = True
                break
            time.sleep(0.3)
        if not prompt_seen:
            raise RuntimeError("permission prompt overlay did not appear in window list")
        time.sleep(0.6)

        shot_prompt = frames_dir / "03-permissions.png"
        dev.screencap(shot_prompt)

        # wipe the ephemeral demo client token and dismiss the overlay cleanly.
        dev.shell("pm", "clear", PKG)
        req_done.wait(timeout=3.0)
        return [shot_general, shot_surfaces, shot_prompt]
    finally:
        dev.run("forward", "--remove", f"tcp:{host_port}")
        set_demo_status_bar(dev, False)


def build_compose_html(icon_markup: str, frames: list[pathlib.Path]) -> str:
    """build minimal dark #09090b frame layout embedding the 3 real Android PNG captures."""
    captions = ("01 general", "02 surfaces", "03 permissions")
    cols = "\n".join(
        f'    <div class="col"><div class="bezel"><img src="{path.as_uri()}" alt="{cap}"></div>'
        f'<div class="caption">{cap}</div></div>'
        for path, cap in zip(frames, captions)
    )
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><style>{COMPOSE_CSS}</style></head>
<body>
<div class="canvas">
  <div class="topbar">
    <div class="brand">
      {icon_markup}
      <span class="brand-name">mimic</span>
      <span class="brand-sep">|</span>
      <span class="brand-sub">android accessibility automation over intents, http, and mcp</span>
    </div>
  </div>
  <div class="grid">
{cols}
  </div>
</div>
</body>
</html>
"""


def find_browser() -> str:
    for name in BROWSER_CANDIDATES:
        path = shutil.which(name)
        if path:
            return path
    raise RuntimeError(f"no headless browser found (tried {', '.join(BROWSER_CANDIDATES)})")


def compose_hero(frames: list[pathlib.Path], out_path: pathlib.Path) -> None:
    """compose 3 real Android screenshots into a 1280x800 dark #09090b PNG."""
    if not ICON_SVG.is_file():
        raise FileNotFoundError(f"missing {ICON_SVG}")
    browser = find_browser()
    html = build_compose_html(ICON_SVG.read_text(encoding="utf-8").strip(), frames)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = pathlib.Path(tmp)
        html_path = tmp_dir / "compose.html"
        html_path.write_text(html, encoding="utf-8")
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            f"--window-size={WIDTH},{HEIGHT}",
            f"--user-data-dir={tmp_dir / 'chrome-profile'}",
            f"--screenshot={out_path}",
            html_path.as_uri(),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    optipng = shutil.which("optipng")
    if optipng:
        subprocess.run(
            [optipng, "-quiet", "-o2", str(out_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="capture real mimic screenshots and compose hero.png.")
    parser.add_argument("--frames-dir", type=pathlib.Path, default=None, help="reuse pre-captured PNGs")
    args = parser.parse_args(argv)

    if args.frames_dir is not None:
        frames = [args.frames_dir / name for name in ("01-general.png", "02-surfaces.png", "03-permissions.png")]
        compose_hero(frames, HERO_PNG)
    else:
        sdk = find_sdk()
        port = int(os.environ.get("ANDROID_ADB_SERVER_PORT", str(DEFAULT_ADB_PORT)))
        serial = os.environ.get("ANDROID_SERIAL", DEFAULT_SERIAL)
        avd = os.environ.get("MIMIC_MEDIA_AVD", DEFAULT_AVD)
        host_port = int(os.environ.get("MIMIC_MEDIA_HOST_PORT", str(DEFAULT_HOST_PORT)))
        dev = AdbDevice(sdk / "platform-tools/adb", port, serial)
        proc = ensure_emulator(dev, sdk, avd)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                frames = capture_live_frames(dev, pathlib.Path(tmp), host_port)
                compose_hero(frames, HERO_PNG)
        finally:
            if proc is not None:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()

    size_kb = HERO_PNG.stat().st_size / 1024
    print(f"wrote {HERO_PNG.relative_to(ROOT)} ({WIDTH}x{HEIGHT}, {size_kb:.1f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
