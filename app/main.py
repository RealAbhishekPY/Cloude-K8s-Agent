import os
import json
import logging
from anthropic import Anthropic
from kubernetes import client, config
from kubernetes.client.rest import ApiException
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="Claude K8s Agent", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Init Anthropic client
claude = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])

# Load Kubernetes config (in-cluster or local fallback)
try:
    config.load_incluster_config()
    logger.info("Loaded in-cluster Kubernetes config")
except config.ConfigException:
    config.load_kube_config()
    logger.info("Loaded local kubeconfig (development mode)")

v1 = client.CoreV1Api()
apps_v1 = client.AppsV1Api()
batch_v1 = client.BatchV1Api()


# ── Kubernetes helper functions ──────────────────────────────────────────────

def list_pods(namespace: str = "default") -> dict:
    try:
        pods = v1.list_namespaced_pod(namespace)
        result = []
        for p in pods.items:
            result.append({
                "name": p.metadata.name,
                "namespace": p.metadata.namespace,
                "status": p.status.phase,
                "ready": all(
                    cs.ready for cs in (p.status.container_statuses or [])
                ),
                "restarts": sum(
                    cs.restart_count for cs in (p.status.container_statuses or [])
                ),
                "node": p.spec.node_name,
                "age": str(p.metadata.creation_timestamp),
            })
        return {"pods": result, "count": len(result)}
    except ApiException as e:
        return {"error": str(e)}


def list_deployments(namespace: str = "default") -> dict:
    try:
        deps = apps_v1.list_namespaced_deployment(namespace)
        result = []
        for d in deps.items:
            result.append({
                "name": d.metadata.name,
                "namespace": d.metadata.namespace,
                "replicas": d.spec.replicas,
                "ready_replicas": d.status.ready_replicas or 0,
                "available_replicas": d.status.available_replicas or 0,
                "age": str(d.metadata.creation_timestamp),
            })
        return {"deployments": result, "count": len(result)}
    except ApiException as e:
        return {"error": str(e)}


def list_services(namespace: str = "default") -> dict:
    try:
        svcs = v1.list_namespaced_service(namespace)
        result = []
        for s in svcs.items:
            result.append({
                "name": s.metadata.name,
                "namespace": s.metadata.namespace,
                "type": s.spec.type,
                "cluster_ip": s.spec.cluster_ip,
                "ports": [
                    {"port": p.port, "protocol": p.protocol, "node_port": p.node_port}
                    for p in (s.spec.ports or [])
                ],
            })
        return {"services": result, "count": len(result)}
    except ApiException as e:
        return {"error": str(e)}


def list_namespaces() -> dict:
    try:
        ns = v1.list_namespace()
        return {
            "namespaces": [n.metadata.name for n in ns.items],
            "count": len(ns.items),
        }
    except ApiException as e:
        return {"error": str(e)}


def get_pod_logs(pod_name: str, namespace: str = "default", tail_lines: int = 50) -> dict:
    try:
        logs = v1.read_namespaced_pod_log(
            name=pod_name,
            namespace=namespace,
            tail_lines=tail_lines,
        )
        return {"pod": pod_name, "namespace": namespace, "logs": logs}
    except ApiException as e:
        return {"error": str(e)}


def scale_deployment(deployment_name: str, replicas: int, namespace: str = "default") -> dict:
    try:
        body = {"spec": {"replicas": replicas}}
        apps_v1.patch_namespaced_deployment_scale(
            name=deployment_name,
            namespace=namespace,
            body=body,
        )
        return {
            "success": True,
            "deployment": deployment_name,
            "namespace": namespace,
            "new_replicas": replicas,
        }
    except ApiException as e:
        return {"error": str(e)}


def describe_pod(pod_name: str, namespace: str = "default") -> dict:
    try:
        pod = v1.read_namespaced_pod(name=pod_name, namespace=namespace)
        containers = []
        for c in pod.spec.containers:
            containers.append({
                "name": c.name,
                "image": c.image,
                "ports": [p.container_port for p in (c.ports or [])],
                "resources": {
                    "requests": (c.resources.requests if c.resources else {}),
                    "limits": (c.resources.limits if c.resources else {}),
                },
            })
        return {
            "name": pod.metadata.name,
            "namespace": pod.metadata.namespace,
            "status": pod.status.phase,
            "node": pod.spec.node_name,
            "ip": pod.status.pod_ip,
            "containers": containers,
            "labels": pod.metadata.labels,
            "created": str(pod.metadata.creation_timestamp),
        }
    except ApiException as e:
        return {"error": str(e)}


def get_cluster_info() -> dict:
    try:
        nodes = v1.list_node()
        ns = v1.list_namespace()
        all_pods = v1.list_pod_for_all_namespaces()
        running = sum(1 for p in all_pods.items if p.status.phase == "Running")
        return {
            "nodes": len(nodes.items),
            "namespaces": len(ns.items),
            "total_pods": len(all_pods.items),
            "running_pods": running,
        }
    except ApiException as e:
        return {"error": str(e)}


# ── Tool definitions for Claude ──────────────────────────────────────────────

