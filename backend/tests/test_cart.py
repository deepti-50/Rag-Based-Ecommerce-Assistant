import asyncio
import uuid

from sqlalchemy import update

from app.core.database import async_session
from app.models.product import Product
from tests.conftest import bearer
from tests.test_catalog import admin_headers, catalog, customer_headers  # noqa: F401  (fixtures)


async def add(client, headers, product, quantity=None):
    body = {"product_id": product["id"]}
    if quantity is not None:
        body["quantity"] = quantity
    return await client.post("/cart/items", json=body, headers=headers)


def qty(cart, product):
    return next(i["quantity"] for i in cart["items"] if i["product"]["id"] == product["id"])


# ---------------- access ----------------

async def test_cart_requires_login(client):
    assert (await client.get("/cart")).status_code == 401
    assert (await client.post("/cart/items", json={"product_id": str(uuid.uuid4())})).status_code == 401
    assert (await client.delete("/cart")).status_code == 401


async def test_new_user_has_empty_cart(client, customer_headers):
    body = (await client.get("/cart", headers=customer_headers)).json()
    assert body == {"items": [], "item_count": 0, "subtotal": "0"}


# ---------------- adding ----------------

async def test_add_defaults_to_one_and_returns_cart(client, customer_headers, catalog):
    resp = await add(client, customer_headers, catalog["runner"])
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["items"]) == 1
    line = body["items"][0]
    assert line["product"]["name"] == "Trail Running Shoes"
    assert line["quantity"] == 1 and line["line_total"] == "2499.00" and line["available"] is True
    assert body["item_count"] == 1 and body["subtotal"] == "2499.00"


async def test_adding_same_product_again_increases_quantity(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 2)
    body = (await add(client, customer_headers, catalog["runner"], 3)).json()
    assert len(body["items"]) == 1 and qty(body, catalog["runner"]) == 5
    assert body["subtotal"] == "12495.00"


async def test_subtotal_sums_all_lines(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 2)      # 2 x 2499 = 4998
    body = (await add(client, customer_headers, catalog["earbuds"], 3)).json()  # 3 x 1499 = 4497
    assert body["subtotal"] == "9495.00" and body["item_count"] == 5


async def test_add_rejects_bad_quantity(client, customer_headers, catalog):
    for bad in (0, -1, 100):
        assert (await add(client, customer_headers, catalog["runner"], bad)).status_code == 422


async def test_add_unknown_product_is_404(client, customer_headers):
    assert (await add(client, customer_headers, {"id": str(uuid.uuid4())})).status_code == 404


async def test_cannot_add_deactivated_product(client, customer_headers, catalog):
    assert (await add(client, customer_headers, catalog["old"])).status_code == 404


async def test_cannot_add_out_of_stock_product(client, customer_headers, catalog):
    resp = await add(client, customer_headers, catalog["loafer"])
    assert resp.status_code == 409 and resp.json()["detail"] == "Out of stock"


async def test_cannot_add_more_than_stock_and_cart_is_unchanged(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 8)               # stock is 10
    resp = await add(client, customer_headers, catalog["runner"], 3)        # would be 11
    assert resp.status_code == 409 and resp.json()["detail"] == "Only 10 in stock"
    cart = (await client.get("/cart", headers=customer_headers)).json()
    assert qty(cart, catalog["runner"]) == 8                                # rolled back


async def test_can_add_exactly_up_to_stock(client, customer_headers, catalog):
    assert (await add(client, customer_headers, catalog["runner"], 10)).status_code == 200


async def test_simultaneous_adds_are_both_counted(client, customer_headers, catalog):
    r = await asyncio.gather(*[add(client, customer_headers, catalog["earbuds"]) for _ in range(5)])
    assert all(x.status_code == 200 for x in r)
    cart = (await client.get("/cart", headers=customer_headers)).json()
    assert qty(cart, catalog["earbuds"]) == 5


# ---------------- changing quantity ----------------

async def test_set_quantity(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 2)
    resp = await client.patch(f"/cart/items/{catalog['runner']['id']}", json={"quantity": 7}, headers=customer_headers)
    assert resp.status_code == 200 and qty(resp.json(), catalog["runner"]) == 7


