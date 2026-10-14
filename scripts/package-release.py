"""Allowlisted source archive; excludes credentials, databases, dependencies and logs."""
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {"node_modules", ".next", "dist", ".git", ".vercel", "__pycache__", ".pgdata-llm"}


def filter_file(info):
    parts = Path(info.name).parts
    name = Path(info.name).name
    if any(part in EXCLUDED for part in parts) or name.endswith((".local.txt", ".log", ".pyc")):
        return None
    if name.startswith(".env") and not name.endswith(".example"):
        return None
    if "credentials" in name.lower() and name.endswith(".json"):
        return None
    return info


def main():
    target = ROOT / "data" / "office-release.tgz"
    with tarfile.open(target, "w:gz") as archive:
        for name in ["app", "console", "docs", "scripts", "tests", "deploy", "Dockerfile", "Dockerfile.console",
                     "compose.backend.yaml", "compose.office.yaml", "compose.frontend-fallback.yaml", "Caddyfile.backend", "requirements.production.lock", "pyproject.toml", "README.md"]:
            archive.add(ROOT / name, arcname=name, filter=filter_file)
    with tarfile.open(target) as archive:
        assert not any(name.endswith(".local.txt") or "/node_modules/" in name for name in archive.getnames())
    print(f"Source archive prepared: {target.stat().st_size} bytes")


if __name__ == "__main__":
    main()
