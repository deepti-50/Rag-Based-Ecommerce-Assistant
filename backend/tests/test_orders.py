import asyncio
import uuid

from sqlalchemy import select, update

from app.core.database import async_session
from app.models.order import Order
from app.models.product import Product
from tests.conftest import bearer
from tests.test_catalog import admin_headers, catalog, customer_headers  # noqa: F401  (fixtures)

ADDRESS = {"line1": "12 MG Road", "city": "Pune", "state": "Maharashtra", "pincode": "411001"}


async def add(client, headers, product, quantity=1):
    resp = await client.post("/cart/items", json={"product_id": product["id"], "quantity": quantity}, headers=headers)
    assert resp.status_code == 200, resp.text


async def stock_of(client, product) -> int:
    return (await client.get(f"/products/{product['id']}")).json()["stock_quantity"]


async def second_user(register, login, email="bob@example.com"):
    await register(email)
    return bearer((await login(email)).json()["access_token"])


async def cheap_product(client, admin_headers, catalog, price, stock=20, name="Cheap Thing"):
    resp = await client.post("/products", headers=admin_headers, json={
        "name": name, "price": price, "stock_quantity": stock, "category_id": catalog["audio"]["id"]})
    return resp.json()


# ---------------- checkout ----------------

async def test_orders_require_login(client):
    assert (await client.get("/orders")).status_code == 401
    assert (await client.post("/orders")).status_code == 401
    assert (await client.post(f"/orders/{uuid.uuid4()}/cancel")).status_code == 401


async def test_checkout_with_empty_cart_is_400(client, customer_headers):
    resp = await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)
    assert resp.status_code == 400 and "empty" in resp.json()["detail"]


async def test_checkout_needs_an_address(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"])
    resp = await client.post("/orders", headers=customer_headers)           # no body, none on profile
    assert resp.status_code == 400 and "shipping address" in resp.json()["detail"]
    assert (await client.get("/cart", headers=customer_headers)).json()["item_count"] == 1   # cart untouched


async def test_checkout_rejects_bad_pincode(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"])
    resp = await client.post("/orders", json={"shipping_address": {**ADDRESS, "pincode": "12"}}, headers=customer_headers)
    assert resp.status_code == 422


async def test_checkout_creates_order_deducts_stock_and_empties_cart(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 2)        # 2 x 2499 = 4998
    await add(client, customer_headers, catalog["earbuds"], 1)       # 1499
    resp = await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)
    assert resp.status_code == 201, resp.text
    o = resp.json()
    assert o["status"] == "confirmed" and o["payment_status"] == "pay_on_delivery"
    assert o["subtotal"] == "6497.00" and o["shipping_cost"] == "0.00" and o["total_amount"] == "6497.00"
    assert {(i["name"], i["quantity"]) for i in o["items"]} == {("Trail Running Shoes", 2), ("Wireless Earbuds", 1)}
    assert o["shipping_address"]["city"] == "Pune" and o["can_cancel"] is True

    assert await stock_of(client, catalog["runner"]) == 8
    assert await stock_of(client, catalog["earbuds"]) == 49
    assert (await client.get("/cart", headers=customer_headers)).json()["items"] == []


async def test_small_orders_pay_shipping_and_big_ones_dont(client, customer_headers, admin_headers, catalog):
    small = await cheap_product(client, admin_headers, catalog, "500.00", name="Small")
    exact = await cheap_product(client, admin_headers, catalog, "999.00", name="Exact")
    await add(client, customer_headers, small)
    o1 = (await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)).json()
    assert o1["shipping_cost"] == "49.00" and o1["total_amount"] == "549.00"
    await add(client, customer_headers, exact)
    o2 = (await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)).json()
    assert o2["shipping_cost"] == "0.00" and o2["total_amount"] == "999.00"      # free from ₹999


async def test_checkout_uses_profile_address_when_none_sent(client, customer_headers, catalog):
    await client.patch("/profile", json={"address": ADDRESS}, headers=customer_headers)
    await add(client, customer_headers, catalog["runner"])
    resp = await client.post("/orders", headers=customer_headers)
    assert resp.status_code == 201 and resp.json()["shipping_address"]["pincode"] == "411001"


async def test_checkout_fails_cleanly_if_stock_dropped_since_adding(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 5)
    async with async_session() as db:
        await db.execute(update(Product).where(Product.id == uuid.UUID(catalog["runner"]["id"])).values(stock_quantity=2))
        await db.commit()
    resp = await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)
    assert resp.status_code == 409 and "only 2" in resp.json()["detail"]
    assert await stock_of(client, catalog["runner"]) == 2                                       # untouched
    assert (await client.get("/cart", headers=customer_headers)).json()["items"][0]["quantity"] == 5
    assert (await client.get("/orders", headers=customer_headers)).json() == []                 # no half-made order


