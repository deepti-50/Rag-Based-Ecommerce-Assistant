import { useEffect, useState } from "react";
import * as api from "../api.js";
import AddressForm, { EMPTY_ADDRESS, addressComplete, cleanAddress } from "./AddressForm.jsx";

export default function Profile({ onSaved }) {
  const [form, setForm] = useState(null);
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState({ type: "", text: "" });

  useEffect(() => {
    api.getProfile().then((p) => {
      setEmail(p.email);
      setForm({ full_name: p.full_name, phone: p.phone || "", address: { ...EMPTY_ADDRESS, ...(p.address || {}) } });
    }).catch((e) => setMsg({ type: "error", text: e.message }));
  }, []);

  if (!form) return msg.text ? <div className="error">{msg.text}</div> : <p className="muted center">Loading…</p>;

  const anyAddress = Object.values(form.address).some((v) => v?.trim());
  async function save(e) {
    e.preventDefault();
    if (anyAddress && !addressComplete(form.address)) {
      return setMsg({ type: "error", text: "Please fill address line 1, city, state and a 6-digit PIN code (or clear the address)." });
    }
    setBusy(true); setMsg({ type: "", text: "" });
    try {
      const body = { full_name: form.full_name };
      if (form.phone.trim()) body.phone = form.phone.trim();
      if (anyAddress) body.address = cleanAddress(form.address);
      const p = await api.updateProfile(body);
      onSaved?.(p);
      setMsg({ type: "ok", text: "Saved." });
    } catch (err) { setMsg({ type: "error", text: err.message }); }
    finally { setBusy(false); }
  }

  return (
    <form className="card profile" onSubmit={save}>
      <h3>Your profile</h3>
      <label>Email <input value={email} disabled /></label>
      <label>Full name <input value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} required maxLength={255} /></label>
      <label>Phone <input value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} placeholder="10 to 13 digits" pattern="\+?[0-9]{10,13}" /></label>
      <h3>Shipping address</h3>
      <AddressForm value={form.address} onChange={(address) => setForm({ ...form, address })} />
      {msg.text && <div className={msg.type === "ok" ? "okmsg" : "error"}>{msg.text}</div>}
      <button className="primary" disabled={busy}>{busy ? "Saving…" : "Save changes"}</button>
    </form>
  );
}
