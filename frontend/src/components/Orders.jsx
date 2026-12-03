import { useEffect, useState } from "react";
import * as api from "../api.js";

const inr = (v) => `₹${Number(v).toLocaleString("en-IN", { minimumFractionDigits: 2 })}`;
const when = (iso) => (iso ? new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "");
const LABEL = { confirmed: "Confirmed", pending: "Pending", shipped: "Shipped", delivered: "Delivered", cancelled: "Cancelled" };

export default function Orders({ goShop }) {
  const [orders, setOrders] = useState(null);
  const [error, setError] = useState("");
  const [busyId, setBusyId] = useState(null);

  const load = () => api.getOrders().then(setOrders).catch((e) => setError(e.message));
  useEffect(() => { load(); }, []);

  async function cancel(o) {
    if (!window.confirm(`Cancel this order (${inr(o.total_amount)})? The items go back in stock.`)) return;
    setBusyId(o.id); setError("");
    try {
      const updated = await api.cancelOrder(o.id);
      setOrders((list) => list.map((x) => (x.id === o.id ? updated : x)));
    } catch (e) { setError(e.message); load(); }
    finally { setBusyId(null); }
  }

  if (!orders) return error ? <div className="error">{error}</div> : <p className="muted center">Loading…</p>;
  if (orders.length === 0) {
    return (
      <div className="center"><div>
        <p style={{ fontSize: "2.5rem", margin: 0 }}>📦</p>
        <p className="muted">You haven't placed any orders yet.</p>
        <button className="primary" onClick={goShop}>Start shopping</button>
      </div></div>
    );
  }
  return (
    <div className="orders">
      {error && <div className="error">{error}</div>}
      {orders.map((o) => (
        <div key={o.id} className="card order">
          <div className="row" style={{ marginTop: 0 }}>
            <div>
              <strong>Order #{o.id.slice(0, 8)}</strong>
              <div className="muted small">{when(o.created_at)}</div>
            </div>
            <span className={`status ${o.status}`}>{LABEL[o.status] || o.status}</span>
          </div>
          <ul className="olines">
            {o.items.map((i) => (
              <li key={i.product_id}><span>{i.quantity} × {i.name}</span><span>{inr(i.total_price)}</span></li>
            ))}
          </ul>
          <div className="muted small">
            Shipping {Number(o.shipping_cost) === 0 ? "free" : inr(o.shipping_cost)} · Ship to {o.shipping_address.city} {o.shipping_address.pincode} · Pay on delivery
          </div>
          <div className="row">
            <strong>Total {inr(o.total_amount)}</strong>
            {o.can_cancel && <button className="ghost" disabled={busyId === o.id} onClick={() => cancel(o)}>{busyId === o.id ? "Cancelling…" : "Cancel order"}</button>}
          </div>
        </div>
      ))}
    </div>
  );
}
