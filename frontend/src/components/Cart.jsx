import { useEffect, useState } from "react";
import * as api from "../api.js";
import { emojiFor } from "./Shop.jsx";
import AddressForm, { EMPTY_ADDRESS, addressComplete, cleanAddress } from "./AddressForm.jsx";

const inr = (v) => `₹${Number(v).toLocaleString("en-IN")}`;

const FREE_SHIPPING_FROM = 999, SHIPPING_FEE = 49;   // must match the backend (app/services/orders.py)

export default function Cart({ cart, setCart, goShop, onOrdered }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [checkingOut, setCheckingOut] = useState(false);
  const [address, setAddress] = useState(EMPTY_ADDRESS);
  const [saveAddress, setSaveAddress] = useState(true);
  const [hadSaved, setHadSaved] = useState(false);

  // Pre-fill the checkout address from the profile
  useEffect(() => {
    if (!checkingOut) return;
    api.getProfile().then((p) => { setHadSaved(!!p.address); setAddress({ ...EMPTY_ADDRESS, ...(p.address || {}) }); }).catch(() => {});
  }, [checkingOut]);

  // Every action returns the fresh cart from the server, so the screen never drifts from the real data.
  const run = async (fn) => {
    setBusy(true); setError("");
    try { await fn(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const change = (id, q) => run(async () => setCart(await api.setCartQuantity(id, q)));
  const remove = (id) => run(async () => setCart(await api.removeFromCart(id)));
  const placeOrder = () => run(async () => {
    if (!addressComplete(address)) throw new Error("Please fill address line 1, city, state and a 6-digit PIN code.");
    const clean = cleanAddress(address);
    const order = await api.placeOrder(clean);
    if (saveAddress && !hadSaved) await api.updateProfile({ address: clean }).catch(() => {});
    setCart(await api.getCart());
    setCheckingOut(false);
    onOrdered?.(order);
  });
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
  const subtotal = Number(cart.subtotal);
  const shipping = subtotal === 0 || subtotal >= FREE_SHIPPING_FROM ? 0 : SHIPPING_FEE;
  return (
    <div className="cartpage">
      <div className="cartlist">
        {error && <div className="error">{error}</div>}
        {cart.items.map((i) => (
          <div key={i.product.id} className={i.available ? "card cartline" : "card cartline off"}>
            {i.product.image_url ? <img src={i.product.image_url} alt="" /> : <div className="noimg sm">{emojiFor(i.product.category)}</div>}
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
        <div className="row"><span className="muted">Subtotal</span><span>{inr(cart.subtotal)}</span></div>
        <div className="row"><span className="muted">Shipping</span><span>{shipping === 0 ? "Free" : inr(shipping)}</span></div>
        <div className="row"><strong>Total</strong><strong>{inr(subtotal + shipping)}</strong></div>
        {unavailable && <p className="small muted">Unavailable items are not included. Remove them to check out.</p>}
        {!checkingOut ? (
          <button className="primary" disabled={busy || unavailable || cart.item_count === 0} onClick={() => setCheckingOut(true)}>Checkout</button>
        ) : (
          <div className="checkout">
            <h3>Delivery address</h3>
            <AddressForm value={address} onChange={setAddress} />
            {!hadSaved && <label className="small"><input type="checkbox" checked={saveAddress} onChange={(e) => setSaveAddress(e.target.checked)} /> Save to my profile</label>}
            <p className="small muted">Payment: pay on delivery</p>
            <button className="primary" disabled={busy} onClick={placeOrder}>{busy ? "Placing…" : `Place order · ${inr(subtotal + shipping)}`}</button>
            <button className="ghost" disabled={busy} onClick={() => setCheckingOut(false)}>Back</button>
          </div>
        )}
      </aside>
    </div>
  );
}
