#!/bin/sh
# Sichert die Datenbank. "dauerhaft": sofort und danach alle 24 Stunden. Es bleiben die 30 neuesten Sicherungen.
set -eu
umask 077
dir=${ZIEL:-/sicherungen}
sichern() {
  datei="$dir/cpt-$(date -u +%Y%m%d-%H%M%S).dump"
  # Erst prüfen, dann umbenennen: Eine unvollständige Datei gilt nie als Sicherung.
  pg_dump -Fc -f "$datei.teil" && pg_restore -l "$datei.teil" > /dev/null && mv "$datei.teil" "$datei" || { rm -f "$datei.teil"; echo "Sicherung FEHLGESCHLAGEN" >&2; return 1; }
  ls -1t "$dir"/cpt-*.dump | tail -n +31 | while read -r alt; do rm -f "$alt"; done
  echo "Gesichert: $datei"
}
if [ "${1:-}" = dauerhaft ]; then
  while true; do if sichern; then sleep 86400; else sleep 900; fi; done
else
  sichern
fi
