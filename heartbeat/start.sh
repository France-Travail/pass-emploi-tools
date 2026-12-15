#!/bin/bash

./bin/run &
envsubst < heartbeat.template.yml > heartbeat.yml
exec ./bin/heartbeat -e -c heartbeat.yml
