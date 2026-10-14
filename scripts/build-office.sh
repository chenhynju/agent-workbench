#!/bin/sh
set -eu
cd /opt/agent-workbench/releases/20261013-office1
docker compose --parallel 1 --env-file /opt/agent-workbench/shared/.env.production -f compose.backend.yaml -f compose.office.yaml build --build-arg PIP_INDEX_URL=https://pypi.org/simple execution-migrate execution-api worker console-migrate console-api
touch /opt/agent-workbench/shared/office-build-complete
