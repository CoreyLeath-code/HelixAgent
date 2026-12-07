# Kubernetes omits empty optional arrays on serialization. Require explicit
# policy types as well as absence of any egress allow rule.
.kind == "NetworkPolicy" and
(.spec.policyTypes | sort) == ["Egress", "Ingress"] and
(.spec.egress == null or .spec.egress == []) and
.spec.podSelector.matchLabels == {
  "app.kubernetes.io/name": "helixagent",
  "app.kubernetes.io/instance": "smoke"
} and
.spec.ingress == [{
  "from": [{"podSelector": {"matchLabels": {"helixagent.io/client": "true"}}}],
  "ports": [{"protocol": "TCP", "port": 8000}]
}]
