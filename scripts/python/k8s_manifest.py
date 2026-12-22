#!/usr/bin/env python3
"""k8s_manifest.py — scaffold Kubernetes manifests matching repo style.

Generates a single manifest (or several with --all) for common kinds,
following the conventions in k8s/02-deployment.yaml: app.kubernetes.io
labels, securityContext, probes, resource requests/limits.

Output goes to stdout by default; use -o to write a file. Pipe to
kubectl apply -f - or save and run scripts/python/validate_manifests.py.

Usage:
    # Deployment + Service + ConfigMap bundle for a new service
    python3 scripts/python/k8s_manifest.py bundle \
        --name billing \
        --image 123456789012.dkr.ecr.us-east-1.amazonaws.com/billing:v1 \
        --port 8080 --replicas 2 -o k8s/billing.yaml

    # Single resource to stdout
    python3 scripts/python/k8s_manifest.py deployment \
        --name my-worker --image worker:latest --command /app/worker

    python3 scripts/python/k8s_manifest.py service \
        --name my-app --port 80 --target-port 8080 --type NodePort

Kinds: deployment service configmap secret ingress hpa pdb bundle
Env fallbacks: none — all options are CLI flags.
"""

from __future__ import annotations

import argparse
import sys

import yaml

API_VERSIONS = {
    "deployment": "apps/v1",
    "service": "v1",
    "configmap": "v1",
    "secret": "v1",
    "ingress": "networking.k8s.io/v1",
    "hpa": "autoscaling/v2",
    "pdb": "policy/v1",
}


def labels(name: str, component: str = "backend") -> dict:
    return {
        "app.kubernetes.io/name": name,
        "app.kubernetes.io/component": component,
        "app.kubernetes.io/part-of": name,
    }


def http_probe(path: str, port: str, initial: int, period: int) -> dict:
    return {
        "httpGet": {"path": path, "port": port},
        "initialDelaySeconds": initial,
        "periodSeconds": period,
        "timeoutSeconds": 3,
        "failureThreshold": 3,
    }


def make_deployment(args) -> dict:
    port = {"name": "http", "containerPort": args.port, "protocol": "TCP"}
    container = {
        "name": args.name,
        "image": args.image,
        "imagePullPolicy": "IfNotPresent",
        "ports": [port],
        "resources": {
            "requests": {"cpu": args.cpu_req, "memory": args.mem_req},
            "limits": {"cpu": args.cpu_lim, "memory": args.mem_lim},
        },
        "securityContext": {
            "allowPrivilegeEscalation": False,
            "readOnlyRootFilesystem": True,
            "capabilities": {"drop": ["ALL"]},
        },
        "readinessProbe": http_probe(
            "/readyz", "http", args.probe_delay, args.probe_period
        ),
        "livenessProbe": http_probe(
            "/healthz", "http", args.probe_delay + 10, args.probe_period
        ),
        "volumeMounts": [{"name": "tmp-dir", "mountPath": "/tmp"}],
    }
    if args.command:
        container["command"] = args.command.split()
    pod_spec = {
        "containers": [container],
        "securityContext": {
            "runAsNonRoot": True,
            "runAsUser": args.uid,
            "runAsGroup": args.uid,
            "fsGroup": args.uid,
            "seccompProfile": {"type": "RuntimeDefault"},
        },
        "terminationGracePeriodSeconds": 30,
        "volumes": [{"name": "tmp-dir", "emptyDir": {"sizeLimit": "128Mi"}}],
    }
    if args.service_account:
        pod_spec["serviceAccountName"] = args.service_account
    return {
        "apiVersion": API_VERSIONS["deployment"],
        "kind": "Deployment",
        "metadata": {"name": args.name, "labels": labels(args.name)},
        "spec": {
            "replicas": args.replicas,
            "revisionHistoryLimit": 5,
            "strategy": {
                "type": "RollingUpdate",
                "rollingUpdate": {"maxSurge": "25%", "maxUnavailable": 0},
            },
            "selector": {"matchLabels": {"app.kubernetes.io/name": args.name}},
            "template": {
                "metadata": {
                    "labels": labels(args.name),
                    "annotations": {
                        "prometheus.io/scrape": "true",
                        "prometheus.io/port": str(args.port),
                        "prometheus.io/path": "/metrics",
                    },
                },
                "spec": pod_spec,
            },
        },
    }


