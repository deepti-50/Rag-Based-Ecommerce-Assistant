// Thin API client. Keeps tokens in localStorage and refreshes the access token once on 401.
const BASE = "/api";
const KEY = "shop_tokens";

export const tokens = {
  get: () => { try { return JSON.parse(localStorage.getItem(KEY)); } catch { return null; } },
  set: (t) => localStorage.setItem(KEY, JSON.stringify(t)),
  clear: () => localStorage.removeItem(KEY),
};

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

function errorMessage(data, status) {
  const d = data?.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => e.msg).join("; ");   // FastAPI validation errors
  return `Request failed (${status})`;
}

let refreshing = null;
async function refresh() {
  const t = tokens.get();
  if (!t?.refresh_token) return false;
  // Refresh tokens are one-time use, so share one in-flight refresh between callers.
  refreshing ??= fetch(`${BASE}/auth/refresh`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: t.refresh_token }),
  })
    .then(async (r) => {
      if (!r.ok) { tokens.clear(); return false; }
      tokens.set(await r.json());
      return true;
    })
    .finally(() => { refreshing = null; });
  return refreshing;
}

export async function api(path, { method = "GET", body, auth = true, retry = true } = {}) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  const t = tokens.get();
  if (auth && t?.access_token) headers.Authorization = `Bearer ${t.access_token}`;

  const res = await fetch(`${BASE}${path}`, { method, headers, body: body ? JSON.stringify(body) : undefined });
  if (res.status === 401 && auth && retry && (await refresh())) {
    return api(path, { method, body, auth, retry: false });
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401 && auth) { tokens.clear(); window.dispatchEvent(new Event("session-expired")); }
    throw new ApiError(res.status, errorMessage(data, res.status));
  }
  return data;
}

export const login = async (email, password) => {
  tokens.set(await api("/auth/login", { method: "POST", body: { email, password }, auth: false }));
};
export const register = (payload) => api("/auth/register", { method: "POST", body: payload, auth: false });
export const me = () => api("/auth/me");
export const logout = async () => { try { await api("/auth/logout", { method: "POST", retry: false }); } catch {} tokens.clear(); };

export const getCategories = () => api("/categories", { auth: false });
export const getProducts = (params) => {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => { if (v !== "" && v != null) qs.set(k, v); });
  return api(`/products?${qs}`, { auth: false });
};

export const sendChat = (message, conversation_id) =>
  api("/chat", { method: "POST", body: { message, conversation_id: conversation_id || null } });
// Streaming chat (Server-Sent Events over fetch, so we can send the Authorization header).
// Calls onToken(text) as the answer is written; resolves with the final {conversation_id, answer, tools_used}.
export async function streamChat(message, conversation_id, onToken, retry = true) {
  const t = tokens.get();
  const res = await fetch(`${BASE}/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(t?.access_token && { Authorization: `Bearer ${t.access_token}` }) },
    body: JSON.stringify({ message, conversation_id: conversation_id || null }),
  });
  if (res.status === 401 && retry && (await refresh())) return streamChat(message, conversation_id, onToken, false);
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    if (res.status === 401) { tokens.clear(); window.dispatchEvent(new Event("session-expired")); }
    throw new ApiError(res.status, errorMessage(data, res.status));
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "", done = null;
  const handle = (block) => {
    const event = /^event: (.+)$/m.exec(block)?.[1];
    const data = /^data: (.+)$/m.exec(block)?.[1];
    if (!event || !data) return;
    const payload = JSON.parse(data);
    if (event === "token") onToken(payload.text);
    else if (event === "done") done = payload;
    else if (event === "error") throw new ApiError(503, payload.detail);
  };
  for (;;) {
    const { value, done: eof } = await reader.read();
    if (eof) break;
    buf += decoder.decode(value, { stream: true });
    const blocks = buf.split("\n\n");
    buf = blocks.pop();               // last piece may be incomplete
    blocks.forEach(handle);
  }
  if (!done) throw new ApiError(502, "The connection was interrupted. Please try again.");
  return done;
}
export const getConversations = () => api("/chat/conversations");
export const getMessages = (id) => api(`/chat/conversations/${id}/messages`);

// Cart: every call that changes it returns the full updated cart.
export const getCart = () => api("/cart");
export const addToCart = (product_id, quantity = 1) => api("/cart/items", { method: "POST", body: { product_id, quantity } });
export const setCartQuantity = (product_id, quantity) => api(`/cart/items/${product_id}`, { method: "PATCH", body: { quantity } });
export const removeFromCart = (product_id) => api(`/cart/items/${product_id}`, { method: "DELETE" });
export const clearCart = () => api("/cart", { method: "DELETE" });

// Profile and orders
export const getProfile = () => api("/profile");
export const updateProfile = (payload) => api("/profile", { method: "PATCH", body: payload });
export const getOrders = () => api("/orders");
export const placeOrder = (shipping_address) => api("/orders", { method: "POST", body: shipping_address ? { shipping_address } : {} });
export const cancelOrder = (id) => api(`/orders/${id}/cancel`, { method: "POST" });

// Reviews (reading is public; writing needs login and a past purchase)
export const getReviews = (productId, offset = 0, limit = 10) =>
  api(`/products/${productId}/reviews?limit=${limit}&offset=${offset}`, { auth: false });
export const getMyReview = (productId) => api(`/products/${productId}/reviews/mine`);
export const saveReview = (productId, rating, review_text) =>
  api(`/products/${productId}/reviews`, { method: "PUT", body: { rating, review_text: review_text?.trim() || null } });
export const deleteReview = (productId) => api(`/products/${productId}/reviews`, { method: "DELETE" });