TOOLS = [
    {
        "name": "list_pods",
        "description": "List all pods in a Kubernetes namespace with their status, readiness, and restart count.",
        "input_schema": {
            "type": "object",
            "properties": {
                "namespace": {
                    "type": "string",
                    "description": "Kubernetes namespace (default: 'default')",
                    "default": "default",
                }
            },
        },
    },
    {
        "name": "list_deployments",
        "description": "List all deployments in a namespace with replica counts and availability.",
        "input_schema": {
            "type": "object",
            "properties": {
                "namespace": {
                    "type": "string",
                    "description": "Kubernetes namespace (default: 'default')",
                    "default": "default",
                }
            },
        },
    },
    {
        "name": "list_services",
        "description": "List all services in a namespace with their type, cluster IP, and ports.",
        "input_schema": {
            "type": "object",
            "properties": {
                "namespace": {
                    "type": "string",
                    "description": "Kubernetes namespace (default: 'default')",
                    "default": "default",
                }
            },
        },
    },
    {
        "name": "list_namespaces",
        "description": "List all namespaces in the Kubernetes cluster.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_pod_logs",
        "description": "Fetch recent logs from a specific pod.",
        "input_schema": {
            "type": "object",
            "required": ["pod_name"],
            "properties": {
                "pod_name": {"type": "string", "description": "Name of the pod"},
                "namespace": {
                    "type": "string",
                    "description": "Kubernetes namespace",
                    "default": "default",
                },
                "tail_lines": {
                    "type": "integer",
                    "description": "Number of log lines to return (default: 50)",
                    "default": 50,
                },
            },
        },
    },
    {
        "name": "scale_deployment",
        "description": "Scale a deployment to a specified number of replicas.",
        "input_schema": {
            "type": "object",
            "required": ["deployment_name", "replicas"],
            "properties": {
                "deployment_name": {
                    "type": "string",
                    "description": "Name of the deployment to scale",
                },
                "replicas": {
                    "type": "integer",
                    "description": "Desired number of replicas",
                },
                "namespace": {
                    "type": "string",
                    "description": "Kubernetes namespace",
                    "default": "default",
                },
            },
        },
    },
    {
        "name": "describe_pod",
        "description": "Get detailed information about a specific pod including containers, resources, labels, and IP.",
        "input_schema": {
            "type": "object",
            "required": ["pod_name"],
            "properties": {
                "pod_name": {"type": "string", "description": "Name of the pod"},
                "namespace": {
                    "type": "string",
                    "description": "Kubernetes namespace",
                    "default": "default",
                },
            },
        },
    },
    {
        "name": "get_cluster_info",
        "description": "Get a high-level summary of the cluster: node count, namespace count, and pod statistics.",
        "input_schema": {"type": "object", "properties": {}},
    },
]

# ── Tool dispatcher ──────────────────────────────────────────────────────────

def dispatch_tool(name: str, inputs: dict) -> str:
    handlers = {
        "list_pods": lambda i: list_pods(i.get("namespace", "default")),
        "list_deployments": lambda i: list_deployments(i.get("namespace", "default")),
        "list_services": lambda i: list_services(i.get("namespace", "default")),
        "list_namespaces": lambda i: list_namespaces(),
        "get_pod_logs": lambda i: get_pod_logs(
            i["pod_name"], i.get("namespace", "default"), i.get("tail_lines", 50)
        ),
        "scale_deployment": lambda i: scale_deployment(
            i["deployment_name"], i["replicas"], i.get("namespace", "default")
        ),
        "describe_pod": lambda i: describe_pod(
            i["pod_name"], i.get("namespace", "default")
        ),
        "get_cluster_info": lambda i: get_cluster_info(),
    }
    handler = handlers.get(name)
    if not handler:
        return json.dumps({"error": f"Unknown tool: {name}"})
    result = handler(inputs)
    return json.dumps(result, indent=2)


# ── API models & endpoints ───────────────────────────────────────────────────

class Query(BaseModel):
    question: str
    system_prompt: str = (
        "You are an expert Kubernetes assistant with direct access to a Minikube cluster. "
        "Use the provided tools to answer questions about the cluster accurately. "
        "Always use tools to fetch live data rather than guessing. "
        "Be concise and clear in your responses."
    )


@app.get("/health")
async def health():
    return {"status": "ok", "service": "claude-k8s-agent"}


@app.get("/cluster/info")
async def cluster_info():
    return get_cluster_info()


@app.post("/ask")
async def ask_agent(query: Query):
    messages = [{"role": "user", "content": query.question}]
    logger.info(f"Query: {query.question}")

    max_iterations = 10
    iteration = 0

    while iteration < max_iterations:
        iteration += 1
        response = claude.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2048,
            system=query.system_prompt,
            tools=TOOLS,
            messages=messages,
        )

        logger.info(f"Iteration {iteration} — stop_reason: {response.stop_reason}")

        if response.stop_reason == "end_turn":
            text_blocks = [b.text for b in response.content if b.type == "text"]
            return {"answer": "\n".join(text_blocks), "iterations": iteration}

        if response.stop_reason == "tool_use":
            # Append assistant message
            messages.append({"role": "assistant", "content": response.content})

            # Process all tool calls in this response
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    logger.info(f"Tool call: {block.name} | inputs: {block.input}")
                    result = dispatch_tool(block.name, block.input)
                    logger.info(f"Tool result: {result[:200]}...")
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": result,
                    })

            messages.append({"role": "user", "content": tool_results})
        else:
            # Unexpected stop reason
            raise HTTPException(
                status_code=500,
                detail=f"Unexpected stop_reason: {response.stop_reason}",
            )

    raise HTTPException(status_code=500, detail="Agent exceeded max iterations")