def make_service(args) -> dict:
    svc = {
        "apiVersion": "v1",
        "kind": "Service",
        "metadata": {"name": args.name, "labels": labels(args.name)},
        "spec": {
            "type": args.type,
            "selector": {"app.kubernetes.io/name": args.name},
            "ports": [
                {
                    "name": "http",
                    "port": args.port,
                    "targetPort": getattr(args, "target_port", None)
                    or args.port,
                    "protocol": "TCP",
                }
            ],
        },
    }
    if args.type == "LoadBalancer":
        svc["spec"]["loadBalancerClass"] = (
            args.lb_class or "service.k8s.aws/nlb"
        )
    return svc


def make_configmap(args) -> dict:
    data = {}
    for item in args.from_env or []:
        key, _, value = item.partition("=")
        if not value:
            raise SystemExit(f"--from-env expects KEY=VALUE, got {item!r}")
        data[key] = value
    return {
        "apiVersion": "v1",
        "kind": "ConfigMap",
        "metadata": {
            "name": f"{args.name}-config",
            "labels": labels(args.name),
        },
        "data": data or {"placeholder": "true"},
    }


def make_secret(args) -> dict:
    data = {}
    for item in args.from_env or []:
        key, _, value = item.partition("=")
        if not value:
            raise SystemExit(f"--from-env expects KEY=VALUE, got {item!r}")
        data[key] = value
    return {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {
            "name": f"{args.name}-secrets",
            "labels": labels(args.name),
        },
        "type": args.secret_type,
        "stringData": data or {"placeholder": "CHANGE_ME"},
    }


def make_ingress(args) -> dict:
    return {
        "apiVersion": API_VERSIONS["ingress"],
        "kind": "Ingress",
        "metadata": {
            "name": args.name,
            "labels": labels(args.name),
            "annotations": {
                "cert-manager.io/cluster-issuer": args.cluster_issuer,
            },
        },
        "spec": {
            "ingressClassName": args.ingress_class,
            "tls": [
                {
                    "hosts": [args.host],
                    "secretName": f"{args.name}-tls",
                }
            ],
            "rules": [
                {
                    "host": args.host,
                    "http": {
                        "paths": [
                            {
                                "path": "/",
                                "pathType": "Prefix",
                                "backend": {
                                    "service": {
                                        "name": getattr(args, "service", None)
                                        or args.name,
                                        "port": {
                                            "number": args.port,
                                        },
                                    }
                                },
                            }
                        ]
                    },
                }
            ],
        },
    }


def make_hpa(args) -> dict:
    return {
        "apiVersion": API_VERSIONS["hpa"],
        "kind": "HorizontalPodAutoscaler",
        "metadata": {"name": args.name, "labels": labels(args.name)},
        "spec": {
            "scaleTargetRef": {
                "apiVersion": "apps/v1",
                "kind": "Deployment",
                "name": getattr(args, "target", None) or args.name,
            },
            "minReplicas": args.min_replicas,
            "maxReplicas": args.max_replicas,
            "metrics": [
                {
                    "type": "Resource",
                    "resource": {
                        "name": "cpu",
                        "target": {
                            "type": "Utilization",
                            "averageUtilization": args.cpu_target,
                        },
                    },
                }
            ],
        },
    }


def make_pdb(args) -> dict:
    return {
        "apiVersion": API_VERSIONS["pdb"],
        "kind": "PodDisruptionBudget",
        "metadata": {"name": args.name, "labels": labels(args.name)},
        "spec": {
            "minAvailable": args.min_available,
            "selector": {"matchLabels": {"app.kubernetes.io/name": args.name}},
        },
    }


def make_bundle(args) -> list[dict]:
    """Deployment + Service + ConfigMap + optional Secret/Ingress/HPA/PDB."""
    docs = [
        make_configmap(args),
        make_deployment(args),
        make_service(args),
    ]
    if args.secret_env:
        a = argparse.Namespace(**vars(args))
        a.from_env = args.secret_env
        a.secret_type = "Opaque"
        docs.append(make_secret(a))
    if args.host:
        docs.append(make_ingress(args))
    if args.max_replicas:
        docs.append(make_hpa(args))
    if args.min_available:
        docs.append(make_pdb(args))
    return docs


