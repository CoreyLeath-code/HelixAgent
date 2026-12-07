#!/usr/bin/env bash
set -euo pipefail
# Cover API omission and explicit empty arrays; reject broadened policies.
fixture='{"kind":"NetworkPolicy","spec":{"podSelector":{"matchLabels":{"app.kubernetes.io/name":"helixagent","app.kubernetes.io/instance":"smoke"}},"policyTypes":["Ingress","Egress"],"ingress":[{"from":[{"podSelector":{"matchLabels":{"helixagent.io/client":"true"}}}],"ports":[{"protocol":"TCP","port":8000}]}]}}'
check() { jq -e -f scripts/check_networkpolicy.jq >/dev/null; }
printf '%s\n' "$fixture" | check
printf '%s\n' "$fixture" | jq '.spec.egress=[]' | check
printf '%s\n' "$fixture" | jq '.spec.policyTypes |= reverse' | check
for mutation in '.spec.policyTypes=["Ingress"]' '.spec.egress=[{}]' '.spec.ingress=[{}]' '.spec.podSelector={}' '.spec.egress=false'; do
  if printf '%s\n' "$fixture" | jq "$mutation" | check; then
    echo "Unsafe policy accepted: $mutation" >&2
    exit 1
  fi
done
echo "NetworkPolicy serialization and deny-rule contract passed"
