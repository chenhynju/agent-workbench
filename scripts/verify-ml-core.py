"""Independent credential-free synthetic acceptance process, not a production pool."""

import argparse
import os
import subprocess
import sys
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=".test-runs/ml-acceptance-20261014")
    args = parser.parse_args()
    output = (root / args.output).resolve()
    if not output.is_relative_to(root / ".test-runs"):
        raise ValueError("Acceptance output must stay in .test-runs")
    python = root / ".ml-venv/Scripts/python.exe"
    env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP"}}
    env.update(PYTHONPATH=str(root), OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
               NUMEXPR_NUM_THREADS="1", PYTHONHASHSEED="42")
    for command in ([str(python), "-m", "pytest", "tests/test_ml_core.py", "-q", "--tb=short", "--basetemp", str(output / "pytest")],
                    [str(python), "-m", "app.workbench.ml.acceptance", str(output / "evidence")]):
        subprocess.run(command, cwd=root, env=env, timeout=180, check=True)
    print("Independent synthetic compute accepted; production resource isolation remains NOT_VERIFIED.")


if __name__ == "__main__":
    try:
        main()
    except (subprocess.SubprocessError, ValueError) as error:
        print(type(error).__name__, str(error), file=sys.stderr)
        raise SystemExit(1) from None
