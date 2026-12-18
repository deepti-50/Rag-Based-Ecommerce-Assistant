import { useEffect, useState } from "react";
import * as api from "./api.js";
import AuthForm from "./components/AuthForm.jsx";
import Shop from "./components/Shop.jsx";
import Chat from "./components/Chat.jsx";
import Cart from "./components/Cart.jsx";
import Orders from "./components/Orders.jsx";
import Profile from "./components/Profile.jsx";

const EMPTY_CART = { items: [], item_count: 0, subtotal: "0" };

export default function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(!!api.tokens.get());
  const [tab, setTab] = useState("shop");
  const [cart, setCart] = useState(EMPTY_CART);

  useEffect(() => {
    if (api.tokens.get()) api.me().then(setUser).catch(() => {}).finally(() => setBooting(false));
    const expired = () => setUser(null);
    window.addEventListener("session-expired", expired);
    return () => window.removeEventListener("session-expired", expired);
  }, []);

  // Load the cart once logged in; clear it on logout so the next user never sees it.
  useEffect(() => {
    if (user) api.getCart().then(setCart).catch(() => {});
    else setCart(EMPTY_CART);
  }, [user]);

  if (booting) return <div className="center muted">Loading…</div>;
  if (!user) return <AuthForm onAuthed={setUser} />;

  return (
    <div className="app">
      <header className="topbar">
        <h1><span className="logo">🛍️</span> Shop Assistant</h1>
        <nav>
          <button className={tab === "shop" ? "tab active" : "tab"} onClick={() => setTab("shop")}>Shop</button>
          <button className={tab === "chat" ? "tab active" : "tab"} onClick={() => setTab("chat")}>Assistant</button>
          <button className={tab === "orders" ? "tab active" : "tab"} onClick={() => setTab("orders")}>Orders</button>
          <button className={tab === "profile" ? "tab active" : "tab"} onClick={() => setTab("profile")}>Profile</button>
          <button className={tab === "cart" ? "tab active" : "tab"} onClick={() => setTab("cart")}>
            🛒 Cart{cart.item_count > 0 && <span className="badge">{cart.item_count}</span>}
          </button>
        </nav>
        <div className="who">
          <span className="avatar" aria-hidden="true">{(user.full_name || "?").trim().charAt(0).toUpperCase()}</span>
          <span className="muted">{user.full_name}</span>
          <button className="ghost" onClick={async () => { await api.logout(); setUser(null); }}>Log out</button>
        </div>
      </header>
      <main>
        {tab === "shop" && <Shop cart={cart} setCart={setCart} />}
        {tab === "chat" && <Chat onAction={() => api.getCart().then(setCart).catch(() => {})} />}
        {tab === "cart" && <Cart cart={cart} setCart={setCart} goShop={() => setTab("shop")} onOrdered={() => setTab("orders")} />}
        {tab === "orders" && <Orders goShop={() => setTab("shop")} />}
        {tab === "profile" && <Profile onSaved={(p) => setUser((u) => ({ ...u, full_name: p.full_name }))} />}
      </main>
    </div>
  );
}
