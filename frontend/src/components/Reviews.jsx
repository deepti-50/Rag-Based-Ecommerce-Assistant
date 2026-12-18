import { useEffect, useState } from "react";
import * as api from "../api.js";

const PAGE = 5;
const stars = (n) => "★".repeat(Math.round(n)) + "☆".repeat(5 - Math.round(n));

// Modal with a product's reviews, the star breakdown and (for logged-in users) a form for their own review.
export default function Reviews({ product, onClose, onChanged }) {
  const [page, setPage] = useState(null);
  const [mine, setMine] = useState(null);          // the user's own review, if any
  const [rating, setRating] = useState(5);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [info, setInfo] = useState("");
  const [busy, setBusy] = useState(false);

  const loadList = (offset = 0) =>
    api.getReviews(product.id, offset, PAGE)
      .then((p) => setPage((old) => (offset === 0 || !old ? p : { ...p, items: [...old.items, ...p.items] })))
      .catch((e) => setError(e.message));

  useEffect(() => {
    loadList(0);
    api.getMyReview(product.id)
      .then((r) => { setMine(r); setRating(r.rating); setText(r.review_text || ""); })
      .catch(() => {});                               // 404 = you haven't reviewed it yet
  }, [product.id]);

  async function submit(e) {
    e.preventDefault();
    setBusy(true); setError(""); setInfo("");
    try {
      setMine(await api.saveReview(product.id, rating, text));
      setInfo(mine ? "Review updated." : "Thanks for your review!");
      await loadList(0);
      onChanged?.();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  async function remove() {
    if (!window.confirm("Delete your review?")) return;
    setBusy(true); setError(""); setInfo("");
    try {
      await api.deleteReview(product.id);
      setMine(null); setRating(5); setText("");
      await loadList(0);
      onChanged?.();
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return (
    <div className="overlay" onClick={onClose}>
      <div className="card modal" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={`Reviews for ${product.name}`}>
        <div className="row" style={{ marginTop: 0 }}>
          <h3>{product.name}</h3>
          <button className="ghost" onClick={onClose} aria-label="Close">✕</button>
        </div>

        {!page ? <p className="muted">Loading…</p> : (
          <>
            <div className="summary-rating">
              <strong className="big">{page.total ? page.average.toFixed(1) : "–"}</strong>
              <div>
                <div className="starline">{stars(page.average)}</div>
                <span className="muted small">{page.total} review{page.total === 1 ? "" : "s"}</span>
              </div>
              <div className="bars">
                {[5, 4, 3, 2, 1].map((s) => (
                  <div key={s} className="bar"><span>{s}★</span>
                    <div className="track"><div className="fill" style={{ width: page.total ? `${(page.distribution[s] / page.total) * 100}%` : 0 }} /></div>
                    <span className="muted">{page.distribution[s]}</span>
                  </div>
                ))}
              </div>
            </div>

            <div className="rlist">
              {page.items.length === 0 && <p className="muted">No reviews yet.</p>}
              {page.items.map((r) => (
                <div key={r.id} className="review">
                  <div className="row" style={{ marginTop: 0 }}>
                    <strong>{r.reviewer}</strong><span className="starline">{stars(r.rating)}</span>
                  </div>
                  {r.review_text && <p>{r.review_text}</p>}
                </div>
              ))}
              {page.items.length < page.total && <button className="link" onClick={() => loadList(page.items.length)}>Show more</button>}
            </div>
          </>
        )}

        <form className="rform" onSubmit={submit}>
          <h3>{mine ? "Your review" : "Write a review"}</h3>
          <div className="stars">
            {[1, 2, 3, 4, 5].map((n) => (
              <button type="button" key={n} className={n <= rating ? "star on" : "star"} onClick={() => setRating(n)} aria-label={`${n} star${n > 1 ? "s" : ""}`}>★</button>
            ))}
          </div>
          <textarea rows={3} maxLength={1000} placeholder="What did you think? (optional)" value={text} onChange={(e) => setText(e.target.value)} />
          {error && <div className="error">{error}</div>}
          {info && <div className="okmsg">{info}</div>}
          <div className="row" style={{ marginTop: 0 }}>
            <button className="primary" disabled={busy}>{mine ? "Update review" : "Submit review"}</button>
            {mine && <button type="button" className="ghost" disabled={busy} onClick={remove}>Delete</button>}
          </div>
          <p className="muted small">Only customers who bought this product can review it.</p>
        </form>
      </div>
    </div>
  );
}
