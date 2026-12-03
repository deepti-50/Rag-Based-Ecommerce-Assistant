"""
Tools the LLM can call. The docstrings ARE the instructions the model reads, so
they say when to use each tool and what the arguments mean.

Security: the model never chooses whose data it sees. The logged-in user's id comes
from the run config (set by the /chat endpoint from the JWT), not from tool
arguments, so a prompt like "show me order X of another user" can't work.
"""
import asyncio
import uuid
from decimal import Decimal

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.agent import confirm, guard
from app.core.config import settings
from app.core.database import async_session
from app.models.order import Order, OrderItem
from app.models.product import Product
from app.models.review import ProductReview
from app.models.user import User
from app.rag import knowledge
from app.rag.vector_store import get_collection
from app.schemas.cart import MAX_QTY_PER_ITEM
from app.schemas.profile import PHONE_PATTERN, Address
from app.services import cart as cart_service
from app.services import orders as order_service
from app.services import recommendations
from app.services.errors import ServiceError

DESCRIPTION_CHARS = 300  # keep tool output small: local models have short context windows


def _money(value: Decimal | None) -> str:
    return f"{value or 0:.2f}"


def _product_summary(p: Product) -> dict:
    return {
        "product_id": str(p.id),
        "name": guard.scrub(p.name),
        "price_inr": _money(p.price),
        "in_stock": p.in_stock,
        "stock_quantity": p.stock_quantity,
        "category": p.category.name if p.category else None,
        "rating": p.avg_rating,
        "description": guard.scrub((p.description or "")[:DESCRIPTION_CHARS]),
    }


def _parse_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value).strip())
    except ValueError:
        return None


@tool
async def search_products(query: str, max_price: float | None = None, in_stock_only: bool = False) -> list[dict] | str:
    """Search the store catalog by meaning, using the shopper's own words
    (e.g. "warm hoodie for winter", "gift for someone who runs", "waterproof backpack").
    Use this for ANY question about which products exist, prices, colours, features or stock.
    max_price: optional upper price limit in INR. in_stock_only: true to hide sold-out items."""
    where: dict | None = None
    filters = []
    if max_price is not None:
        filters.append({"price": {"$lte": float(max_price)}})
    if in_stock_only:
        filters.append({"in_stock": True})
    if len(filters) == 1:
        where = filters[0]
    elif filters:
        where = {"$and": filters}

    # 1) RETRIEVE: nearest products by meaning (over-fetch: some may be filtered out below)
    hits = await asyncio.to_thread(
        get_collection().query, query_texts=[query], n_results=settings.RAG_TOP_K * 2, where=where
    )
    ids = [_parse_uuid(i) for i in hits["ids"][0]]
    ids = [i for i in ids if i]
    if not ids:
        return "No matching products found."

    # 2) GROUND: fresh price/stock from Postgres, keeping Chroma's relevance order
    async with async_session() as db:
        rows = (await db.scalars(
            select(Product).options(selectinload(Product.category))
            .where(Product.id.in_(ids), Product.is_active.is_(True))
        )).all()
    by_id = {p.id: p for p in rows}
    results = []
    for pid in ids:
        p = by_id.get(pid)
        if not p:
            continue
        if max_price is not None and p.price > Decimal(str(max_price)):
            continue
        if in_stock_only and not p.in_stock:
            continue
        results.append(_product_summary(p))
    return results[: settings.RAG_TOP_K] or "No matching products found."


@tool
async def get_product_details(product_id: str) -> dict | str:
    """Full details of ONE product (all attributes, sizes, recent reviews).
    Use after search_products, with a product_id it returned."""
    pid = _parse_uuid(product_id)
    if not pid:
        return "Invalid product_id: use a product_id returned by search_products."
    async with async_session() as db:
        p = await db.scalar(
            select(Product).options(selectinload(Product.category))
            .where(Product.id == pid, Product.is_active.is_(True))
        )
        if not p:
            return "Product not found."
        reviews = (await db.scalars(
            select(ProductReview).where(ProductReview.product_id == pid)
            .order_by(ProductReview.created_at.desc()).limit(3)
        )).all()
    return {
        **_product_summary(p),
        "description": guard.scrub(p.description),
        "attributes": guard.scrub(p.attributes or {}),
        # reviews are written by customers = the most likely place for a prompt-injection attempt
        "recent_reviews": [{"rating": r.rating, "text": guard.scrub(r.review_text)} for r in reviews],
    }


