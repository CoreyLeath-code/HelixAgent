{{- define "helixagent.name" -}}
{{- printf "%s-api" .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- define "helixagent.labels" -}}
app.kubernetes.io/name: helixagent
app.kubernetes.io/instance: {{ .Release.Name | quote }}
{{- end -}}
{{- define "helixagent.claim" -}}
{{- default (printf "%s-data" .Release.Name) .Values.persistence.existingClaim -}}
{{- end -}}
