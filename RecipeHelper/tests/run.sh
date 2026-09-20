#!/usr/bin/env bash
# Run the RecipeHelper test suite headlessly on Factorio 2.1 (default) or 2.0 (arg "2.0").
# Usage: ./tests/run.sh [2.0] [extra factorio-test args...]
set -e
cd "$(dirname "$0")/.."           # repo root (monorepo root with node_modules)
cd "D:/dev/Factorio Mods"

MOD="D:/dev/Factorio Mods/RecipeHelper"

if [ "$1" = "2.0" ]; then
    shift
    # factorio-test 3.x and flib 0.17 are factorio_version "2.1"-only, and
    # Factorio refuses mods whose factorio_version doesn't match. For the 2.0
    # run the REAL info.json is temporarily switched to "2.0" and restored
    # afterwards (also on failure). No staging copies are needed.
    # The 2.0 data dir (factorio-test-data-dir-2.0/mods) must keep the
    # repacked factorio-test_3.1.0.zip with factorio_version "2.0" and
    # flib_0.16.5.zip; if that zip is ever deleted, the CLI will re-download
    # the 2.1-flagged one and Factorio 2.0.77 will refuse to load it.
    restore_info() {
        sed -i 's/"factorio_version": "2.0"/"factorio_version": "2.1"/' "$MOD/info.json"
    }
    trap restore_info EXIT
    sed -i 's/"factorio_version": "2.1"/"factorio_version": "2.0"/' "$MOD/info.json"
    npx factorio-test run -p "$MOD" \
        -d factorio-test-data-dir-2.0 \
        --factorio-path "D:/Games/Factorio_2.0.77/bin/x64/factorio.exe" \
        --mods quality recycler "$@"
else
    npx factorio-test run -p "$MOD" \
        --factorio-path "D:/SteamLibrary/steamapps/common/Factorio/bin/x64/factorio.exe" \
        --mods quality recycler "$@"
fi
