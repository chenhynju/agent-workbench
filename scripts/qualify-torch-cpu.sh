#!/bin/sh
# The base is the already-qualified disposable ML pool; never use default Docker.
set -eu
context=$1
ml_config=$2
case "$context" in /mnt/d/appspace/agent-workbench/.test-runs/ml-runtime-torch-*) ;; *) exit 2;; esac
case "$ml_config" in /mnt/d/appspace/agent-workbench/.test-runs/ml-runtime-*/pool-config.json) ;; *) exit 2;; esac
socket=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["docker_socket"])' "$ml_config")
base=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["image"])' "$ml_config")
case "$socket" in /tmp/agent-ml-pool-????????/docker.sock) ;; *) exit 2;; esac
export DOCKER_HOST="unix://$socket" DOCKER_CONFIG="${socket%/*}/client"
test "$(docker image inspect "$base" --format '{{.Id}}')" = "$base"
build=$(mktemp -d /tmp/agent-torch-build-XXXXXXXX)
tar -xzf "$context/torch-source.tar.gz" -C "$build"
tar -xzf "$context/torch-code.tar.gz" -C "$build"
printf 'FROM %s\nCOPY runtime /\n' "$base" > "$build/Dockerfile"
timeout --kill-after=5 600 docker build --network=none --tag agent-torch-cpu:local "$build"
image=$(docker image inspect agent-torch-cpu:local --format '{{.Id}}')
printf '%s\n' "$image" > "$context/image-id.txt"
container=''
cleanup(){ if test -n "$container"; then docker rm -f "$container" >/dev/null 2>&1 || true; fi; }
trap cleanup EXIT INT TERM
container=$(docker create --network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --cpus=1 --memory=1g --memory-swap=1g --pids-limit=64 --ipc=none --log-driver=none \
  --ulimit=core=0 --ulimit=nofile=256:256 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777 \
  --env PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$image" /usr/bin/python3.12 -m pytest -q -p no:cacheprovider /work/tests/test_torch_core.py)
docker inspect "$container" > "$context/qualification-inspect.json"
timeout --kill-after=5 600 docker start --attach "$container" > "$context/qualification.log" 2>&1
test "$(docker inspect "$container" --format '{{.State.ExitCode}}')" -eq 0
test "$(docker inspect "$container" --format '{{.State.OOMKilled}}')" = false
docker rm "$container" >/dev/null
container=''
python3 -I -c 'import json,pathlib,sys; p=pathlib.Path(sys.argv[1]); base=json.load(open(sys.argv[2])); c={"image":(p/"image-id.txt").read_text().strip(),"docker_socket":base["docker_socket"],"production_enabled":False,"torch_core_qualified":True,"public_training_enabled":False,"source_hashes":json.loads((p/"source-hashes.json").read_text()),"dependency_lock_sha256":__import__("hashlib").sha256((p/"requirements-torch-cpu.lock").read_bytes()).hexdigest()}; (p/"torch-core-config.json").write_text(json.dumps(c,indent=2))' "$context" "$ml_config"
echo TORCH_CPU_REAL_CORE_QUALIFIED
cat "$context/qualification.log"
