# Claude K8s Agent 🤖

A Claude-powered AI agent that runs inside your Minikube cluster and can inspect and manage Kubernetes resources through natural language.

## Features

- 🔍 **List & describe** pods, deployments, services, namespaces
- 📋 **Fetch pod logs** in real time
- ⚖️ **Scale deployments** by replicas
- 📊 **Cluster summary** with node and pod stats
- 🔐 **RBAC-secured** with least-privilege ServiceAccount
- 🔄 **Agentic loop** — Claude calls multiple tools per query automatically

---

## Prerequisites

| Tool | Install |
|------|---------|
| Docker | https://docs.docker.com/get-docker/ |
| Minikube | https://minikube.sigs.k8s.io/docs/start/ |
| kubectl | https://kubernetes.io/docs/tasks/tools/ |
| Python 3.10+ | https://python.org |

---

## Quick Start

### 1. Add your Anthropic API key

Edit `k8s/secret.yaml` and replace `sk-ant-YOUR_API_KEY_HERE` with your real key.

Get a key at: https://console.anthropic.com/settings/keys

### 2. Start Minikube

```bash
minikube start --driver=docker --cpus=4 --memory=4096
```

### 3. Deploy (one command)

```bash
chmod +x deploy.sh
./deploy.sh
```

### 4. Get the service URL

```bash
minikube service claude-agent-svc --url
```

### 5. Query the agent

```bash
curl -X POST http://<MINIKUBE_URL>/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "How many pods are running in the cluster?"}'
```

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Health check |
| GET | `/cluster/info` | Quick cluster summary |
| POST | `/ask` | Ask the Claude agent a question |

### POST `/ask` body

```json
{
  "question": "List all deployments in the kube-system namespace",
  "system_prompt": "Optional: override the default system prompt"
}
```

---

## Available Tools (Claude can use these)

| Tool | Description |
|------|-------------|
| `list_pods` | List pods with status & restarts |
| `list_deployments` | List deployments with replica counts |
| `list_services` | List services with ports |
| `list_namespaces` | List all namespaces |
| `get_pod_logs` | Fetch logs from a pod |
| `scale_deployment` | Scale a deployment |
| `describe_pod` | Full pod details |
| `get_cluster_info` | High-level cluster summary |

---

## Example Queries

```bash
# Cluster overview
curl -X POST <URL>/ask -H "Content-Type: application/json" \
  -d '{"question": "Give me a full health overview of my cluster"}'

# Troubleshoot
curl -X POST <URL>/ask -H "Content-Type: application/json" \
  -d '{"question": "Are there any pods with high restart counts?"}'

# Scale
curl -X POST <URL>/ask -H "Content-Type: application/json" \
  -d '{"question": "Scale the nginx deployment to 3 replicas"}'

# Logs
curl -X POST <URL>/ask -H "Content-Type: application/json" \
  -d '{"question": "Show me the last 20 log lines from the claude-agent pod"}'
```

---

## Manual Deploy (without deploy.sh)

```bash
# Point Docker to Minikube
eval $(minikube docker-env)

# Build
docker build -t claude-k8s-agent:latest .

# Apply
kubectl apply -f k8s/secret.yaml
kubectl apply -f k8s/rbac.yaml
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml

# Check
kubectl get pods
kubectl logs -f deployment/claude-agent
```

---

## Project Structure

```
claude-k8s-agent/
├── app/
│   ├── main.py              # FastAPI app + Claude agent loop
│   └── requirements.txt     # Python dependencies
├── k8s/
│   ├── secret.yaml          # Anthropic API key (edit this!)
│   ├── rbac.yaml            # ServiceAccount + ClusterRole
│   ├── deployment.yaml      # Agent deployment
│   └── service.yaml         # NodePort service
├── Dockerfile
├── deploy.sh                # One-shot deploy helper
└── README.md
```

---

## Troubleshooting

**Pod stuck in `ImagePullBackOff`**
→ Make sure you built the image inside Minikube's Docker env: `eval $(minikube docker-env)` then rebuild.

**`ANTHROPIC_API_KEY` errors**
→ Check the secret: `kubectl get secret anthropic-secret -o yaml`

**Permission denied errors**
→ Re-apply RBAC: `kubectl apply -f k8s/rbac.yaml`

**Can't reach the service**
→ Use `minikube service claude-agent-svc --url` to get the correct URL.
