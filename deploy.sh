#!/usr/bin/env bash
# deploy.sh — One-shot deploy script for Claude K8s Agent on Minikube
set -euo pipefail

echo "🚀 Claude K8s Agent — Minikube Deploy"
echo "======================================"

# 1. Verify Minikube is running
if ! minikube status | grep -q "Running"; then
  echo "❌ Minikube is not running. Start it with: minikube start"
  exit 1
fi
echo "✅ Minikube is running"

# 2. Check API key is set
if grep -q "YOUR_API_KEY_HERE" k8s/secret.yaml; then
  echo ""
  echo "⚠️  You must set your Anthropic API key in k8s/secret.yaml first!"
  echo "   Replace 'sk-ant-YOUR_API_KEY_HERE' with your real key."
  echo "   Get it at: https://console.anthropic.com/settings/keys"
  exit 1
fi

# 3. Point Docker to Minikube daemon
echo "🐳 Switching Docker context to Minikube..."
eval $(minikube docker-env)

# 4. Build image
echo "🔨 Building Docker image..."
docker build -t claude-k8s-agent:latest .

# 5. Apply manifests
echo "📦 Applying Kubernetes manifests..."
kubectl apply -f k8s/secret.yaml
kubectl apply -f k8s/rbac.yaml
kubectl apply -f k8s/deployment.yaml
kubectl apply -f k8s/service.yaml

# 6. Wait for rollout
echo "⏳ Waiting for deployment to be ready..."
kubectl rollout status deployment/claude-agent --timeout=120s

# 7. Show service URL
echo ""
echo "✅ Deployment successful!"
echo ""
echo "🌐 Agent URL:"
minikube service claude-agent-svc --url

echo ""
echo "🧪 Test with:"
echo "  curl -X POST <URL>/ask \\"
echo "    -H 'Content-Type: application/json' \\"
echo "    -d '{\"question\": \"How many pods are running in the cluster?\"}'"
