# Tetragon monitor-only canary

This canary compares Tetragon with the Falco pilot and Hubble under [the runtime sensor selection plan](https://github.com/Shion1305/k8s-GitOps/issues/556). Falco remains the PagerDuty source during the comparison. The Tetragon policy defines no enforcement actions.

Argo CD manages the pinned Helm chart and CRDs. Ansible manages the separate Tetragon opt-in label. The chart runs one agent on the labeled Linux amd64 worker and uses host networking, host mounts, API read permissions, and a privileged bpffs init container. The main agent uses capabilities and runs with privileged mode disabled. The metrics and health listeners use host ports 2112 and 6789. The event gRPC socket stays local to the worker. JSON export is filtered to the canary namespace, rate-limited, and rotated. The canary workloads use a separate namespace with restricted pod security and no mounted API tokens.

## Activate after review

Run the Ansible checks from the infrastructure repository and confirm the containment controls in the selection issue before opting in. The node can stay cordoned.

```sh
uv run --locked ansible-playbook -i inventory.yml tetragon-pilot-node.yml --limit s2605 --check
uv run --locked ansible-playbook -i inventory.yml tetragon-pilot-node.yml --limit s2605 -e tetragon_pilot_action=enable
```

Manually sync the `tetragon` Application in Argo CD. Check that the DaemonSet has one ready pod, Prometheus scrapes it, and the policy reports `monitor_only`.

```sh
kubectl -n tetragon rollout status daemonset/tetragon --timeout=3m
kubectl -n tetragon get daemonset/tetragon
kubectl -n tetragon exec daemonset/tetragon -c tetragon -- tetra tracingpolicy list
```

## Compare detections

Run from the GitOps checkout after the policy is loaded.

```sh
kubectl apply -f tetragon/smoke/fixtures.yaml
kubectl -n tetragon-canary wait --for=condition=Ready pod/tetragon-canary-client pod/tetragon-canary-target --timeout=2m
kubectl -n tetragon-canary exec -it tetragon-canary-client -- sh -c '
  cat /tmp/tetragon-canary/marker
  wget -q -O - http://tetragon-canary-target:8080/hostname
'
kubectl -n tetragon logs daemonset/tetragon -c export-stdout --since=5m
kubectl delete -f tetragon/smoke/fixtures.yaml
```

Confirm that Tetragon records the shell, the synthetic file access, and the process responsible for the TCP connection. Compare Falco’s shell event and the corresponding Hubble flow using pod identity and time. Note which data each sensor provides. Track event drops, CPU and memory, alert noise, and effects on storage and build workloads before deciding whether to expand.

## Stop the canary

```sh
uv run --locked ansible-playbook -i inventory.yml tetragon-pilot-node.yml --limit s2605 -e tetragon_pilot_action=disable
kubectl -n tetragon get daemonset/tetragon
```

Confirm the DaemonSet has zero desired pods and that the Falco sensor stays healthy. The chart’s bounded host event files can remain after the agent stops, so include their retention in any later decommissioning review.
