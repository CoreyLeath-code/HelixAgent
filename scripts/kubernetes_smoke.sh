#!/usr/bin/env bash
# Only targets a disposable kind cluster with the explicit expected context.
set -euo pipefail
if [[ "$(kubectl config current-context)" != "kind-helixagent-ci" ]]; then
  echo "Refusing to operate outside the disposable kind-helixagent-ci context" >&2
  exit 1
fi
ns=helixagent-ci
chart=deploy/helm/helixagent
image_tag="${1:?Pass the local CI image tag}"
work=$(mktemp -d)
pf=""
cleanup() {
  if [[ -n "$pf" ]]; then kill "$pf" 2>/dev/null || true; wait "$pf" 2>/dev/null || true; fi
  rm -rf "$work"
}
trap cleanup EXIT
kubectl create namespace "$ns"
kubectl label namespace "$ns" pod-security.kubernetes.io/enforce=restricted
python - "$work" <<'PY'
import hashlib, json, pathlib, secrets, sys
work = pathlib.Path(sys.argv[1])
entries = []
for name, role in (("ci-client", "client"), ("ci-operator", "operator")):
    token = secrets.token_urlsafe(32)
    (work / name).write_text(token)
    entries.append({"subject": name, "role": role,
                    "sha256": hashlib.sha256(token.encode()).hexdigest()})
(work / "principals.json").write_text(json.dumps(entries))
PY
kubectl -n "$ns" create secret generic helixagent-auth --from-file=principals.json="$work/principals.json"
args=(--namespace "$ns" --set image.repository=helixagent-ci --set-string image.tag="$image_tag" --set image.pullPolicy=Never)
helm upgrade --install smoke "$chart" "${args[@]}" --wait --timeout 5m
kubectl -n "$ns" get pvc smoke-data -o json | jq -e '.status.phase == "Bound"'
kubectl -n "$ns" get deployment smoke-api -o json | jq -e '
  .spec.replicas == 1 and .spec.strategy.type == "Recreate" and
  .spec.template.spec.automountServiceAccountToken == false and
  .spec.template.spec.containers[0].securityContext.readOnlyRootFilesystem == true'
echo "Checking explicit ingress/egress policy types and deny-all egress"
kubectl -n "$ns" get networkpolicy smoke-api -o json | jq -e -f scripts/check_networkpolicy.jq
kubectl -n "$ns" exec deployment/smoke-api -- python -c 'import os; assert os.getuid()==10001; assert os.access("/app/data",os.W_OK); assert not os.path.exists("/var/run/secrets/kubernetes.io/serviceaccount/token")'
start_forward() {
  kubectl -n "$ns" port-forward service/smoke-api 18080:8000 >"$work/forward.log" 2>&1 &
  pf=$!
  for i in $(seq 1 40); do
    if curl -fsS http://127.0.0.1:18080/ready >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  cat "$work/forward.log"
  return 1
}
stop_forward() {
  kill "$pf" 2>/dev/null || true
  wait "$pf" 2>/dev/null || true
  pf=""
}
pod_uid() {
  kubectl -n "$ns" get pods -l app.kubernetes.io/instance=smoke -o json | jq -er '.items | select(length==1) | .[0].metadata.uid'
}
probe() {
  python - "$work" "$1" <<'PY'
import json, pathlib, sys, time, urllib.request, urllib.error
work = pathlib.Path(sys.argv[1])
stage = sys.argv[2]
token = (work / "ci-client").read_text()
def call(path, body=None, authenticated=True, key=None):
    headers = {"Content-Type": "application/json"}
    if authenticated:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    request = urllib.request.Request("http://127.0.0.1:18080" + path,
        data=None if body is None else json.dumps(body).encode(), headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, None
assert call("/runs/missing", authenticated=False)[0] == 401
status, run = call("/runs", {"objective": "summarize cluster health"}, key="cluster-smoke")
assert status == 202
run_id = run["id"]
if stage == "install":
    (work / "run-id").write_text(run_id)
else:
    assert (work / "run-id").read_text() == run_id
for _ in range(40):
    status, state = call("/runs/" + run_id)
    if status == 200 and state["status"] == "completed":
        assert state["owner"] == "ci-client"
        assert state["tool_calls"] == 1
        print(stage + ": persisted scoped run and idempotency verified")
        break
    time.sleep(.5)
else:
    raise AssertionError("Run did not complete")
PY
}
start_forward
probe install
before=$(pod_uid)
stop_forward
helm upgrade smoke "$chart" "${args[@]}" --set revision=upgrade --wait --timeout 5m
kubectl -n "$ns" rollout status deployment/smoke-api --timeout=5m
after=$(pod_uid)
test "$before" != "$after"
start_forward
probe upgrade
stop_forward
helm rollback smoke 1 --namespace "$ns" --wait --timeout 5m
kubectl -n "$ns" rollout status deployment/smoke-api --timeout=5m
test "$after" != "$(pod_uid)"
start_forward
probe rollback
stop_forward
echo "Disposable cluster install, upgrade and rollback succeeded"
