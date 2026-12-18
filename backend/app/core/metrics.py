"""
Prometheus metrics, served at GET /metrics.

Labels are kept low-cardinality on purpose: the HTTP "route" is the path TEMPLATE
("/products/{product_id}"), never the raw URL, so ids and random scanner paths can't blow up the series count.

/metrics has no login (Prometheus scrapes it). In Kubernetes keep it inside the cluster: the Ingress only routes
to the frontend, and the frontend's nginx only forwards /api/*, so /metrics is not reachable from outside.
"""
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds", "HTTP request latency", ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 120),
)

ORDERS = Counter("shop_orders_total", "Order events", ["event"])   # placed | cancelled | rejected_stock

CHAT_REQUESTS = Counter("assistant_chat_requests_total", "Assistant chat turns", ["outcome"])  # answered | step_limit | llm_unavailable
CHAT_DURATION = Histogram(
    "assistant_chat_duration_seconds", "Time to produce an assistant answer",
    buckets=(0.5, 1, 2, 5, 10, 20, 45, 90, 180),
)
TOOL_CALLS = Counter("assistant_tool_calls_total", "Tools the assistant called", ["tool"])
LLM_RETRIES = Counter("assistant_llm_retries_total", "LLM calls retried after a transient failure")
SUSPICIOUS_MESSAGES = Counter("assistant_suspicious_messages_total", "Chat messages that looked like prompt injection")


def render() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
