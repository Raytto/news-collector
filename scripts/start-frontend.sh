#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FRONTEND_DIR="$ROOT_DIR/frontend-lite"
DEPLOY_DIR="${FRONTEND_DEPLOY_DIR:-/var/www/news-collector-jp}"

if [ ! -f "$FRONTEND_DIR/index.html" ] || [ ! -f "$FRONTEND_DIR/app.js" ] || [ ! -f "$FRONTEND_DIR/styles.css" ]; then
  echo "Lightweight frontend files are missing in $FRONTEND_DIR" >&2
  exit 1
fi

if [ -z "$DEPLOY_DIR" ] || [ "$DEPLOY_DIR" = "/" ]; then
  echo "Refusing to deploy to unsafe target: '$DEPLOY_DIR'." >&2
  exit 1
fi

mkdir -p "$DEPLOY_DIR"

# Keep static brand assets used by the landing page, while replacing the app shell.
if [ -d "$DEPLOY_DIR/assets" ]; then
  rm -rf "$DEPLOY_DIR/assets"
fi

cp "$FRONTEND_DIR/index.html" "$DEPLOY_DIR/index.html"
cp "$FRONTEND_DIR/app.js" "$DEPLOY_DIR/app.js"
cp "$FRONTEND_DIR/styles.css" "$DEPLOY_DIR/styles.css"

echo "Lightweight frontend deployed to $DEPLOY_DIR"