async def test_checkout_rejects_deactivated_product(client, customer_headers, admin_headers, catalog):
    await add(client, customer_headers, catalog["earbuds"])
    await client.delete(f"/products/{catalog['earbuds']['id']}", headers=admin_headers)
    resp = await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)
    assert resp.status_code == 409 and "no longer available" in resp.json()["detail"]


async def test_order_keeps_the_price_paid_even_if_price_changes_later(client, customer_headers, admin_headers, catalog):
    await add(client, customer_headers, catalog["runner"])
    oid = (await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)).json()["id"]
    await client.patch(f"/products/{catalog['runner']['id']}", json={"price": "1.00"}, headers=admin_headers)
    o = (await client.get(f"/orders/{oid}", headers=customer_headers)).json()
    assert o["items"][0]["unit_price"] == "2499.00" and o["total_amount"] == "2499.00"


async def test_second_checkout_does_not_double_order(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"])
    assert (await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)).status_code == 201
    assert (await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)).status_code == 400
    assert len((await client.get("/orders", headers=customer_headers)).json()) == 1


async def test_two_buyers_one_last_item_exactly_one_wins(client, customer_headers, admin_headers, catalog, register, login):
    last = await cheap_product(client, admin_headers, catalog, "1500.00", stock=1, name="Last One")
    bob = await second_user(register, login)
    await add(client, customer_headers, last)        # both can add: stock is checked again at checkout
    await add(client, bob, last)
    r = await asyncio.gather(
        client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers),
        client.post("/orders", json={"shipping_address": ADDRESS}, headers=bob),
    )
    assert sorted(x.status_code for x in r) == [201, 409]
    assert await stock_of(client, last) == 0          # never oversold, never negative


# ---------------- reading orders ----------------

async def test_list_and_get_orders_newest_first(client, customer_headers, catalog):
    for p in (catalog["runner"], catalog["earbuds"]):
        await add(client, customer_headers, p)
        await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)
    orders = (await client.get("/orders", headers=customer_headers)).json()
    assert [o["items"][0]["name"] for o in orders] == ["Wireless Earbuds", "Trail Running Shoes"]
    one = (await client.get(f"/orders/{orders[0]['id']}", headers=customer_headers)).json()
    assert one["id"] == orders[0]["id"]


async def test_orders_are_private_per_user(client, customer_headers, catalog, register, login):
    await add(client, customer_headers, catalog["runner"])
    oid = (await client.post("/orders", json={"shipping_address": ADDRESS}, headers=customer_headers)).json()["id"]
    bob = await second_user(register, login)
    assert (await client.get("/orders", headers=bob)).json() == []
    assert (await client.get(f"/orders/{oid}", headers=bob)).status_code == 404
    assert (await client.post(f"/orders/{oid}/cancel", headers=bob)).status_code == 404
    assert (await client.get(f"/orders/{oid}", headers=customer_headers)).json()["status"] == "confirmed"


# ---------------- cancelling ----------------

async def _place(client, headers, product, qty=1):
    await add(client, headers, product, qty)
    return (await client.post("/orders", json={"shipping_address": ADDRESS}, headers=headers)).json()["id"]


async def test_cancel_restores_stock(client, customer_headers, catalog):
    oid = await _place(client, customer_headers, catalog["runner"], 3)
    assert await stock_of(client, catalog["runner"]) == 7
    resp = await client.post(f"/orders/{oid}/cancel", headers=customer_headers)
    assert resp.status_code == 200
    o = resp.json()
    assert o["status"] == "cancelled" and o["payment_status"] == "not_charged" and o["can_cancel"] is False
    assert await stock_of(client, catalog["runner"]) == 10


async def test_cancelling_twice_is_409_and_does_not_restock_twice(client, customer_headers, catalog):
    oid = await _place(client, customer_headers, catalog["runner"], 3)
    await client.post(f"/orders/{oid}/cancel", headers=customer_headers)
    resp = await client.post(f"/orders/{oid}/cancel", headers=customer_headers)
    assert resp.status_code == 409 and "already cancelled" in resp.json()["detail"]
    assert await stock_of(client, catalog["runner"]) == 10


async def test_cannot_cancel_after_shipping(client, customer_headers, catalog):
    oid = await _place(client, customer_headers, catalog["runner"], 2)
    async with async_session() as db:
        await db.execute(update(Order).where(Order.id == uuid.UUID(oid)).values(status="shipped"))
        await db.commit()
    resp = await client.post(f"/orders/{oid}/cancel", headers=customer_headers)
    assert resp.status_code == 409 and "shipped" in resp.json()["detail"]
    assert await stock_of(client, catalog["runner"]) == 8


async def test_cancel_unknown_order_is_404(client, customer_headers):
    assert (await client.post(f"/orders/{uuid.uuid4()}/cancel", headers=customer_headers)).status_code == 404