async def test_set_quantity_can_decrease(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 5)
    resp = await client.patch(f"/cart/items/{catalog['runner']['id']}", json={"quantity": 1}, headers=customer_headers)
    assert qty(resp.json(), catalog["runner"]) == 1


async def test_set_quantity_over_stock_is_409(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 2)
    resp = await client.patch(f"/cart/items/{catalog['runner']['id']}", json={"quantity": 11}, headers=customer_headers)
    assert resp.status_code == 409
    cart = (await client.get("/cart", headers=customer_headers)).json()
    assert qty(cart, catalog["runner"]) == 2


async def test_set_quantity_rejects_zero(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"])
    resp = await client.patch(f"/cart/items/{catalog['runner']['id']}", json={"quantity": 0}, headers=customer_headers)
    assert resp.status_code == 422        # use DELETE to remove a line


async def test_set_quantity_of_item_not_in_cart_is_404(client, customer_headers, catalog):
    resp = await client.patch(f"/cart/items/{catalog['runner']['id']}", json={"quantity": 2}, headers=customer_headers)
    assert resp.status_code == 404


# ---------------- removing ----------------

async def test_remove_item(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"])
    await add(client, customer_headers, catalog["earbuds"])
    resp = await client.delete(f"/cart/items/{catalog['runner']['id']}", headers=customer_headers)
    assert resp.status_code == 200
    assert [i["product"]["name"] for i in resp.json()["items"]] == ["Wireless Earbuds"]


async def test_remove_item_not_in_cart_is_404(client, customer_headers, catalog):
    resp = await client.delete(f"/cart/items/{catalog['runner']['id']}", headers=customer_headers)
    assert resp.status_code == 404


async def test_clear_cart(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"])
    await add(client, customer_headers, catalog["earbuds"])
    assert (await client.delete("/cart", headers=customer_headers)).status_code == 204
    assert (await client.get("/cart", headers=customer_headers)).json()["items"] == []


# ---------------- isolation ----------------

async def test_carts_are_private_per_user(client, customer_headers, catalog, register, login):
    await add(client, customer_headers, catalog["runner"], 2)
    await register("bob@example.com")
    bob = bearer((await login("bob@example.com")).json()["access_token"])

    assert (await client.get("/cart", headers=bob)).json()["items"] == []
    # Bob can't touch Alice's line, and his own add doesn't change hers.
    assert (await client.delete(f"/cart/items/{catalog['runner']['id']}", headers=bob)).status_code == 404
    await add(client, bob, catalog["runner"], 1)
    alice = (await client.get("/cart", headers=customer_headers)).json()
    assert qty(alice, catalog["runner"]) == 2


# ---------------- products changing after they're in the cart ----------------

async def test_deactivated_product_is_flagged_and_excluded_from_total(client, customer_headers, admin_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 1)      # 2499
    await add(client, customer_headers, catalog["earbuds"], 2)     # 2998
    await client.delete(f"/products/{catalog['earbuds']['id']}", headers=admin_headers)
    body = (await client.get("/cart", headers=customer_headers)).json()
    gone = next(i for i in body["items"] if i["product"]["name"] == "Wireless Earbuds")
    assert gone["available"] is False and gone["note"] == "No longer available"
    assert body["subtotal"] == "2499.00" and body["item_count"] == 1


async def test_stock_dropping_below_cart_quantity_is_flagged(client, customer_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 5)
    async with async_session() as db:
        await db.execute(update(Product).where(Product.id == uuid.UUID(catalog["runner"]["id"])).values(stock_quantity=2))
        await db.commit()
    body = (await client.get("/cart", headers=customer_headers)).json()
    line = body["items"][0]
    assert line["available"] is False and line["note"] == "Only 2 left"
    assert body["subtotal"] == "0"


async def test_price_change_is_reflected_in_cart(client, customer_headers, admin_headers, catalog):
    await add(client, customer_headers, catalog["runner"], 2)
    await client.patch(f"/products/{catalog['runner']['id']}", json={"price": "1000.00"}, headers=admin_headers)
    body = (await client.get("/cart", headers=customer_headers)).json()
    assert body["subtotal"] == "2000.00"       # always the live price, never a stale copy
