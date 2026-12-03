#!/usr/bin/env bash
# LungLens — Start Unified 3-Service Architecture (Linux / macOS)
set -e

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Starting LungLens 3-Service Architecture..."

(cd "$ROOT_DIR/backend" && python -m uvicorn app.main:app --host 0.0.0.0 --port 8000) &
P1=$!
(cd "$ROOT_DIR/L2-TbDetection/backend" && python -m uvicorn app:app --host 0.0.0.0 --port 8001) &
P2=$!
(cd "$ROOT_DIR/frontend" && npm run dev -- --port 5000) &
P3=$!

echo "  L1 Backend       -> http://localhost:8000"
echo "  L2 Backend       -> http://localhost:8001"
echo "  Unified Frontend -> http://localhost:5000 (L2 Detection: /patient/l2-detection)"

trap "kill $P1 $P2 $P3 2>/dev/null || true" EXIT
wait
