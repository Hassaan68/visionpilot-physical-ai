SHELL := /bin/bash
.PHONY: doctor setup lint test build verify demo-sim verify-sim benchmark-sim run-hardware android-build android-install test-e2e

# Auto-detect JDK (supports macOS Android Studio JBR if JAVA_HOME is unset)
DETECTED_JAVA_HOME := $(shell if [ -n "$$JAVA_HOME" ] && [ -x "$$JAVA_HOME/bin/java" ]; then echo "$$JAVA_HOME"; elif [ -x "/Applications/Android Studio.app/Contents/jbr/Contents/Home/bin/java" ]; then echo "/Applications/Android Studio.app/Contents/jbr/Contents/Home"; fi)
DETECTED_ANDROID_SDK := $(shell if [ -n "$$ANDROID_HOME" ]; then echo "$$ANDROID_HOME"; elif [ -n "$$ANDROID_SDK_ROOT" ]; then echo "$$ANDROID_SDK_ROOT"; elif [ -d "$$HOME/Library/Android/sdk" ]; then echo "$$HOME/Library/Android/sdk"; fi)

doctor:
	@bash scripts/doctor.sh

setup:
	uv sync --directory apps/backend --python 3.12
	uv sync --directory packages/mcp-server --python 3.12
	npm --prefix apps/web install

lint:
	uv run --directory apps/backend ruff check src tests
	uv run --directory apps/backend mypy src
	uv run --directory packages/mcp-server ruff check src tests
	npm --prefix apps/web run typecheck
	npm --prefix apps/web run lint

test:
	uv run --directory apps/backend pytest -v
	uv run --directory packages/mcp-server pytest -v
	uv run --directory apps/backend pytest ../../tests -v
	npm --prefix apps/web test
	@if [ -n "$(DETECTED_JAVA_HOME)" ] && [ -n "$(DETECTED_ANDROID_SDK)" ]; then \
		JAVA_HOME="$(DETECTED_JAVA_HOME)" ANDROID_HOME="$(DETECTED_ANDROID_SDK)" ./apps/android/gradlew -p apps/android testDebugUnitTest --no-daemon; \
	else \
		echo "[SKIP] Android unit tests require JDK 17/21 and Android SDK (run 'make doctor')"; \
	fi

build:
	npm --prefix apps/web run build
	@$(MAKE) android-build

verify: lint test build

demo-sim:
	uv run --directory apps/backend python ../../scripts/demo_sim.py

verify-sim:
	uv run --directory apps/backend python ../../scripts/verify_sim.py

benchmark-sim:
	uv run --directory apps/backend python ../../experiments/run_benchmark.py

run-hardware:
	@bash scripts/run_hardware.sh

android-build:
	@if [ -z "$(DETECTED_JAVA_HOME)" ] || [ -z "$(DETECTED_ANDROID_SDK)" ]; then \
		echo "ERROR: JDK 17/21 and Android SDK are required for android-build. Run 'make doctor' for setup instructions."; \
		exit 1; \
	fi
	JAVA_HOME="$(DETECTED_JAVA_HOME)" ANDROID_HOME="$(DETECTED_ANDROID_SDK)" ./apps/android/gradlew -p apps/android testDebugUnitTest assembleDebug --no-daemon

android-install: android-build
	@if ! command -v adb >/dev/null 2>&1; then \
		echo "ERROR: adb not found in PATH. Add Android SDK platform-tools to PATH."; \
		exit 1; \
	fi
	adb install -r apps/android/app/build/outputs/apk/debug/app-debug.apk

test-e2e:
	@bash scripts/run_e2e.sh
