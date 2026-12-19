#!/bin/sh
set -eu
case "${1:-}" in
  refresh)
    python -m hazardwatch.etl
    python -m hazardwatch.analysis
    python -m hazardwatch.quality
    exec python -m hazardwatch.postgis ;;
  quality|backup|floods|postgis) exec python -m "hazardwatch.$1" ;;
  *) echo "Unknown worker command" >&2; exit 2 ;;
esac
