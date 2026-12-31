#!/bin/sh
# Run MoonOceans Agent from this checkout against a throwaway environment.
#
# Development must never touch the state you actually use. Both layers are
# isolated:
#
#   mini-code   MINI_CODE_SESSION_NAMESPACE=dev
#               sessions under ~/.cache/mini-dev/sessions, and a per-project
#               .mini-dev (resume pointer, skills, shell output) instead of .mini
#   MoonOceans Agent  MOONOCEANS_HOME / MOONOCEANS_CACHE inside ./.dev/
#               config.json, the session index, the session records
#
# Nothing here reaches ~/.cache/mini/sessions, ~/.config/moonoceans or
# ~/.cache/moonoceans, so a dev session can never show up in the real session
# list, be resumed by the installed app, or overwrite your saved settings.
#
# Usage:  scripts/dev.sh [moonoceans args ...]
#         scripts/dev.sh --server-only --port 8799
#         MOONOCEANS_DEV_DIR=/tmp/mo-dev scripts/dev.sh
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
DEV_DIR="${MOONOCEANS_DEV_DIR:-$ROOT/.dev}"
mkdir -p "$DEV_DIR/home" "$DEV_DIR/cache"

export MOONOCEANS_HOME="$DEV_DIR/home"
export MOONOCEANS_CACHE="$DEV_DIR/cache"
# Inherited by the mini-code process MoonOceans Agent spawns for each session.
export MINI_CODE_SESSION_NAMESPACE="${MINI_CODE_SESSION_NAMESPACE:-dev}"
# Use this checkout, not whatever is installed.
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"

echo "dev env: home=$MOONOCEANS_HOME cache=$MOONOCEANS_CACHE namespace=$MINI_CODE_SESSION_NAMESPACE" >&2
exec "${PYTHON:-python3}" -m moonoceans "$@"