@tool
async def get_my_orders(config: RunnableConfig, order_id: str | None = None) -> list[dict] | dict | str:
    """The logged-in customer's orders and their delivery status.
    Without order_id: their 5 most recent orders. With order_id: just that order."""
    user_id = _parse_uuid((config.get("configurable") or {}).get("user_id", ""))
    if not user_id:
        return "The customer is not signed in, so orders can't be looked up."

    query = (
        select(Order)
        .options(selectinload(Order.items).selectinload(OrderItem.product))
        .where(Order.user_id == user_id)  # only ever THIS user's orders
        .order_by(Order.created_at.desc())
    )
    if order_id:
        oid = _parse_uuid(order_id)
        if not oid:
            return "Invalid order id."
        query = query.where(Order.id == oid)
    else:
        query = query.limit(5)

    async with async_session() as db:
        orders = (await db.scalars(query)).all()
    if not orders:
        return "No order found." if order_id else "This customer has no orders yet."

    out = [{
        "order_id": str(o.id),
        "status": o.status,
        "payment_status": o.payment_status,
        "total_inr": _money(o.total_amount),
        "placed_at": o.created_at.isoformat() if o.created_at else None,
        "items": [{"name": i.product.name, "quantity": i.quantity} for i in o.items],
    } for o in orders]
    return out[0] if order_id else out


# ---------------------------------------------------------------------------
# helpers for the tools below
# ---------------------------------------------------------------------------

def _user(config: RunnableConfig) -> uuid.UUID | None:
    return _parse_uuid((config.get("configurable") or {}).get("user_id", ""))


def _turn(config: RunnableConfig) -> str:
    return str((config.get("configurable") or {}).get("turn_id", ""))


NOT_SIGNED_IN = "The customer is not signed in, so this can't be done."


def _cart_summary(cart) -> dict:
    return {
        "items": [{
            "product_id": str(i.product.id), "name": guard.scrub(i.product.name), "quantity": i.quantity,
            "unit_price_inr": _money(i.product.price), "line_total_inr": _money(i.line_total),
            "problem": i.note,
        } for i in cart.items],
        "item_count": cart.item_count,
        "subtotal_inr": _money(cart.subtotal),
    }


def _order_summary(o) -> dict:
    return {
        "order_id": str(o.id), "order_status": o.status, "payment": o.payment_status,
        "subtotal_inr": _money(o.subtotal), "shipping_inr": _money(o.shipping_cost), "total_inr": _money(o.total_amount),
        "items": [{"name": guard.scrub(i.name), "quantity": i.quantity} for i in o.items],
    }


# ---------------------------------------------------------------------------
# knowledge, comparison, recommendations
# ---------------------------------------------------------------------------

@tool
async def search_policies(query: str) -> list[dict] | str:
    """Look up the store's own policies and help articles: shipping charges and delivery time, returns,
    refunds, cancellation rules, payment methods, account/profile help, what the assistant can do.
    Use this for any "how does ... work / what is your policy" question, in the shopper's own words."""
    hits = await asyncio.to_thread(knowledge.get_policy_collection().query, query_texts=[query], n_results=3)
    docs, metas = hits["documents"][0], hits["metadatas"][0]
    if not docs:
        return "No policy information found."
    return [{"source": m["source"], "section": m["section"], "text": guard.scrub(d)} for d, m in zip(docs, metas)]


@tool
async def compare_products(product_ids: list[str]) -> list[dict] | str:
    """Side-by-side comparison of 2 to 4 products (price, rating, stock and all attributes).
    Use when the customer asks which is better, or the difference between products. product_ids come from search_products."""
    ids = [i for i in (_parse_uuid(x) for x in product_ids) if i][:4]
    if len(ids) < 2:
        return "Give at least two valid product_ids (from search_products) to compare."
    async with async_session() as db:
        rows = (await db.scalars(
            select(Product).options(selectinload(Product.category))
            .where(Product.id.in_(ids), Product.is_active.is_(True))
        )).all()
    by_id = {p.id: p for p in rows}
    found = [by_id[i] for i in ids if i in by_id]
    if len(found) < 2:
        return "Could not find at least two of those products."
    return [{**_product_summary(p), "attributes": guard.scrub(p.attributes or {})} for p in found]


@tool
async def get_recommendations(config: RunnableConfig, limit: int = 5) -> dict | str:
    """Products this customer may like, based on their past orders and saved preferences
    (falls back to top-rated products if they have no history). Use for "what should I buy / suggest something"."""
    uid = _user(config)
    if not uid:
        return NOT_SIGNED_IN
    async with async_session() as db:
        reason, products = await recommendations.recommend(db, uid, max(1, min(int(limit), 10)))
    if not products:
        return "Nothing to recommend right now."
    return {"why": reason, "products": [_product_summary(p) for p in products]}


