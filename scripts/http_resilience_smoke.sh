#!/usr/bin/env bash
# Disposable local container only. Unique resources; never mounts a host database.
set -euo pipefail
image="${1:?Pass the candidate image}"
out="${2:?Pass evidence directory}"
mkdir -p "$out"
work=$(mktemp -d)
name="helix-http-$RANDOM-$$"
volume="$name-data"
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$volume" >/dev/null 2>&1 || true
  rm -rf "$work"
}
trap cleanup EXIT
python - "$work" <<'PY'
import hashlib, json, pathlib, secrets, sys
work = pathlib.Path(sys.argv[1])
entries = []
for subject, role in (("benchmark-client", "client"), ("benchmark-operator", "operator")):
    token = secrets.token_urlsafe(32)
    if role == "client":
        (work / "token").write_text(token)
    entries.append({"subject": subject, "role": role,
                    "sha256": hashlib.sha256(token.encode()).hexdigest()})
(work / "env").write_text("HELIXAGENT_API_MODE=scoped\nHELIXAGENT_PRINCIPALS_JSON="
    + json.dumps(entries, separators=(",", ":")) + "\nHELIXAGENT_TOOL_WORKERS=4\nHELIXAGENT_API_CAPACITY=8\n")
PY
docker volume create "$volume" >/dev/null
start_container() {
  docker run -d --name "$name" --cpus 2 --memory 1g --pids-limit 128 \
    --env-file "$work/env" -v "$volume:/app/data" \
    -p 127.0.0.1:18082:8000 "$image" >/dev/null
  for attempt in {1..60}; do
    if curl -fsS http://127.0.0.1:18082/ready >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  docker logs "$name"
  return 1
}
start_container
docker image inspect --format '{{.Id}}' "$image" > "$out/image-id.txt"
python -m benchmarks.http_workload --token-file "$work/token" --output "$out/workload.json"
docker stats --no-stream --format '{{json .}}' "$name" > "$out/post-workload-stats.json"
# Kill rather than graceful stop. SQLite data is retained in the named volume.
docker kill "$name" >/dev/null
docker rm "$name" >/dev/null
start_container
python -m benchmarks.http_workload --token-file "$work/token" \
  --verify-restart "$out/workload.json" --output "$out/restart.json"
