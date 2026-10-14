#!/bin/sh
# Only restart the recorded disposable daemon; immutable image was qualified.
set -eu
context=$1
case "$context" in /mnt/d/appspace/agent-workbench/.test-runs/ml-runtime-*) ;; *) exit 2;; esac
pool=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["docker_socket"].rsplit("/",1)[0])' "$context/pool-config.json")
case "$pool" in /tmp/agent-ml-pool-????????) ;; *) exit 2;; esac
test -d "$pool/data"
export DOCKER_HOST="unix://$pool/docker.sock" DOCKER_CONFIG="$pool/client"
if docker info >/dev/null 2>&1; then echo 'Qualified daemon already live; refusing takeover'; exit 1; fi
dockerd --config-file="$pool/runtime-daemon.json" --host="$DOCKER_HOST" --data-root="$pool/data" --exec-root="$pool/exec" --pidfile="$pool/runtime-daemon.pid" --storage-driver=vfs --iptables=false --ip6tables=false --bridge=none --ip-forward=false --ip-masq=false > "$pool/resume.log" 2>&1 &
daemon=$!
cleanup(){ kill "$daemon" 2>/dev/null || true; wait "$daemon" 2>/dev/null || true; cp "$pool/resume.log" "$context/resume-daemon.log"; }
trap cleanup EXIT INT TERM
i=0
until docker info >/dev/null 2>&1; do i=$((i+1)); test "$i" -le 60; kill -0 "$daemon"; sleep 1; done
image=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["image"])' "$context/pool-config.json")
test "$(docker image inspect "$image" --format '{{.Id}}')" = "$image"
echo QUALIFIED_POOL_LIVE
i=0
while test ! -e "$context/stop-pool"; do i=$((i+1)); test "$i" -le 360; sleep 5; done