# ---------------------------------------------------------------------------
# profile
# ---------------------------------------------------------------------------

@tool
async def get_user_profile(config: RunnableConfig) -> dict | str:
    """The logged-in customer's profile: name, email, phone and saved shipping address.
    Check this before placing an order to see whether an address is saved."""
    uid = _user(config)
    if not uid:
        return NOT_SIGNED_IN
    async with async_session() as db:
        user = await db.get(User, uid)
    return {"name": user.full_name, "email": user.email, "phone": user.phone,
            "shipping_address": user.address or None,
            "address_saved": bool(user.address)}


@tool
async def update_user_profile(
    config: RunnableConfig,
    full_name: str | None = None,
    phone: str | None = None,
    address_line1: str | None = None,
    address_line2: str | None = None,
    city: str | None = None,
    state: str | None = None,
    pincode: str | None = None,
) -> dict | str:
    """Change the logged-in customer's name, phone or saved shipping address. Send ONLY the fields the customer
    asked to change. An address needs line1, city, state and a 6-digit pincode (fields already saved are kept).
    Email cannot be changed here. Tell the customer exactly what was changed."""
    uid = _user(config)
    if not uid:
        return NOT_SIGNED_IN
    async with async_session() as db:
        user = await db.get(User, uid)
        changed = []
        if full_name is not None:
            if not full_name.strip():
                return "The name can't be empty."
            user.full_name = full_name.strip()[:255]
            changed.append("name")
        if phone is not None:
            import re
            if not re.match(PHONE_PATTERN, phone.strip()):
                return "That phone number isn't valid: use 10 to 13 digits, optionally starting with +."
            user.phone = phone.strip()
            changed.append("phone")
        parts = {"line1": address_line1, "line2": address_line2, "city": city, "state": state, "pincode": pincode}
        if any(v is not None for v in parts.values()):
            merged = {**(user.address or {}), **{k: v for k, v in parts.items() if v is not None}}
            try:
                user.address = Address.model_validate(merged).model_dump(exclude_none=True)
            except ValidationError as e:
                missing = sorted({str(err["loc"][0]) for err in e.errors()})
                return f"The address isn't complete or valid yet. Need a valid: {', '.join(missing)}."
            changed.append("shipping address")
        if not changed:
            return "Nothing to change: tell me what to update."
        await db.commit()
        return {"updated": changed, "name": user.full_name, "phone": user.phone, "shipping_address": user.address or None}


# ---------------------------------------------------------------------------
# cart
# ---------------------------------------------------------------------------

@tool
async def get_cart(config: RunnableConfig) -> dict | str:
    """What is in the logged-in customer's shopping cart, with prices and the subtotal."""
    uid = _user(config)
    if not uid:
        return NOT_SIGNED_IN
    async with async_session() as db:
        cart = await cart_service.build_cart(db, uid)
    return _cart_summary(cart) if cart.items else "The cart is empty."


@tool
async def add_to_cart(config: RunnableConfig, product_id: str, quantity: int = 1) -> dict | str:
    """Add a product to the customer's cart. product_id must come from search_products or get_product_details.
    Adding a product that is already in the cart increases its quantity. This does NOT buy anything."""
    uid, pid = _user(config), _parse_uuid(product_id)
    if not uid:
        return NOT_SIGNED_IN
    if not pid:
        return "Invalid product_id: use a product_id returned by search_products."
    if not 1 <= quantity <= MAX_QTY_PER_ITEM:
        return f"Quantity must be between 1 and {MAX_QTY_PER_ITEM}."
    async with async_session() as db:
        try:
            cart = await cart_service.add_item(db, uid, pid, quantity)
        except ServiceError as e:
            return f"Could not add to cart: {e.detail}"
    return {"added": True, "cart": _cart_summary(cart)}


@tool
async def remove_from_cart(config: RunnableConfig, product_id: str) -> dict | str:
    """Remove one product from the customer's cart. product_id comes from get_cart."""
    uid, pid = _user(config), _parse_uuid(product_id)
    if not uid:
        return NOT_SIGNED_IN
    if not pid:
        return "Invalid product_id: use a product_id returned by get_cart."
    async with async_session() as db:
        try:
            cart = await cart_service.remove_item(db, uid, pid)
        except ServiceError as e:
            return f"Could not remove: {e.detail}"
    return {"removed": True, "cart": _cart_summary(cart) if cart.items else "The cart is now empty."}


