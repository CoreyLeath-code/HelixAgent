# Kubernetes reference deployment

Use `deploy/helm/helixagent` for the v1.2.0 candidate. The historical
`helm/` and `infra/helm/agentic-ai-assistant/` examples are not supported
deployment paths. Do not apply their raw manifests.

## Design

One Deployment replica and one Uvicorn worker, Recreate upgrades, a retained
ReadWriteOnce PVC for the database, WAL and ownership locks, non-root uid/gid
10001, restricted pod security, read-only root filesystem, writable bounded
temporary volume, no service account token, resource requests and limits,
startup/liveness/readiness probes and ClusterIP only.

The chart uses scoped authentication with an existing Kubernetes Secret
containing the key `principals.json` (the named-principal JSON configuration
described in the roadmap). Supply that file from your secret manager; never
commit credentials or put them in Helm values. Missing Secret prevents startup;
invalid configuration rejects protected requests. Probes do not authenticate.

Ingress policy permits port 8000 only from same-namespace pods explicitly
labeled `helixagent.io/client=true`; egress is denied. Enforce namespace/RBAC
boundaries so untrusted users cannot self-label pods. A policy-capable CNI is
required. Web search and Firehose require a separately reviewed egress policy;
the default chart does not provide those connections. No ingress controller
or public load balancer is created. HTTP is plaintext inside the pod network;
terminate TLS at a trusted, restricted proxy and use mTLS or encrypted
network transport as required. The chart itself does not implement TLS.

## Install and operate

In a dedicated namespace with restricted Pod Security, create the Secret
from a protected file, then install only a published version or a locally
built candidate image. Example after v1.2.0 is published:

```bash
kubectl create namespace helixagent
kubectl label namespace helixagent pod-security.kubernetes.io/enforce=restricted
kubectl -n helixagent create secret generic helixagent-auth --from-file=principals.json=/secure/path/principals.json
helm upgrade --install helix deploy/helm/helixagent -n helixagent --wait --timeout 5m
kubectl -n helixagent port-forward svc/helix-api 8000:8000
```

Use port-forward only for trusted administration. For production-like
operation require a dedicated, local-lock-compatible storage class and
verify fsGroup support, PV reclaim policy, backups, restore and encryption.
The chart supports an existing PVC; do not reuse it across releases. The
managed PVC is marked keep on Helm uninstall; review and manage it separately.
Never force-delete a live pod, scale manually, use HPA, share the volume
between replicas, or run other executors on it. RWO is not an exclusive-pod
lock. A Recreate rollout is downtime by design. Rollback is supported only
between schema-compatible versions; take a verified backup before upgrades.
Never roll back to software that does not understand the current schema.

## Evidence

Enterprise CI lints the chart, rejects replica overrides and latest tags,
builds the candidate image and loads it into a disposable kind cluster.
The smoke script creates a restricted namespace and synthetic named credentials,
checks PVC binding, security configuration and readiness, submits a scoped
idempotent run, upgrades the chart to replace the pod and rolls back, asserting
the same run and tool count survive both replacements. It uploads manifest and
cluster evidence. Run it only against the named disposable kind context.

kind's default networking does not prove NetworkPolicy enforcement. The test
checks the policy object, not packet denial, TLS, EKS, cloud volume behavior,
node failover or production availability. It does not constitute HA validation.
