import { useState } from "react";
import * as api from "../api.js";

const inr = (v) => `₹${Number(v).toLocaleString("en-IN")}`;

export default function Cart({ cart, setCart, goShop }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  // Every action returns the fresh cart from the server, so the screen never drifts from the real data.
  const run = async (fn) => {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const change = (id, q) => run(async () => setCart(await api.setCartQuantity(id, q)));
  const remove = (id) => run(async () => setCart(await api.removeFromCart(id)));
  const clear = () => run(async () => { await api.clearCart(); setCart(await api.getCart()); });

  if (cart.items.length === 0) {
    return (
      <div className="center">
        <div>
          <p style={{ fontSize: "2.5rem", margin: 0 }}>🛒</p>
          <p className="muted">Your cart is empty.</p>
          <button className="primary" onClick={goShop}>Browse products</button>
        </div>
      </div>
    );
  }

  const unavailable = cart.items.some((i) => !i.available);
  return (
    <div className="cartpage">
      <div className="cartlist">
        {error && <div className="error">{error}</div>}
        {cart.items.map((i) => (
          <div key={i.product.id} className={i.available ? "card cartline" : "card cartline off"}>
            {i.product.image_url ? <img src={i.product.image_url} alt="" /> : <div className="noimg sm">🛒</div>}
            <div className="cinfo">
              <strong>{i.product.name}</strong>
              <span className="muted small">{inr(i.product.price)} each</span>
              {i.note && <span className="stock out">{i.note}</span>}
            </div>
            <div className="qty">
              <button className="ghost" disabled={busy || i.quantity <= 1} onClick={() => change(i.product.id, i.quantity - 1)} aria-label="Decrease">−</button>
              <span>{i.quantity}</span>
              <button className="ghost" disabled={busy || i.quantity >= i.product.stock_quantity} onClick={() => change(i.product.id, i.quantity + 1)} aria-label="Increase">+</button>
            </div>
            <strong className="ltotal">{inr(i.line_total)}</strong>
            <button className="ghost" disabled={busy} onClick={() => remove(i.product.id)} aria-label={`Remove ${i.product.name}`}>✕</button>
          </div>
        ))}
        <button className="link" disabled={busy} onClick={clear}>Clear cart</button>
      </div>

      <aside className="card summary">
        <h3>Order summary</h3>
        <div className="row"><span className="muted">Items</span><span>{cart.item_count}</span></div>
        <div className="row"><span className="muted">Subtotal</span><strong>{inr(cart.subtotal)}</strong></div>
        {unavailable && <p className="small muted">Unavailable items are not included in the total.</p>}
        <button className="primary" disabled title="Checkout is coming next">Checkout (coming soon)</button>
      </aside>
    </div>
  );
}