# ---------------------------------------------------------------------------
# orders: place / cancel (two-step, see agent/confirm.py)
# ---------------------------------------------------------------------------

NEXT_STEP = ("Show this summary to the customer and ask them to reply 'yes' to confirm. "
             "Do NOT call this tool again until the customer has answered in their next message.")


@tool
async def place_order(config: RunnableConfig, confirm_order: bool = False) -> dict | str:
    """Place an order for EVERYTHING in the customer's cart (pay on delivery, shipped to the address saved on their
    profile). TWO STEPS: (1) call with confirm_order=false to get a summary, show it, and ask the customer to confirm;
    (2) only after the customer replies yes in a NEW message, call again with confirm_order=true.
    Never use confirm_order=true in the same turn as the summary, and never confirm for the customer."""
    uid = _user(config)
    if not uid:
        return NOT_SIGNED_IN
    async with async_session() as db:
        user = await db.get(User, uid)
        try:
            address = order_service.resolve_address(user, None)
        except ServiceError:
            return ("The customer has no complete shipping address saved. Ask for line1, city, state and 6-digit "
                    "pincode and save it with update_user_profile first.")
        cart = await cart_service.build_cart(db, uid)
    if not cart.items:
        return "The cart is empty: add products first."
    blocked = [f"{i.product.name} ({i.note})" for i in cart.items if not i.available]
    if blocked:
        return "Some cart items can't be ordered right now: " + "; ".join(blocked) + ". Remove or adjust them first."

    details = {"items": sorted([str(i.product.id), i.quantity] for i in cart.items), "address": address}
    shipping = order_service.shipping_cost(cart.subtotal)
    preview = {
        "status": "confirmation_required",
        "items": _cart_summary(cart)["items"],
        "subtotal_inr": _money(cart.subtotal), "shipping_inr": _money(shipping),
        "total_inr": _money(cart.subtotal + shipping),
        "ship_to": address, "payment": "Pay on delivery",
        "next_step": NEXT_STEP,
    }

    if confirm_order:
        problem = await confirm.consume_confirmation(uid, "place_order", details, _turn(config))
        if problem is None:
            async with async_session() as db:
                try:
                    order_id = await order_service.checkout(db, uid, None)
                    order = order_service.order_to_out(await order_service.load_order(db, uid, order_id))
                except ServiceError as e:
                    return f"The order was not placed: {e.detail}"
            return {"status": "order_placed", **_order_summary(order)}
        preview["note"] = f"Not placed yet: {problem}"
    await confirm.request_confirmation(uid, "place_order", details, _turn(config))
    return preview


@tool
async def cancel_order(config: RunnableConfig, order_id: str, confirm_cancel: bool = False) -> dict | str:
    """Cancel one of the customer's orders that has not shipped yet (items go back in stock, nothing is charged).
    order_id comes from get_my_orders. TWO STEPS: (1) call with confirm_cancel=false to get a summary, show it, and ask
    the customer to confirm; (2) only after the customer replies yes in a NEW message, call again with confirm_cancel=true.
    Never use confirm_cancel=true in the same turn as the summary, and never confirm for the customer."""
    uid, oid = _user(config), _parse_uuid(order_id)
    if not uid:
        return NOT_SIGNED_IN
    if not oid:
        return "Invalid order id: use an order_id returned by get_my_orders."
    async with async_session() as db:
        try:
            order = order_service.order_to_out(await order_service.load_order(db, uid, oid))   # also enforces ownership
        except ServiceError as e:
            return e.detail
    if not order.can_cancel:
        return (f"This order is already {order.status}"
                + (" and can't be cancelled." if order.status != "cancelled" else "."))

    details = {"order_id": str(oid)}
    preview = {"status": "confirmation_required", "order": _order_summary(order), "next_step": NEXT_STEP}
    if confirm_cancel:
        problem = await confirm.consume_confirmation(uid, "cancel_order", details, _turn(config))
        if problem is None:
            async with async_session() as db:
                try:
                    cancelled = order_service.order_to_out(await order_service.cancel(db, uid, oid))
                except ServiceError as e:
                    return f"The order was not cancelled: {e.detail}"
            return {"status": "order_cancelled", **_order_summary(cancelled)}
        preview["note"] = f"Not cancelled yet: {problem}"
    await confirm.request_confirmation(uid, "cancel_order", details, _turn(config))
    return preview


TOOLS = [
    search_products, get_product_details, compare_products, search_policies,
    get_recommendations,
    get_user_profile, update_user_profile,
    get_cart, add_to_cart, remove_from_cart,
    place_order, get_my_orders, cancel_order,
]
