"""Local-only fixed Docker execution, independent of the Office worker.

Control credentials stay outside the nonroot/no-network container. The configured
immutable image must have passed the entrypoint qualification, not just a build.
"""

import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path

from app.workbench.storage import safe_path


class ReclamationError(ValueError):
    pass


class LocalPool:
    def __init__(self, config):
        self.config = config
        if not config.get("runtime_entrypoint_qualified") or not re.fullmatch(r"sha256:[a-f0-9]{64}", config.get("image", "")):
            raise ValueError("qualified_entrypoint_image_required")
        socket = config.get("docker_socket", "")
        if not re.fullmatch(r"/tmp/agent-ml-pool-[A-Za-z0-9_-]+/docker.sock", socket):
            raise ValueError("dedicated_local_docker_socket_required")
        self.image = config["image"]
        self.socket = socket
        self.distro = "Ubuntu-24.04"

    @classmethod
    def from_environment(cls):
        if os.getenv("APP_ENV") == "production":
            raise ValueError("production_ml_pool_disabled")
        config = Path(os.environ.get("ML_LOCAL_POOL_CONFIG", ""))
        if not config.is_file():
            raise ValueError("local_pool_unconfigured")
        return cls(json.loads(config.read_text(encoding="utf-8-sig")))

    def command(self, *args):
        return ["wsl.exe", "--distribution", self.distro, "--user", "root", "--exec", "env", "-i",
                "PATH=/usr/sbin:/usr/bin:/sbin:/bin", "DOCKER_HOST=unix://" + self.socket,
                "DOCKER_CONFIG=" + self.socket.rsplit("/", 1)[0] + "/client", "docker", *args]

    def docker(self, *args, timeout=20):
        # WSL cold-start can outlive a single read timeout. Only read-only
        # inventory queries may retry; create/start/remove outcomes stay fenced.
        attempts = 2 if args and args[0] in {'ps', 'inspect'} else 1
        for attempt in range(attempts):
            try:
                result = subprocess.run(self.command(*args), capture_output=True, timeout=timeout, check=False,
                                        env={k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}},
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                break
            except subprocess.TimeoutExpired:
                if attempt == attempts-1:
                    raise
        if result.returncode:
            raise ValueError("local_container_control_failed")
        return result.stdout.decode("utf-8").strip()

    def inspect(self, container):
        if not re.fullmatch(r"[a-f0-9]{64}", container):
            raise ValueError("invalid_container_identity")
        return json.loads(self.docker("inspect", container))[0]

    def remove(self, container, job_id):
        try:
            details = self.inspect(container)
        except ValueError:
            # Prove absence on this dedicated daemon rather than hiding daemon failure.
            if container not in self.docker("ps", "-aq", "--no-trunc").splitlines():
                return
            raise
        if details["Config"]["Labels"].get("agent_workbench_job") != job_id or details["Image"] != self.image:
            raise ValueError("container_ownership_mismatch")
        self.docker("rm", "-f", container)
        if container in self.docker("ps", "-aq", "--no-trunc").splitlines():
            raise ValueError("container_reclamation_failed")

    def reconcile(self, jobs):
        """Recover create-before-register crashes using trusted image and labels."""
        identifiers = self.docker("ps", "-aq", "--no-trunc", "--filter", "label=agent_workbench_job").splitlines()
        for identifier in identifiers:
            info = self.inspect(identifier)
            labels = info["Config"].get("Labels") or {}
            job_id = labels.get("agent_workbench_job", "")
            if info["Image"] != self.image or not re.fullmatch(r"[a-f0-9-]{36}", job_id):
                raise ReclamationError("unexpected_container_in_dedicated_pool")
            job = jobs.get(job_id)
            current = job and job["status"] in {"running", "cancel_requested"} and job["lease_until"] and job["lease_until"] > time.time() and str(job["fencing"]) == labels.get("agent_workbench_fencing")
            if not current:
                self.remove(identifier, job_id)

    def execute(self, job, heartbeat, register_container):
        path = safe_path(job["input_ref"])
        contents = path.read_bytes()
        if len(contents) > 20_000_000 or hashlib.sha256(contents).hexdigest() != job["input_hash"]:
            raise ValueError("execution_input_hash_changed")
        packet = json.loads(contents)
        memory = packet.get("resource_budget", {"memory_mb": 512})["memory_mb"] if packet.get("action") == "clean" else packet["plan"]["budget"]["memory_mb"]
        if not 512 <= memory <= 1024:
            raise ValueError("local_pool_memory_profile")
        if os.name != "nt" or path.drive.upper() != "D:":
            raise ValueError("qualified_windows_wsl_path_required")
        mounted = "/mnt/d/" + path.as_posix()[3:]
        try:
            container = self.docker("create", "--network=none", "--read-only", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--cpus=1", "--memory=" + str(memory) + "m", "--memory-swap=" + str(memory) + "m",
            "--pids-limit=64", "--ipc=none", "--log-driver=none", "--ulimit=core=0", "--ulimit=nofile=256:256",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777",
            "--tmpfs", "/output:rw,noexec,nosuid,nodev,size=64m,mode=1777",
            "--label", "agent_workbench_job=" + job["id"], "--label", "agent_workbench_fencing=" + str(job["fencing"]),
            "--mount", "type=bind,src=" + mounted + ",dst=/input/packet.json,readonly",
                self.image, "/usr/bin/python3.12", "-m", "app.workbench.ml.entrypoint", timeout=60)
        except (ValueError, OSError, subprocess.SubprocessError):
            # The daemon may have created a container even if the RPC timed out.
            # Do not settle until the next fenced recovery proves it reclaimed.
            raise ReclamationError("container_creation_outcome_uncertain") from None
        process = None
        started = time.monotonic()
        cancelled = False
        output_path = path.parent / (job["id"] + ".output.json")
        error_path = path.parent / (job["id"] + ".stderr.txt")
        try:
            register_container(container)
            with output_path.open("wb") as output, error_path.open("wb") as errors:
                process = subprocess.Popen(self.command("start", "--attach", container), stdout=output, stderr=errors,
                    env={k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH"}},
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                while process.poll() is None:
                    status = heartbeat()
                    if status != "running":
                        cancelled = True
                        self.remove(container, job["id"])
                        break
                    if time.monotonic() - started > job["reserved_seconds"]:
                        self.remove(container, job["id"])
                        raise ValueError("training_wall_budget_exceeded")
                    if output_path.stat().st_size > 20_000_000 or error_path.stat().st_size > 2_000_000:
                        self.remove(container, job["id"])
                        raise ValueError("execution_output_limit")
                    time.sleep(1)
                process.wait(timeout=10)
            if cancelled:
                return {"cancelled": True, "cpu_seconds": min(job["reserved_seconds"], time.monotonic() - started)}
            details = self.inspect(container)
            if process.returncode or details["State"]["ExitCode"] or details["State"]["OOMKilled"]:
                raise ValueError("fixed_ml_execution_failed")
            result = json.loads(output_path.read_bytes())
            return result
        finally:
            try:
                try:
                    self.remove(container, job["id"])
                except (ValueError, OSError, subprocess.SubprocessError):
                    raise ReclamationError("runtime_reclamation_pending") from None
            finally:
                if process and process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
