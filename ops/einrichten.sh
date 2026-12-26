#!/bin/sh
# Legt .env mit einem zufälligen Datenbankpasswort an. Eine vorhandene .env bleibt unverändert.
set -eu
cd "$(dirname "$0")/.."
if [ -e .env ]; then echo ".env ist schon vorhanden, nichts geändert."; exit 0; fi
umask 077
pw=$(od -An -tx1 -N24 /dev/urandom | tr -d ' \n')
sed "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$pw/" .env.example > .env
mkdir -p sicherungen
echo "Fertig. Jetzt starten: docker compose up -d --build"
