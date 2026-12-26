#!/bin/sh
# Spielt eine Sicherung ein: ops/wiederherstellen.sh sicherungen/cpt-JJJJMMTT-HHMMSS.dump
# Der bisherige Stand bleibt als Datenbank cpt_alt_<Zeit> erhalten.
set -eu
cd "$(dirname "$0")/.."
name=$(basename "${1:?Aufruf: ops/wiederherstellen.sh sicherungen/<Datei>.dump}")
[ -f "sicherungen/$name" ] || { echo "sicherungen/$name nicht gefunden." >&2; exit 1; }
printf 'Aktuellen Stand durch %s ersetzen? Zum Bestätigen JA eingeben: ' "$name"
read -r ok; [ "$ok" = JA ] || { echo "Abgebrochen."; exit 1; }
alt="cpt_alt_$(date -u +%Y%m%d%H%M%S)"
docker compose stop backend sicherung
docker compose run --rm --no-deps -T --entrypoint sh sicherung /ops/einspielen.sh "/sicherungen/$name" "$alt"
docker compose up -d
echo "Fertig. Vorheriger Stand: Datenbank $alt. Bitte im Journal die Unversehrtheit prüfen."
