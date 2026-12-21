## install

- **Obtainium**: add `https://github.com/khimaros/mimic` in Obtainium (auto-tracks persistently signed universal `.apk` releases).
- **manual**: download the `.apk` below, verify checksums, and install on Android (or via `adb install`):

```sh
sha256sum -c SHA256SUMS --ignore-missing
adb install -r mimic-*.apk
```

## quick start

1. open **mimic** on Android, enable the accessibility service in system settings, and turn on the surfaces you want (`intents`, `local http`, `mcp`).
2. tap **start pairing** in the app, then bootstrap the CLI and pair (from a host over ADB, run `adb forward tcp:8473 tcp:8473` first):

```sh
curl -s http://127.0.0.1:8473/cli/mimic -o mimic && chmod +x mimic
./mimic pair <code>
./mimic status
./mimic dump --filter interactive,visible --format compact
```
