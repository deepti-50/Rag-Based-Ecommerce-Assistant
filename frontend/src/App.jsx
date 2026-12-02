import { useEffect, useState } from "react";
import * as api from "./api.js";
import AuthForm from "./components/AuthForm.jsx";
import Shop from "./components/Shop.jsx";
import Chat from "./components/Chat.jsx";

export default function App() {
  const [user, setUser] = useState(null);
  const [booting, setBooting] = useState(!!api.tokens.get());
  const [tab, setTab] = useState("shop");

  useEffect(() => {
    if (api.tokens.get()) api.me().then(setUser).catch(() => {}).finally(() => setBooting(false));
    const expired = () => setUser(null);
    window.addEventListener("session-expired", expired);
    return () => window.removeEventListener("session-expired", expired);
  }, []);

  if (booting) return <div className="center muted">Loading…</div>;
  if (!user) return <AuthForm onAuthed={setUser} />;

  return (
    <div className="app">
      <header className="topbar">
        <h1>🛍️ Shop Assistant</h1>
        <nav>
          <button className={tab === "shop" ? "tab active" : "tab"} onClick={() => setTab("shop")}>Shop</button>
          <button className={tab === "chat" ? "tab active" : "tab"} onClick={() => setTab("chat")}>Assistant</button>
        </nav>
        <div className="who">
          <span className="muted">{user.full_name}</span>
          <button className="ghost" onClick={async () => { await api.logout(); setUser(null); }}>Log out</button>
        </div>
      </header>
      <main>{tab === "shop" ? <Shop /> : <Chat />}</main>
    </div>
  );
}
