#!/usr/bin/env python3
"""file-only version bumper for mimic (defaults to minor bump, no git mutations)."""

import argparse
import pathlib
import re
import sys

SEMVER_RE = re.compile(r"^([0-9]+)\.([0-9]+)\.([0-9]+)$")
MIMIC_NAME_RE = re.compile(
    r'(?m)^(\s*val\s+mimicVersionName\s*=\s*")([0-9]+\.[0-9]+\.[0-9]+)(")'
)
GRADLE_REL = pathlib.Path("app/build.gradle.kts")
MAJOR_WEIGHT = 10_000
MINOR_WEIGHT = 100
ABI_HEADROOM = 10_000
MAX_MAJOR = 20
MAX_PART = 99


def parse_semver(version: str) -> tuple[int, int, int]:
    """parse X.Y.Z into integer parts and enforce build.gradle.kts range rules."""
    m = SEMVER_RE.match(version)
    if not m:
        raise ValueError(f"invalid version {version!r}; expected X.Y.Z")
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if major > MAX_MAJOR or minor > MAX_PART or patch > MAX_PART:
        raise ValueError(
            f"version {version!r} exceeds Android versionCode range (<= {MAX_MAJOR}.{MAX_PART}.{MAX_PART})"
        )
    return major, minor, patch


def derive_version_code(version: str) -> int:
    """mirror mimicVersionCode derivation in app/build.gradle.kts."""
    major, minor, patch = parse_semver(version)
    return (major * MAJOR_WEIGHT + minor * MINOR_WEIGHT + patch) * ABI_HEADROOM


def compute_next_version(current: str, level: str, explicit: str | None) -> str:
    """compute target X.Y.Z version from current version, level (minor default), or explicit."""
    if explicit:
        clean = explicit.lstrip("v")
        parse_semver(clean)
        return clean
    major, minor, patch = parse_semver(current)
    if level == "major":
        target = f"{major + 1}.0.0"
    elif level == "minor":
        target = f"{major}.{minor + 1}.0"
    elif level == "patch":
        target = f"{major}.{minor}.{patch + 1}"
    else:
        raise ValueError(f"unknown level {level!r}; expected patch, minor, or major")
    parse_semver(target)
    return target


def bump_mimic_gradle(
    root: pathlib.Path, level: str, explicit: str | None, build: int | None
) -> tuple[str, str, str]:
    """update val mimicVersionName in app/build.gradle.kts and report derived versionCode."""
    if build is not None:
        raise ValueError(
            "versionCode is derived from mimicVersionName in app/build.gradle.kts; "
            "BUILD override is not used"
        )
    path = root / GRADLE_REL
    if not path.is_file():
        raise ValueError(f"missing {path}")
    text = path.read_text(encoding="utf-8")
    m = MIMIC_NAME_RE.search(text)
    if not m:
        raise ValueError(f"no val mimicVersionName = \"X.Y.Z\" found in {path}")
    old_name = m.group(2)
    new_name = compute_next_version(old_name, level, explicit)
    old_code = derive_version_code(old_name)
    new_code = derive_version_code(new_name)
    updated = MIMIC_NAME_RE.sub(rf"\g<1>{new_name}\g<3>", text, count=1)
    path.write_text(updated, encoding="utf-8")
    return f"{old_name} ({old_code})", f"{new_name} ({new_code})", new_name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="bump mimic version in app/build.gradle.kts (file-only, no git mutations)."
    )
    parser.add_argument("--root", type=pathlib.Path, default=pathlib.Path.cwd())
    parser.add_argument("--level", choices=("patch", "minor", "major"), default="minor")
    parser.add_argument("--version", default=None, help="explicit target version X.Y.Z")
    parser.add_argument("--build", type=int, default=None, help="rejected: versionCode is derived")
    args = parser.parse_args(argv)

    try:
        old_v, new_v, tag_ver = bump_mimic_gradle(
            args.root.resolve(), args.level, args.version, args.build
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"bumped version: {old_v} -> {new_v}")
    print("next steps (after reviewing git diff and running make precommit):")
    print(
        f'  git commit -am "release v{tag_ver}" && git tag v{tag_ver} '
        f"&& git push && git push origin v{tag_ver}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
