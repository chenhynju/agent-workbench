#!/bin/sh
# Import the verified offline base into this task's disposable dedicated daemon.
set -eu
context=$1
case "$context" in /mnt/d/appspace/agent-workbench/.test-runs/ml-runtime-*) ;; *) exit 2;; esac
pool=$(mktemp -d /tmp/agent-ml-pool-XXXXXXXX)
mkdir -p "$pool/client"
export DOCKER_HOST="unix://$pool/docker.sock"
export DOCKER_CONFIG="$pool/client"
if docker info >/dev/null 2>&1; then echo 'Recorded test daemon already running; refusing takeover'; exit 1; fi
printf '{}\n' > "$pool/runtime-daemon.json"
daemon_pid=''
job=''
cleanup() {
  if [ -n "$job" ]; then docker rm -f "$job" >/dev/null 2>&1 || true; fi
  if [ -n "$daemon_pid" ]; then kill "$daemon_pid" 2>/dev/null || true; wait "$daemon_pid" 2>/dev/null || true; fi
  cp "$pool/runtime-daemon.log" "$context/daemon.log" 2>/dev/null || true
}
trap cleanup EXIT INT TERM
dockerd --config-file="$pool/runtime-daemon.json" --host="$DOCKER_HOST" --data-root="$pool/data" --exec-root="$pool/exec" \
  --pidfile="$pool/runtime-daemon.pid" --storage-driver=vfs --iptables=false --ip6tables=false --bridge=none \
  --ip-forward=false --ip-masq=false > "$pool/runtime-daemon.log" 2>&1 &
daemon_pid=$!
attempt=0
until docker info >/dev/null 2>&1; do attempt=$((attempt+1)); test "$attempt" -le 60; kill -0 "$daemon_pid"; sleep 1; done
test "$(sha256sum "$context/rootfs.tar.gz" | cut -d ' ' -f 1)" = dfc5c40c09fcb102d0ad304ae823027090897b4d494348d33af55a4e9cc25f28
timeout --kill-after=5 300 docker import \
  --change 'WORKDIR /work' --change 'USER 65534:65534' \
  --change 'ENV PYTHONHOME=/usr PYTHONPATH=/opt/site PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 PYTHONHASHSEED=42' \
  "$context/rootfs.tar.gz" agent-ml-offline-base:local
printf 'FROM agent-ml-offline-base:local\nCOPY runtime /\n' > "$context/Dockerfile"
mkdir -p "$pool/build-context"
tar -xzf "$context/runtime-source.tar.gz" -C "$pool/build-context"
mkdir -p "$pool/build-context/runtime/work/app/workbench" "$pool/build-context/runtime/opt"
mv "$pool/build-context/ml" "$pool/build-context/runtime/work/app/workbench/ml"
mv "$pool/build-context/data" "$pool/build-context/runtime/work/app/workbench/data"
mv "$pool/build-context/runner.py" "$pool/build-context/runtime/work/app/workbench/runner.py"
mv "$pool/build-context/site" "$pool/build-context/runtime/opt/site"
cp "$context/Dockerfile" "$pool/build-context/Dockerfile"
# Build on native Linux storage; traversing thousands of wheel files on NTFS
# made the Docker client exceed its bounded context-transfer timeout.
timeout --kill-after=5 300 docker build --network=none --tag agent-ml-runtime:local "$pool/build-context"
image=$(docker image inspect agent-ml-runtime:local --format '{{.Id}}')
printf '%s\n' "$image" > "$context/image-id.txt"
for phase in clean train test predict; do
  if [ "$phase" = test ] || [ "$phase" = predict ]; then
    python3 -I -c 'import json,pathlib,sys; p=pathlib.Path(sys.argv[1]); phase=sys.argv[2]; packet=json.loads((p/(phase+"-template.json")).read_text()); frozen=json.loads((p/"train-output.json").read_text()); packet.update({k:frozen[k] for k in ["frozen","frozen_sha256","freeze_hash"]}); (p/(phase+"-packet.json")).write_text(json.dumps(packet))' "$context" "$phase"
  fi
  job=$(docker create --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges \
    --cpus=1 --memory=1g --memory-swap=1g --pids-limit=64 --ipc=none --ulimit=core=0 --ulimit=nofile=256:256 \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 --tmpfs /output:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
    --mount "type=bind,src=$context/$phase-packet.json,dst=/input/packet.json,readonly" \
    "$image" /usr/bin/python3.12 -m app.workbench.ml.entrypoint)
  docker inspect "$job" > "$context/$phase-inspect.json"
  timeout --kill-after=5 180 docker start --attach "$job" > "$context/$phase-output.json" 2> "$context/$phase-stderr.log"
  test "$(docker inspect "$job" --format '{{.State.ExitCode}}')" -eq 0
  docker rm "$job" >/dev/null
  job=''
  echo "QUALIFIED_REAL_PHASE_PASS $phase"
done
python3 -I -c 'import json,pathlib,sys; p=pathlib.Path(sys.argv[1]); image=(p/"image-id.txt").read_text().strip(); t=json.loads((p/"train-output.json").read_text()); v=json.loads((p/"test-output.json").read_text()); r=json.loads((p/"predict-output.json").read_text()); c=json.loads((p/"clean-output.json").read_text()); assert c["cleaned"]["content_hash"]==json.loads((p/"clean-expected.json").read_text())["logical_hash"]; assert t["fits"]==4 and v["test"]["sample_count"]==120 and v["test"]["mae"]<.03 and r["predictions"][0]["row_id"]=="new:1"; config={"runtime_entrypoint_qualified":True,"image":image,"docker_socket":sys.argv[2]+"/docker.sock","production_enabled":False,"source_root":str(p/"ml").replace("/mnt/d/","D:/"),"source_hashes":json.loads((p/"source-hashes.json").read_text()),"dependency_lock":json.loads((p/"dependency-lock.json").read_text())}; (p/"pool-config.json").write_text(json.dumps(config,indent=2)); print("QUALIFIED_LOCAL_ENTRYPOINT_READY",image)' "$context" "$pool"
# Bounded lifetime; caller touches stop-pool to request graceful daemon shutdown.
attempt=0
while test ! -e "$context/stop-pool"; do attempt=$((attempt+1)); test "$attempt" -le 720; sleep 5; done
