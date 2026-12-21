# <img src="docs/media/icon.svg" alt="" width="40"> mimic

an Android accessibility service that exposes screen reading and UI interaction to local automation over intents, HTTP, and MCP.

![mimic 3-up dark OLED Android screens](docs/media/hero.png)

status: active | tags: android, ai, cli

driving an Android device from a script or agent usually means slow screenshots, brittle coordinates, or root access. mimic reads the live accessibility tree on-device, filters it down to named actionable elements, and drives taps, typing, scrolling, and app launches over three independently toggleable, token-gated surfaces.

## features

- **on-device tree filtering and naming**: dump the active window as JSON or compact tab-separated rows, combine `interactive`, `visible`, and `text` filters or regex queries on-device, and inherit labels from child `TextView`s so clickable rows stay named.
- **stateless UI interaction**: tap, long-press, swipe, click by text or resource-id, set text, scroll until a node appears, wait for elements, list and launch apps, or capture a fallback screenshot.
- **three independent surfaces**: reach the same command core over Android broadcast intents (`am` / `termux-am` / `adb`), a local HTTP REST API (`/v1/<cmd>`), or a built-in streamable HTTP MCP server (`/mcp`).
- **per-client tokens and fine-grained prompts**: pair clients with one-time 6-digit codes, revoke individual tokens from the app, and optionally prompt per `(client, action class, app)` with remember scopes.
- **self-contained POSIX CLI and agent skill**: bootstrap the zero-dependency `mimic` shell CLI and [SKILL.md](SKILL.md) directly from the running HTTP surface (`curl .../cli/mimic`, `mimic update`).

## quick start

install the signed universal `.apk` on Android 8.0+ (API 26+) via **Obtainium** (`https://github.com/khimaros/mimic`) or from [GitHub Releases](https://github.com/khimaros/mimic/releases):

```sh
sha256sum -c SHA256SUMS --ignore-missing
adb install -r mimic-*.apk
```

open **mimic**, enable the accessibility service in system settings, turn on **local http** (plus **mcp** or **intents** as needed) on the **surfaces** tab, and tap **start pairing** on **clients**. then bootstrap the CLI and run your first screen dump (from a host over ADB, run `adb forward tcp:8473 tcp:8473` first):

```sh
curl -s http://127.0.0.1:8473/cli/mimic -o mimic && chmod +x mimic
./mimic pair <code>
./mimic status
./mimic --pretty dump --filter interactive,visible --format compact
```

for MCP clients, tap **reveal legacy token** and point your client at `http://127.0.0.1:8473/mcp` with header `x-mimic-token: <token>`.

## usage

```sh
mimic dump --filter interactive,visible --format compact  # on-screen element table
mimic find login --by text                                # match nodes by text, id, or class
mimic click --id com.app:id/submit                        # click a resolved node
mimic text "hello" --id com.app:id/search                 # set text (omit target for focused field)
mimic scroll down "battery"                               # scroll until a node is visible
mimic wait Login --by text                                # block until a node appears
mimic packages settings --fuzzy                           # fuzzy-search launchable apps
mimic launch com.android.settings --wait                  # launch and wait for foreground
mimic tap 540 1200                                        # coordinate tap (also swipe, back, home)
mimic screenshot                                          # fallback PNG capture
```

every command prints a JSON envelope (`{"ok":...,"data":...}`) and exits nonzero on error. prefix `--pretty` (requires `jq`) to unwrap and format output for a terminal. see [SKILL.md](SKILL.md) for the full CLI and MCP reference.

## architecture

```text
CLI / curl / MCP / am  ->  token + permission gate  ->  MimicService (AccessibilityService)  ->  JSON / compact tree
                             (loopback 127.0.0.1:8473     (on-device filter, query, interact,
                              or exported broadcast)       scroll, launch, screenshot)
```

two independent gates protect the device: Android's system accessibility toggle and per-client secret tokens stored in app-private storage. token minting (one-time pairing code or legacy reveal) and revocation are GUI-only, every surface has its own toggle alongside a global kill switch, and the HTTP/MCP server binds `127.0.0.1` by default (LAN or `0.0.0.0` binds are opt-in and flagged in the UI). turning on **enable fine-grained permissions** adds per-`(token, action class, target app)` approval overlays over the foreground app.

caveats: Android rate-limits accessibility screenshots to roughly one per second, background-activity-launch restrictions can block `launch` on locked screens, and `am` broadcast results from non-shell UIDs require the HTTP surface or ADB. see [DESIGN.md](DESIGN.md) for the full HTTP, MCP, and intent protocol specification.

## development

toolchains are pinned in [mise.toml](mise.toml) (the Android SDK is provided via `ANDROID_HOME` or `local.properties`):

```sh
mise install
make                      # assemble debug APK
make lint                 # Android lint checks
make test                 # workflow, brand, and media checks
make test-e2e             # Python e2e suite over ADB (skips without device)
make precommit            # full pre-commit gate
make media                # regenerate docs/media/hero.png
make release              # assemble release APK (env-gated signing)
make clean-intermediates  # remove intermediates, keep final APKs
```

see [REQUIREMENTS.md](REQUIREMENTS.md), [DESIGN.md](DESIGN.md), [ROADMAP.md](ROADMAP.md), [CONTRIBUTING.md](CONTRIBUTING.md), [SKILL.md](SKILL.md), and [LICENSE](LICENSE).
