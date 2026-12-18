import { useEffect, useRef, useState } from "react";
import * as api from "../api.js";

const SUGGESTIONS = [
  "Show me a good phone under ₹30000",
  "What's your return policy?",
  "Add the best-rated running shoes to my cart",
  "Where are my orders?",
  "Suggest something I might like",
];

// Tools that change the cart / orders / profile: when one runs, the rest of the app must re-read its data.
const CHANGING = ["add_to_cart", "remove_from_cart", "place_order", "cancel_order", "update_user_profile"];

export default function Chat({ onAction }) {
  const [convs, setConvs] = useState([]);
  const [activeId, setActiveId] = useState(null);
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const endRef = useRef(null);

  const loadConvs = () => api.getConversations().then(setConvs).catch(() => {});
  useEffect(() => { loadConvs(); }, []);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, sending]);

  async function open(id) {
    setActiveId(id); setError("");
    try { setMessages(await api.getMessages(id)); } catch (e) { setError(e.message); }
  }
  function fresh() { setActiveId(null); setMessages([]); setError(""); }

  async function send(text) {
    const msg = (text ?? input).trim();
    if (!msg || sending) return;
    setInput(""); setError(""); setSending(true);
    const draftId = `a-${Date.now()}`;
    setMessages((m) => [...m, { id: `tmp-${Date.now()}`, role: "user", content: msg }]);
    try {
      // Decide "append vs extend" INSIDE the updater: React runs updaters later, so a local flag would be stale.
      const res = await api.streamChat(msg, activeId, (tok) => {
        setMessages((m) => m.some((x) => x.id === draftId)
          ? m.map((x) => (x.id === draftId ? { ...x, content: x.content + tok } : x))
          : [...m, { id: draftId, role: "assistant", content: tok }]);
      });
      setActiveId(res.conversation_id);
      // Replace the streamed draft with the final (trimmed) answer and the tools that were used
      const final = { id: draftId, role: "assistant", content: res.answer, tool_calls: res.tools_used };
      setMessages((m) => (m.some((x) => x.id === draftId) ? m.map((x) => (x.id === draftId ? final : x)) : [...m, final]));
      loadConvs();
      if (res.tools_used?.some((t) => CHANGING.includes(t.name))) onAction?.();
    } catch (e) {
      setMessages((m) => m.filter((x) => x.id !== draftId));   // drop a half-written answer
      setError(e.status === 429 ? `${e.message} (slow down a little)` : e.message);
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="chat">
      <aside className="card sidebar">
        <button className="primary" onClick={fresh}>+ New chat</button>
        <div className="convs">
          {convs.map((c) => (
            <button key={c.id} className={c.id === activeId ? "conv active" : "conv"} onClick={() => open(c.id)}>{c.title}</button>
          ))}
          {convs.length === 0 && <p className="muted small">No chats yet</p>}
        </div>
      </aside>

      <section className="card thread">
        <div className="msgs">
          {messages.length === 0 && (
            <div className="empty">
              <div className="spark">✨</div>
              <h3>How can I help you shop today?</h3>
              <p>Ask me about products, policies or your orders, or tell me what to add to your cart.</p>
              <div className="suggest">
                {SUGGESTIONS.map((s) => <button key={s} className="ghost" onClick={() => send(s)}>{s}</button>)}
              </div>
            </div>
          )}
          {messages.map((m) => (
            <div key={m.id} className={`bubble ${m.role}`}>
              <div className="text">{m.content}</div>
              {m.tool_calls?.length > 0 && (
                <details className="tools">
                  <summary>🔧 {m.tool_calls.map((t) => t.name).join(", ")}</summary>
                  <pre>{JSON.stringify(m.tool_calls, null, 2)}</pre>
                </details>
              )}
            </div>
          ))}
          {sending && messages[messages.length - 1]?.role === "user" && <div className="bubble assistant"><div className="text typing" aria-label="Thinking"><i /><i /><i /></div></div>}
          <div ref={endRef} />
        </div>
        {error && <div className="error">{error}</div>}
        <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
          <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Type your question…" maxLength={2000} />
          <button className="primary" disabled={sending || !input.trim()}>Send</button>
        </form>
      </section>
    </div>
  );
}
