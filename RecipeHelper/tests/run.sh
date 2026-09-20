#!/usr/bin/env bash
# Run the RecipeHelper test suite headlessly on Factorio 2.1 (default) or
# Factorio 2.0 (arg "2.0").
#
# Recipe surface conditions are a base-game feature, but the engine
# refuses surface_conditions in prototypes unless the space-travel feature
# flag is on. The suite therefore runs TWO passes:
#   1. main pass  -- no flag carrier; all non-surface tests run, the
#      surface-condition tests skip themselves (script.feature_flags check);
#   2. flag pass  -- with the external enable-all-feature-flags mod (a pure
#      info.json flag carrier), running only the surface-condition tests.
#
# Factorio locations come from the environment (no machine-specific paths
# are stored in the repo):
#   FACTORIO_BIN      -- required: Factorio 2.1 factorio.exe (default run);
#   FACTORIO_BIN_2_0  -- required for the "2.0" run: Factorio 2.0 exe.
# Example (git bash):
#   FACTORIO_BIN="D:/Games/Factorio/bin/x64/factorio.exe" ./tests/run.sh
# Usage: ./tests/run.sh [2.0] [extra factorio-test args...]
set -e

# Local overrides: tests/.env (not committed) may hold FACTORIO_BIN /
# FACTORIO_BIN_2_0; variables already present in the environment win.
ENV_FILE="$(dirname "$0")/.env"
if [ -f "$ENV_FILE" ]; then
    while IFS='=' read -r key value; do
        case "$key" in ''|'#'*) continue ;; esac
        if [ -z "${!key:-}" ]; then
            value="${value%\"}"; value="${value#\"}"
            export "$key=$value"
        fi
    done < "$ENV_FILE"
fi

# Repo root (RecipeHelper) and the monorepo root above it (holds the
# node_modules with factorio-test-cli), both derived from this script's
# location. cygpath -m converts the MSYS path to a mixed Windows one the
# node CLI understands.
MOD="$(cygpath -m "$(cd "$(dirname "$0")/.." && pwd)")"
cd "$(dirname "$MOD")"

# Without the space-age mod, surface_conditions in prototypes are refused
# unless the space-travel feature flag is on. The passes enable it through
# the external enable-all-feature-flags mod: the 2.1 copy lives in the
# game's mods dir, the 2.0 test data dir holds a repacked 2.0-flagged copy.

BRANCH=""
ARGS=()
for a in "$@"; do
    case "$a" in
        2.0)   BRANCH="2.0" ;;
        *)     ARGS+=("$a") ;;
    esac
done

# recycler is a hard dependency of the quality mod, it cannot be dropped.
MODS_MAIN=(quality recycler)
MODS_FLAG=(enable-all-feature-flags quality recycler)

if [ "$BRANCH" = "2.0" ]; then
    if [ -z "$FACTORIO_BIN_2_0" ]; then
        echo "FACTORIO_BIN_2_0 is not set: point it at the Factorio 2.0 factorio.exe" >&2
        exit 1
    fi
    # factorio-test 3.x and flib 0.17 are factorio_version "2.1"-only, and
    # Factorio refuses mods whose factorio_version doesn't match. For the 2.0
    # run the REAL info.json is temporarily switched to "2.0" and restored
    # afterwards (also on failure). No staging copies are needed.
    # The 2.0 data dir (factorio-test-data-dir-2.0/mods) must keep the
    # repacked factorio-test_3.1.0.zip with factorio_version "2.0" and
    # flib_0.16.5.zip (plus the repacked 2.0-flagged
    # enable-all-feature-flags_1.1.0.zip); if any of those zips is ever
    # deleted, the CLI will re-download the 2.1-flagged one and
    # Factorio 2.0 will refuse to load it.
    restore_version() {
        sed -i 's/"factorio_version": "2.0"/"factorio_version": "2.1"/' "$MOD/info.json"
    }
    trap restore_version EXIT
    sed -i 's/"factorio_version": "2.1"/"factorio_version": "2.0"/' "$MOD/info.json"
    npx factorio-test run -p "$MOD" \
        -d factorio-test-data-dir-2.0 \
        --factorio-path "$FACTORIO_BIN_2_0" \
        --mods "${MODS_MAIN[@]}" "${ARGS[@]}"
    npx factorio-test run -p "$MOD" \
        -d factorio-test-data-dir-2.0 \
        --factorio-path "$FACTORIO_BIN_2_0" \
        --mods "${MODS_FLAG[@]}" "${ARGS[@]}" -- "surface conditions"
else
    if [ -z "$FACTORIO_BIN" ]; then
        echo "FACTORIO_BIN is not set: point it at the Factorio 2.1 factorio.exe" >&2
        exit 1
    fi
    npx factorio-test run -p "$MOD" \
        --factorio-path "$FACTORIO_BIN" \
        --mods "${MODS_MAIN[@]}" "${ARGS[@]}"
    npx factorio-test run -p "$MOD" \
        --factorio-path "$FACTORIO_BIN" \
        --mods "${MODS_FLAG[@]}" "${ARGS[@]}" -- "surface conditions"
fi
