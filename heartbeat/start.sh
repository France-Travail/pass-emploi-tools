#!/bin/bash

./bin/run &
envsubst < heartbeat.template.yml > heartbeat.yml
# Le script /usr/bin/heartbeat du paquet vise /usr/share et /var/lib : l'apt-buildpack installe sous /app/.apt.
exec /app/.apt/usr/share/heartbeat/bin/heartbeat -e -c heartbeat.yml \
  --path.home /app/.apt/usr/share/heartbeat \
  --path.config /app \
  --path.data /app/.heartbeat/data \
  --path.logs /app/.heartbeat/logs
