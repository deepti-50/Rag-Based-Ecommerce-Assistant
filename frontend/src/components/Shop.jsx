import { useEffect, useState } from "react";
import * as api from "../api.js";
import Reviews from "./Reviews.jsx";

const PAGE = 12;
// Placeholder art when a product has no photo: one emoji per category.
export const CATEGORY_EMOJI = { footwear: "👟", "sports-and-fitness": "🏋️", "mens-clothing": "👕", "womens-clothing": "👗", "bags-and-accessories": "👜", "home-and-kitchen": "🍳", electronics: "🎧", "beauty-and-personal-care": "💄" };
export const emojiFor = (category) => CATEGORY_EMOJI[category?.slug] || "🛍️";

export default function Shop({ cart, setCart }) {
  const [cats, setCats] = useState([]);
  const [filters, setFilters] = useState({ q: "", category: "", min_price: "", max_price: "", in_stock: "", sort: "newest" });
  const [page, setPage] = useState(0);
  const [data, setData] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [reviewing, setReviewing] = useState(null);   // product whose reviews are open
  const [reload, setReload] = useState(0);             // bump to re-read products (ratings change when reviews do)

  useEffect(() => { api.getCategories().then(setCats).catch(() => {}); }, []);

  useEffect(() => {
    // Small debounce so typing in the search box doesn't fire a request per keystroke.
    const t = setTimeout(() => {
      setLoading(true); setError("");
      api.getProducts({ ...filters, limit: PAGE, offset: page * PAGE })
        .then(setData)
        .catch((e) => setError(e.message))
        .finally(() => setLoading(false));
    }, 250);
    return () => clearTimeout(t);
  }, [filters, page, reload]);

  const set = (k) => (e) => { setFilters({ ...filters, [k]: e.target.value }); setPage(0); };
  const pages = Math.max(1, Math.ceil(data.total / PAGE));

  return (
    <div>
      <div className="filters card">
        <input placeholder="Search products…" value={filters.q} onChange={set("q")} />
        <select value={filters.category} onChange={set("category")}>
          <option value="">All categories</option>
          {cats.map((c) => <option key={c.id} value={c.slug}>{c.name}</option>)}
        </select>
        <input type="number" min="0" placeholder="Min ₹" value={filters.min_price} onChange={set("min_price")} />
        <input type="number" min="0" placeholder="Max ₹" value={filters.max_price} onChange={set("max_price")} />
        <select value={filters.in_stock} onChange={set("in_stock")}>
          <option value="">Any stock</option>
          <option value="true">In stock</option>
        </select>
        <select value={filters.sort} onChange={set("sort")}>
          <option value="newest">Newest</option>
          <option value="price_asc">Price: low → high</option>
          <option value="price_desc">Price: high → low</option>
          <option value="rating">Top rated</option>
          <option value="name">Name</option>
        </select>
      </div>

      {error && <div className="error">{error}</div>}
      <p className="muted">{loading ? "Loading…" : `${data.total} product${data.total === 1 ? "" : "s"}`}</p>

      <div className="grid">
        {data.items.map((p) => <ProductCard key={p.id} p={p} onReviews={() => setReviewing(p)} inCart={cart.items.find((i) => i.product.id === p.id)?.quantity || 0} setCart={setCart} />)}
      </div>
      {!loading && !error && data.items.length === 0 && <p className="muted center">No products match.</p>}

      {reviewing && <Reviews product={reviewing} onClose={() => setReviewing(null)} onChanged={() => setReload((n) => n + 1)} />}

      {pages > 1 && (
        <div className="pager">
          <button className="ghost" disabled={page === 0} onClick={() => setPage(page - 1)}>← Prev</button>
          <span className="muted">Page {page + 1} of {pages}</span>
          <button className="ghost" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next →</button>
        </div>
      )}
    </div>
  );
}

function ProductCard({ p, inCart, setCart, onReviews }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const add = async () => {
    setBusy(true); setErr("");
    try { setCart(await api.addToCart(p.id, 1)); }
    catch (e) { setErr(e.message); }
    finally { setBusy(false); }
  };
  const attrs = Object.entries(p.attributes || {}).slice(0, 3);
  return (
    <div className="card product">
      <div className="imgwrap">{p.image_url ? <img src={p.image_url} alt={p.name} loading="lazy" /> : <div className="noimg">{emojiFor(p.category)}</div>}</div>
      <div className="pbody">
        {p.category && <span className="chip">{p.category.name}</span>}
        <h3>{p.name}</h3>
        <p className="desc">{p.description}</p>
        {attrs.length > 0 && (
          <div className="attrs">{attrs.map(([k, v]) => <span key={k} className="chip light">{k}: {String(v)}</span>)}</div>
        )}
        <div className="row">
          <strong>₹{Number(p.price).toLocaleString("en-IN")}</strong>
          <button className="link rating" onClick={onReviews} title="See reviews">★ {p.avg_rating ? p.avg_rating.toFixed(1) : "–"} · Reviews</button>
        </div>
        <span className={p.in_stock ? "stock ok" : "stock out"}>{p.in_stock ? `In stock (${p.stock_quantity})` : "Out of stock"}</span>
        <button className="primary" disabled={busy || !p.in_stock} onClick={add}>
          {busy ? "Adding…" : inCart ? `Add another (${inCart} in cart)` : "Add to cart"}
        </button>
        {err && <span className="stock out">{err}</span>}
      </div>
    </div>
  );
}
