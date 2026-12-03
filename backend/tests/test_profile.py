import uuid

from sqlalchemy import select

from app.core.database import async_session
from app.models.cart import CartItem
from app.models.order import Order
from app.services import recommendations
from app.models.product import Product
from sqlalchemy import update
from tests.test_catalog import admin_headers, catalog, customer_headers  # noqa: F401  (fixtures)
from tests.test_orders import ADDRESS, _place, add, second_user

# ---------------- profile ----------------


async def test_profile_requires_login(client):
    assert (await client.get("/profile")).status_code == 401
    assert (await client.patch("/profile", json={"full_name": "X"})).status_code == 401


async def test_new_profile_has_no_address(client, customer_headers):
    body = (await client.get("/profile", headers=customer_headers)).json()
    assert body["email"] == "alice@example.com" and body["full_name"] == "Alice"
    assert body["address"] is None and body["phone"] is None


async def test_update_profile_fields(client, customer_headers):
    resp = await client.patch("/profile", headers=customer_headers,
                              json={"full_name": "  Alice Sharma ", "phone": "+919876543210", "address": ADDRESS})
    assert resp.status_code == 200
    body = (await client.get("/profile", headers=customer_headers)).json()
    assert body["full_name"] == "Alice Sharma" and body["phone"] == "+919876543210"
    assert body["address"]["city"] == "Pune"


async def test_partial_update_changes_only_what_was_sent(client, customer_headers):
    await client.patch("/profile", json={"phone": "9876543210", "address": ADDRESS}, headers=customer_headers)
    await client.patch("/profile", json={"full_name": "Alice B"}, headers=customer_headers)
    body = (await client.get("/profile", headers=customer_headers)).json()
    assert body["full_name"] == "Alice B" and body["phone"] == "9876543210" and body["address"]["pincode"] == "411001"


async def test_profile_validation(client, customer_headers):
    assert (await client.patch("/profile", json={"phone": "abc"}, headers=customer_headers)).status_code == 422
    assert (await client.patch("/profile", json={"address": {**ADDRESS, "pincode": "1234"}}, headers=customer_headers)).status_code == 422
    assert (await client.patch("/profile", json={"address": {"line1": "x"}}, headers=customer_headers)).status_code == 422
    assert (await client.patch("/profile", json={"full_name": ""}, headers=customer_headers)).status_code == 422


async def test_email_cannot_be_changed_via_profile(client, customer_headers):
    await client.patch("/profile", json={"email": "evil@example.com", "full_name": "A"}, headers=customer_headers)
    assert (await client.get("/profile", headers=customer_headers)).json()["email"] == "alice@example.com"


async def test_profiles_are_per_user(client, customer_headers, register, login):
    await client.patch("/profile", json={"phone": "9876543210"}, headers=customer_headers)
    bob = await second_user(register, login)
    assert (await client.get("/profile", headers=bob)).json()["phone"] is None


# ---------------- recommendations (service) ----------------

async def _uid(email="alice@example.com"):
    from app.models.user import User
    async with async_session() as db:
        return await db.scalar(select(User.id).where(User.email == email))


async def _rate(product, rating):
    async with async_session() as db:
        await db.execute(update(Product).where(Product.id == uuid.UUID(product["id"])).values(avg_rating=rating))
        await db.commit()


async def test_recommendations_without_history_are_top_rated(client, customer_headers, catalog):
    await _rate(catalog["earbuds"], 4.8)
    await _rate(catalog["runner"], 4.1)
    async with async_session() as db:
        reason, products = await recommendations.recommend(db, await _uid(), 5)
    assert "no order history" in reason
    assert [p.name for p in products] == ["Wireless Earbuds", "Trail Running Shoes"]   # loafer: out of stock, old: inactive


async def test_recommendations_follow_purchase_history(client, customer_headers, admin_headers, catalog):
    # Alice bought shoes; another in-stock pair exists, and audio is rated higher overall.
    boots = (await client.post("/products", headers=admin_headers, json={
        "name": "Hiking Boots", "price": "3000", "stock_quantity": 5, "category_id": catalog["shoes"]["id"]})).json()
    await _rate(boots, 4.0)
    await _rate(catalog["earbuds"], 5.0)
    await _place(client, customer_headers, catalog["runner"])
    async with async_session() as db:
        reason, products = await recommendations.recommend(db, await _uid(), 5)
    assert "Footwear" in reason
    assert [p.name for p in products] == ["Hiking Boots"]     # same category, and not the one already bought


async def test_recommendations_skip_cancelled_orders_and_cart_items(client, customer_headers, catalog):
    oid = await _place(client, customer_headers, catalog["runner"])
    await client.post(f"/orders/{oid}/cancel", headers=customer_headers)
    await add(client, customer_headers, catalog["earbuds"])
    async with async_session() as db:
        reason, products = await recommendations.recommend(db, await _uid(), 5)
    assert "no order history" in reason                       # cancelled order is not a signal
    assert "Wireless Earbuds" not in [p.name for p in products]   # already in the cart
