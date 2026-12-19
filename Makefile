# prefer the gradle wrapper; else the mise-pinned gradle; else a system gradle.
GRADLE := $(if $(wildcard ./gradlew),./gradlew,$(if $(shell command -v mise),mise exec -- gradle,gradle))

LEVEL ?= minor
VERSION ?=
BUILD ?=

.PHONY: all build release bump install uninstall test test-e2e precommit lint check-release clean clean-intermediates wrapper

all: build

build:
	$(GRADLE) assembleDebug

# assemble the release apk. signed if MIMIC_KEYSTORE (+ MIMIC_KEYSTORE_PASS /
# MIMIC_KEY_ALIAS / MIMIC_KEY_PASS) is set, otherwise unsigned. output is under
# app/build/outputs/apk/release/.
release:
	$(GRADLE) assembleRelease

# file-only version bump (no git mutations). defaults to LEVEL=minor (patch -> 0);
# supports LEVEL=patch|minor|major or explicit VERSION=X.Y.Z. versionCode is
# derived from mimicVersionName in app/build.gradle.kts.
bump:
	python3 scripts/bump.py --level "$(LEVEL)" $(if $(VERSION),--version "$(VERSION)") $(if $(BUILD),--build "$(BUILD)")

install:
	$(GRADLE) installDebug

uninstall:
	adb uninstall com.khimaros.mimic

check-release:
	python3 tests/check_release_workflow.py

test: check-release

lint: check-release
	$(GRADLE) lintDebug

# end-to-end tests drive a real device/emulator over adb and skip when none is
# attached. they install the freshly built debug apk themselves.
test-e2e: build
	cd tests && uv run pytest -v

precommit: lint build test-e2e

clean-intermediates:
	rm -rf .gradle .kotlin app/build/intermediates app/build/tmp app/build/generated app/build/kotlin tests/.pytest_cache tests/__pycache__

clean:
	$(GRADLE) clean
	rm -rf .gradle app/build build dist .kotlin tests/.pytest_cache tests/__pycache__

# regenerate the gradle wrapper jar (needs a system/mise gradle once).
wrapper:
	gradle wrapper --gradle-version 8.10.2
