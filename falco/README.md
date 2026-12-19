# Falco eBPF pilot

Argo CD manages the Falco Helm release. [Ansible](https://github.com/Shion1305/ansible-k8s-infra/issues/96) checks the pilot worker’s kernel and manages its opt-in label. The DaemonSet targets one Linux amd64 worker and uses the modern eBPF driver. Falco records detections without blocking workloads.

The sensor uses a service account with token mounting disabled and no Kubernetes RBAC grants. The pinned chart mounts `/run/containerd` from the worker so Falco can enrich syscalls with container metadata. Access to the CRI socket is sensitive, so review that mount and the eBPF capabilities before syncing.

## Activate after both PRs are reviewed and merged

Run the preflight and opt in from the Ansible repository with the usual inventory access.

```sh
uv run --locked ansible-playbook -i inventory.yml falco-pilot-node.yml --limit s2605 --check
uv run --locked ansible-playbook -i inventory.yml falco-pilot-node.yml --limit s2605 -e falco_pilot_action=enable
```

Manually sync the `falco` Application in Argo CD. Check that the DaemonSet has one desired and one ready pod, that the Falco container starts the modern eBPF probe, and that Prometheus scrapes the sensor.

```sh
kubectl -n falco rollout status daemonset/falco --timeout=3m
kubectl -n falco get daemonset/falco -o wide
kubectl -n falco logs daemonset/falco -c falco --tail=100
```

## Verify the notification path

After the Argo CD sync, wait for the shared PagerDuty integration key to sync into `falco` via External Secrets. Confirm that Alertmanager lists the `falco/falco-pilot/pagerduty` receiver before triggering a test incident.

```sh
kubectl -n falco wait --for=create externalsecret/pagerduty-events --timeout=2m
kubectl -n falco wait --for=condition=Ready externalsecret/pagerduty-events --timeout=2m
```

Use a disposable namespace and a tokenless pod on the labeled worker. The smoke-test pod tolerates the worker’s cordon so the cordon can stay in place.

```sh
kubectl create namespace falco-smoke
kubectl -n falco-smoke apply -f - <<'EOF'
apiVersion: v1
kind: Pod
metadata:
  name: falco-smoke
spec:
  automountServiceAccountToken: false
  nodeSelector:
    node-restriction.kubernetes.io/falco-pilot: "true"
  tolerations:
    - key: node.kubernetes.io/unschedulable
      operator: Exists
      effect: NoSchedule
  containers:
    - name: smoke
      image: busybox:1.37.0
      command: ["sleep", "600"]
EOF
kubectl -n falco-smoke wait --for=condition=Ready pod/falco-smoke --timeout=2m
kubectl -n falco-smoke exec -it falco-smoke -- sh -c 'printf "Falco pilot\n"'
```

Look for `Terminal shell in container` in the Falco logs. If this is the first match since startup, wait until Prometheus has scraped its counter and run the shell command again so Prometheus can measure the increase. Verify that `FalcoPilotContainerShell` triggers a PagerDuty incident and that PagerDuty resolves it after the alert clears. Delete the `falco-smoke` namespace when finished. Before expanding, review sensor CPU and memory, event drops, and alert volume during normal use. Run a native kernel probe and repeat the smoke test on an arm64 worker before adding arm64 coverage.

## Stop the pilot

Remove the opt-in label through Ansible. Check that the DaemonSet has zero desired pods and that the sensor pod terminates. To remove the deployment resources, revert the reviewed GitOps change and prune through Argo CD.

```sh
uv run --locked ansible-playbook -i inventory.yml falco-pilot-node.yml --limit s2605 -e falco_pilot_action=disable
kubectl -n falco get daemonset/falco
```
