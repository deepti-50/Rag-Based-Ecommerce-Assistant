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
export const getConversations = () => api("/chat/conversations");
export const getMessages = (id) => api(`/chat/conversations/${id}/messages`);
