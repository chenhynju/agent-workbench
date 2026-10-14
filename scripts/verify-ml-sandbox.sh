#!/bin/sh
# Dedicated disposable daemon. No default Docker socket/data, bridge or firewall changes.
set -eu
context=$1
case "$context" in /mnt/d/appspace/agent-workbench/.test-runs/ml-sandbox-*) ;; *) exit 2;; esac
test -f "$context/Dockerfile"
pool=$(mktemp -d /tmp/agent-ml-pool-XXXXXXXX)
export DOCKER_HOST="unix://$pool/docker.sock"
export DOCKER_CONFIG="$pool/client"
mkdir -p "$DOCKER_CONFIG"
printf '{}\n' > "$pool/daemon.json"
daemon_pid=''
job=''
cleanup() {
  if [ -n "$job" ]; then docker rm -f "$job" >/dev/null 2>&1 || true; fi
  if [ -n "$daemon_pid" ]; then kill "$daemon_pid" 2>/dev/null || true; wait "$daemon_pid" 2>/dev/null || true; fi
  cp "$pool/daemon.log" "$context/daemon.log" 2>/dev/null || true
}
trap cleanup EXIT INT TERM
dockerd --config-file="$pool/daemon.json" --host="$DOCKER_HOST" --data-root="$pool/data" --exec-root="$pool/exec" \
  --pidfile="$pool/daemon.pid" --storage-driver=vfs --iptables=false --ip6tables=false \
  --bridge=none --ip-forward=false --ip-masq=false >"$pool/daemon.log" 2>&1 &
daemon_pid=$!
attempt=0
until docker info >/dev/null 2>&1; do
  attempt=$((attempt + 1)); test "$attempt" -le 60
  kill -0 "$daemon_pid"
  sleep 1
done
docker version > "$context/docker-version.log"
# Download/install only during image build; the actual training container has no network.
timeout --signal=TERM --kill-after=5 600 docker build --network=host --tag agent-ml-synthetic:local "$context"
image=$(docker image inspect agent-ml-synthetic:local --format '{{.Id}}')
printf '%s\n' "$image" > "$context/image-id.txt"
job=$(docker create --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --cpus=1 --memory=1g --memory-swap=1g --pids-limit=64 --ipc=none \
  --ulimit=core=0 --ulimit=nofile=256:256 --ulimit=cpu=360:360 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
  --tmpfs /output:rw,noexec,nosuid,nodev,size=64m,mode=1777 "$image")
docker inspect "$job" > "$context/container-inspect.json"
# On timeout, EXIT trap forcibly removes the container and stops this daemon.
timeout --signal=TERM --kill-after=5 420 docker start --attach "$job" > "$context/run.log" 2>&1 || {
  grep -v '^EVIDENCE_TAR_BASE64:' "$context/run.log" || true
  exit 1
}
grep -v '^EVIDENCE_TAR_BASE64:' "$context/run.log"
code=$(docker inspect "$job" --format '{{.State.ExitCode}}')
test "$code" -eq 0
python3 -I -c 'import base64,pathlib,sys; p=pathlib.Path(sys.argv[1]); lines=[s.split(":",1)[1] for s in (p/"run.log").read_text().splitlines() if s.startswith("EVIDENCE_TAR_BASE64:")]; assert len(lines)==1; (p/"evidence.tar.gz").write_bytes(base64.b64decode(lines[0],validate=True))' "$context"
docker rm "$job" >/dev/null
job=''
# Exercise actual process reclamation while a separate synthetic estimator is fitting.
# This proves local container cancellation only, not business lease/fencing semantics.
job=$(docker create --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --cpus=1 --memory=1g --memory-swap=1g --pids-limit=64 --ipc=none \
  --ulimit=core=0 --ulimit=nofile=256:256 --ulimit=cpu=30:30 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
  "$image" /usr/bin/python3.12 -c 'import numpy as np; from sklearn.tree import DecisionTreeRegressor; x=np.arange(10000).reshape(-1,1); y=np.arange(10000); model=DecisionTreeRegressor(max_depth=12); print("CANCEL_FIT_STARTED",flush=True); exec("while True: model.fit(x,y)")')
docker start "$job" >/dev/null
attempt=0
until docker logs "$job" 2>&1 | grep -q CANCEL_FIT_STARTED; do
  attempt=$((attempt + 1)); test "$attempt" -le 30
  test "$(docker inspect "$job" --format '{{.State.Running}}')" = true
  sleep 1
done
pid=$(docker inspect "$job" --format '{{.State.Pid}}')
docker kill "$job" >/dev/null
test "$(docker inspect "$job" --format '{{.State.Running}}')" = false
test "$(docker inspect "$job" --format '{{.State.ExitCode}}')" -eq 137
if kill -0 "$pid" 2>/dev/null; then exit 1; fi
docker inspect "$job" --format '{{json .State}}' > "$context/cancel.log"
docker rm "$job" >/dev/null
job=''
test -z "$(docker ps -q)"
printf 'LOCAL_SYNTHETIC_CANCEL_RECLAIM_PASS\n'
printf 'Isolated local synthetic training accepted; production pool remains disabled.\n'
