import { useState } from "react";
import * as api from "../api.js";

export default function AuthForm({ onAuthed }) {
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ email: "", password: "", full_name: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  async function submit(e) {
    e.preventDefault();
    setError(""); setBusy(true);
    try {
      if (mode === "register") await api.register(form);
      await api.login(form.email, form.password);
      onAuthed(await api.me());
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="center">
      <form className="card auth" onSubmit={submit}>
        <div className="logo">🛍️</div>
        <h1>Shop Assistant</h1>
        <p className="muted">{mode === "login" ? "Sign in to continue" : "Create your account"}</p>
        {mode === "register" && (
          <input placeholder="Full name" value={form.full_name} onChange={set("full_name")} required />
        )}
        <input type="email" placeholder="Email" value={form.email} onChange={set("email")} required />
        <input type="password" placeholder={mode === "register" ? "Password (8+ chars: upper, lower, digit, symbol)" : "Password"} value={form.password}
               onChange={set("password")} minLength={mode === "register" ? 8 : undefined} required />
        {error && <div className="error">{error}</div>}
        <button className="primary" disabled={busy}>{busy ? "Please wait…" : mode === "login" ? "Log in" : "Sign up"}</button>
        <button type="button" className="link" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>
          {mode === "login" ? "No account? Sign up" : "Have an account? Log in"}
        </button>
      </form>
    </div>
  );
}
