# Deploying to Kubernetes

```
Browser -> Ingress -> frontend (nginx) --/api/*--> api (FastAPI, 2+ pods) --> Postgres
                                                                       \--> Redis
                                                                       \--> Groq / Ollama (LLM)
```

Only the frontend is exposed. Its nginx forwards `/api/*` to the `api` Service, so the API and `/metrics` are not
reachable from outside the cluster.

| File | What it is |
|---|---|
| `config.yaml` | non-secret settings (log format, LLM provider and model) |
| `secret.example.yaml` | **template** for the secret: never commit real values |
| `postgres.yaml`, `redis.yaml` | demo-grade stateful services (use a managed DB in production) |
| `migrate-job.yaml` | runs `alembic upgrade head` once per deploy |
| `api.yaml` | API Deployment (probes, init container that builds the search index), Service, HPA, PodDisruptionBudget |
| `frontend.yaml`, `ingress.yaml` | web tier and the single public entry point (SSE-friendly settings) |
| `networkpolicy.yaml` | only the API can reach Postgres/Redis; only the frontend can reach the API |

## Try it on minikube

```bash
minikube start
minikube addons enable ingress

# 1. build the images inside minikube's Docker, so no registry is needed
eval $(minikube docker-env)
docker build -t shop-api:latest backend
docker build -t shop-web:latest frontend

# 2. create the secret (needs a free Groq key: https://console.groq.com)
kubectl apply -f k8s/namespace.yaml
kubectl -n shop create secret generic shop-secrets \
  --from-literal=SECRET_KEY="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')" \
  --from-literal=POSTGRES_PASSWORD="change-me" \
  --from-literal=DATABASE_URL="postgresql+asyncpg://postgres:change-me@postgres:5432/ecommerce_rag" \
  --from-literal=REDIS_URL="redis://redis:6379/0" \
  --from-literal=GROQ_API_KEY="<your key>"

# 3. deploy
kubectl apply -k k8s
kubectl -n shop wait --for=condition=complete job/shop-migrate --timeout=180s
kubectl -n shop rollout status deploy/api

# 4. sample data (then restart the API so its pods rebuild the search index from it)
kubectl -n shop exec deploy/api -- python -m app.scripts.seed
kubectl -n shop rollout restart deploy/api

# 5. open it
kubectl -n shop port-forward svc/frontend 8080:80      # http://localhost:8080
```

Re-running migrations after a new release: `kubectl -n shop delete job shop-migrate --ignore-not-found && kubectl apply -k k8s`.

Useful checks: `kubectl -n shop get pods`, `kubectl -n shop logs deploy/api` (JSON lines with `req=` ids),
`kubectl -n shop exec deploy/api -- python -c "import urllib.request as u;print(u.urlopen('http://localhost:8000/metrics').read()[:300])"`.

## Known limits (honest list)

- **The product search index is per pod** (embedded Chroma on an `emptyDir`). Each pod builds it at start from
  Postgres. A product added or edited later is not searchable by the assistant until the pods restart
  (`kubectl -n shop rollout restart deploy/api`). Prices and stock are always read live from Postgres, so those are
  never stale. The proper fix is a shared Chroma server; not done.
- Postgres and Redis here are single replicas for demos. Use managed services for real traffic.
- No TLS in the Ingress yet (add `tls:` + cert-manager), and no log/metrics stack is installed: pods are annotated
  for Prometheus (`/metrics` on port 8000) and log JSON for Loki, but you install those.
- **Not yet run on a live cluster.** What *was* verified: the manifests render (`kubectl kustomize`) and pass
  cross-reference checks (selectors, ports, secret keys, env names); both images were built and run with `docker run`
  against Postgres/Redis (register, cart, order, cancel, reviews, JSON logs, `/api/metrics` blocked at the public door,
  embedding model works offline). Run steps 1-5 once on your own cluster to confirm the rest.
