#!/usr/bin/env bash
# Run the RecipeHelper test suite headlessly on Factorio 2.1 (default) or
# Factorio 2.0 (arg "2.0").
#
# Runs three passes:
#   1. base-only   -- base + flib (verifies decoupling from quality / DLC);
#   2. quality     -- base + flib + quality + recycler;
#   3. space-age   -- full DLC (elevated-rails, quality, recycler, space-age),
#                     exercising surface conditions, spoilage, platforms, and
#                     captive-biter-spawner.
#
# Factorio locations come from the environment (no machine-specific paths
# are stored in the repo):
#   FACTORIO_BIN      -- required: Factorio 2.1 factorio.exe (default run);
#   FACTORIO_BIN_2_0  -- required for the "2.0" run: Factorio 2.0 exe.
# Example (git bash):
#   FACTORIO_BIN="C:/Program Files (x86)/Steam/steamapps/common/Factorio/bin/x64/factorio.exe" ./tests/run.sh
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

BRANCH=""
ARGS=()
for a in "$@"; do
    case "$a" in
        2.0)   BRANCH="2.0" ;;
        *)     ARGS+=("$a") ;;
    esac
done

TARGET_FV="2.1"
if [ "$BRANCH" = "2.0" ]; then
    TARGET_FV="2.0"
fi

ORIG_FV="$(sed -n 's/.*"factorio_version"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$MOD/info.json" | head -n 1)"
if [ -n "$ORIG_FV" ] && [ "$ORIG_FV" != "$TARGET_FV" ]; then
    restore_version() {
        sed -i "s/\"factorio_version\": \"$TARGET_FV\"/\"factorio_version\": \"$ORIG_FV\"/" "$MOD/info.json"
    }
    trap restore_version EXIT
    sed -i "s/\"factorio_version\": \"$ORIG_FV\"/\"factorio_version\": \"$TARGET_FV\"/" "$MOD/info.json"
fi

if [ "$BRANCH" = "2.0" ]; then
    if [ -z "$FACTORIO_BIN_2_0" ]; then
        echo "FACTORIO_BIN_2_0 is not set: point it at the Factorio 2.0 factorio.exe" >&2
        exit 1
    fi
    MODS_QUALITY=(quality)
    MODS_SPACE_AGE=(elevated-rails quality space-age)
    if [ -f "./node_modules/factorio-test-cli-2-0/cli.js" ]; then
        FT_2_0=(node ./node_modules/factorio-test-cli-2-0/cli.js)
    else
        FT_2_0=(npx -y factorio-test-cli@3.8.0)
    fi
    DATA_DIR_2_0="$(cygpath -m "$(pwd)/factorio-test-data-dir-2.0")"
    mkdir -p "$DATA_DIR_2_0"
    [ -f "$DATA_DIR_2_0/factorio-test.json" ] || printf '{}\n' > "$DATA_DIR_2_0/factorio-test.json"

    "${FT_2_0[@]}" run -p "$MOD" \
        -c "$DATA_DIR_2_0/factorio-test.json" \
        -d "$DATA_DIR_2_0" \
        --factorio-path "$FACTORIO_BIN_2_0" \
        "${ARGS[@]}"
    "${FT_2_0[@]}" run -p "$MOD" \
        -c "$DATA_DIR_2_0/factorio-test.json" \
        -d "$DATA_DIR_2_0" \
        --factorio-path "$FACTORIO_BIN_2_0" \
        --mods "${MODS_QUALITY[@]}" "${ARGS[@]}"
    "${FT_2_0[@]}" run -p "$MOD" \
        -c "$DATA_DIR_2_0/factorio-test.json" \
        -d "$DATA_DIR_2_0" \
        --factorio-path "$FACTORIO_BIN_2_0" \
        --mods "${MODS_SPACE_AGE[@]}" "${ARGS[@]}"
else
    # recycler is a hard dependency of the quality mod in 2.1, it cannot be dropped.
    MODS_QUALITY=(quality recycler)
    MODS_SPACE_AGE=(elevated-rails quality recycler space-age)
    if [ -z "$FACTORIO_BIN" ]; then
        echo "FACTORIO_BIN is not set: point it at the Factorio 2.1 factorio.exe" >&2
        exit 1
    fi
    if [ -f "./node_modules/factorio-test-cli/cli.js" ]; then
        FT_2_1=(node ./node_modules/factorio-test-cli/cli.js)
    else
        FT_2_1=(npx factorio-test)
    fi
    "${FT_2_1[@]}" run -p "$MOD" \
        --factorio-path "$FACTORIO_BIN" \
        "${ARGS[@]}"
    "${FT_2_1[@]}" run -p "$MOD" \
        --factorio-path "$FACTORIO_BIN" \
        --mods "${MODS_QUALITY[@]}" "${ARGS[@]}"
    "${FT_2_1[@]}" run -p "$MOD" \
        --factorio-path "$FACTORIO_BIN" \
        --mods "${MODS_SPACE_AGE[@]}" "${ARGS[@]}"
fi