def emit(docs: list[dict], output: str | None) -> None:
    text = yaml.safe_dump_all(
        docs, sort_keys=False, default_flow_style=False, width=100
    )
    if output:
        with open(output, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote {output} ({len(docs)} doc(s))")
    else:
        sys.stdout.write(text)


def add_common(p: argparse.ArgumentParser) -> None:
    p.add_argument("--name", required=True, help="resource/app name")
    p.add_argument("--namespace", default=None, help="target namespace")
    p.add_argument("-o", "--output", default=None, help="output file")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="kind", required=True)

    for kind in ("deployment", "service", "configmap", "secret",
                 "ingress", "hpa", "pdb", "bundle"):
        sp = sub.add_parser(kind)
        add_common(sp)

    d = sub.choices["deployment"]
    d.add_argument("--image", required=True)
    d.add_argument("--port", type=int, default=8080)
    d.add_argument("--replicas", type=int, default=2)
    d.add_argument("--command", default=None, help="container command")
    d.add_argument("--service-account", default=None)
    d.add_argument("--cpu-req", default="100m")
    d.add_argument("--mem-req", default="128Mi")
    d.add_argument("--cpu-lim", default="500m")
    d.add_argument("--mem-lim", default="512Mi")
    d.add_argument("--uid", type=int, default=10001)
    d.add_argument("--probe-delay", type=int, default=5)
    d.add_argument("--probe-period", type=int, default=10)

    s = sub.choices["service"]
    s.add_argument("--port", type=int, default=80)
    s.add_argument("--target-port", type=int, default=None)
    s.add_argument("--type", default="ClusterIP",
                   choices=["ClusterIP", "NodePort", "LoadBalancer"])
    s.add_argument("--lb-class", default=None)

    for kind in ("configmap", "secret"):
        sp = sub.choices[kind]
        sp.add_argument("--from-env", action="append", default=None,
                        help="KEY=VALUE (repeatable)")
    sub.choices["secret"].add_argument(
        "--secret-type", default="Opaque",
        choices=["Opaque", "kubernetes.io/tls", "kubernetes.io/basic-auth"],
    )

    i = sub.choices["ingress"]
    i.add_argument("--host", required=True)
    i.add_argument("--port", type=int, default=80)
    i.add_argument("--service", default=None, help="backend service name")
    i.add_argument("--ingress-class", default="nginx")
    i.add_argument("--cluster-issuer", default="letsencrypt-prod")

    h = sub.choices["hpa"]
    h.add_argument("--target", default=None, help="deployment name")
    h.add_argument("--min-replicas", type=int, default=2)
    h.add_argument("--max-replicas", type=int, default=10)
    h.add_argument("--cpu-target", type=int, default=70)

    pb = sub.choices["pdb"]
    pb.add_argument("--min-available", default="50%")

    b = sub.choices["bundle"]
    b.add_argument("--image", required=True)
    b.add_argument("--port", type=int, default=8080)
    b.add_argument("--replicas", type=int, default=2)
    b.add_argument("--command", default=None)
    b.add_argument("--service-account", default=None)
    b.add_argument("--cpu-req", default="100m")
    b.add_argument("--mem-req", default="128Mi")
    b.add_argument("--cpu-lim", default="500m")
    b.add_argument("--mem-lim", default="512Mi")
    b.add_argument("--uid", type=int, default=10001)
    b.add_argument("--probe-delay", type=int, default=5)
    b.add_argument("--probe-period", type=int, default=10)
    b.add_argument("--type", default="ClusterIP",
                   choices=["ClusterIP", "NodePort", "LoadBalancer"])
    b.add_argument("--lb-class", default=None)
    b.add_argument("--from-env", action="append", default=None,
                   help="ConfigMap KEY=VALUE (repeatable)")
    b.add_argument("--secret-env", action="append", default=None,
                   help="Secret KEY=VALUE (repeatable)")
    b.add_argument("--host", default=None, help="add Ingress for this host")
    b.add_argument("--ingress-class", default="nginx")
    b.add_argument("--cluster-issuer", default="letsencrypt-prod")
    b.add_argument("--max-replicas", type=int, default=0,
                   help="add HPA with this max (>0 enables)")
    b.add_argument("--min-replicas", type=int, default=2)
    b.add_argument("--cpu-target", type=int, default=70)
    b.add_argument("--min-available", default=None,
                   help="add PDB with this value")

    args = p.parse_args()

    docs = make_bundle(args) if args.kind == "bundle" else [
        {
            "deployment": make_deployment,
            "service": make_service,
            "configmap": make_configmap,
            "secret": make_secret,
            "ingress": make_ingress,
            "hpa": make_hpa,
            "pdb": make_pdb,
        }[args.kind](args)
    ]

    if args.namespace:
        for doc in docs:
            doc.setdefault("metadata", {})["namespace"] = args.namespace

    try:
        emit(docs, args.output)
    except yaml.YAMLError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
