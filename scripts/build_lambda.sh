#!/usr/bin/env bash
# Build the Lambda package as a plain folder, without Docker.
#
# The anthropic SDK depends on compiled code (pydantic_core), and Mac builds
# won't run on Lambda's Linux. So pip downloads ready-made Linux arm64 wheels
# instead (--platform ... --only-binary), into build/lambda/. Then our own code
# and config are copied next to them. CDK uploads that folder as the Lambda code.
#
# Run from anywhere:  scripts/build_lambda.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/build/lambda"
PYTHON_VERSION="3.14"   # must match the Lambda runtime in the CDK stack

rm -rf "$OUT"
mkdir -p "$OUT"

# 1. Third-party packages, as Linux arm64 wheels for Python 3.14.
"$ROOT/.venv/bin/pip" install --quiet --disable-pip-version-check \
  -r "$ROOT/requirements.txt" \
  --target "$OUT" \
  --platform manylinux2014_aarch64 --platform manylinux_2_28_aarch64 \
  --python-version "$PYTHON_VERSION" --implementation cp \
  --only-binary=:all:

# 2. Our code and config. scoring.py finds config/ next to sailing/.
cp -R "$ROOT/sailing" "$OUT/"
cp -R "$ROOT/config" "$OUT/"
find "$OUT" -name "__pycache__" -type d -prune -exec rm -rf {} +

echo "Built $OUT ($(du -sh "$OUT" | cut -f1))"
