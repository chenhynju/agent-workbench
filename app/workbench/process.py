"""Execute fixed file-processing commands, never model-generated Python."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def invoke(payload, timeout=90):
    with tempfile.TemporaryDirectory(prefix="wb-job-") as temp:
        request = Path(temp) / "request.json"
        response = Path(temp) / "response.json"
        request.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        environment = {
            k: v
            for k, v in os.environ.items()
            if k in {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LANG", "HOME"}
        }
        environment.update(
            {"MPLBACKEND": "Agg", "MPLCONFIGDIR": temp, "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"}
        )
        result = subprocess.run(
            [sys.executable, "-m", "app.workbench.runner", str(request), str(response)],
            env=environment,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        if not response.exists():
            raise ValueError("文件处理失败或超过资源限制")
        data = json.loads(response.read_text(encoding="utf-8"))
        if result.returncode or "error" in data:
            raise ValueError(data.get("error", "文件处理失败"))
        return data
