#!/usr/bin/env bash
# 6 Go ne suffisent pas pour ZAP et DefectDojo en même temps : sudo bash scripts/mode.sh ci|dojo
set -euo pipefail
runner=$(systemctl list-unit-files 'actions.runner.*' --no-legend | awk '{print $1}' | head -1)
case "${1:-}" in
  ci)   docker compose -p dojo stop || true; systemctl start "$runner" ;;
  dojo) systemctl stop "$runner"; docker compose -p dojo start ;;
  *)    echo "ci | dojo"; exit 1 ;;
esac
free -h
