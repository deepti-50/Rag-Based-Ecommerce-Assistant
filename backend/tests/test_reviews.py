import uuid

from sqlalchemy import update

from app.core.database import async_session
from app.models.order import Order
from tests.conftest import bearer
from tests.test_catalog import admin_headers, catalog, customer_headers  # noqa: F401  (fixtures)
from tests.test_orders import ADDRESS, add, second_user


async def buy(client, headers, product):
    await client.patch("/profile", json={"address": ADDRESS}, headers=headers)
    await add(client, headers, product)
    return (await client.post("/orders", headers=headers)).json()["id"]


def url(product):
    return f"/products/{product['id']}/reviews"


async def rating_of(client, product):
    return (await client.get(f"/products/{product['id']}")).json()["avg_rating"]


# ---------------- who can write ----------------

async def test_writing_requires_login(client, catalog):
    assert (await client.put(url(catalog["runner"]), json={"rating": 5})).status_code == 401
    assert (await client.delete(url(catalog["runner"]))).status_code == 401


async def test_cannot_review_something_you_did_not_buy(client, customer_headers, catalog):
    resp = await client.put(url(catalog["runner"]), json={"rating": 5}, headers=customer_headers)
    assert resp.status_code == 403 and "bought" in resp.json()["detail"]
    assert (await client.get(url(catalog["runner"]))).json()["total"] == 0


async def test_a_cancelled_order_does_not_count_as_a_purchase(client, customer_headers, catalog):
    oid = await buy(client, customer_headers, catalog["runner"])
    await client.post(f"/orders/{oid}/cancel", headers=customer_headers)
    assert (await client.put(url(catalog["runner"]), json={"rating": 5}, headers=customer_headers)).status_code == 403


async def test_buying_one_product_does_not_allow_reviewing_another(client, customer_headers, catalog):
    await buy(client, customer_headers, catalog["runner"])
    assert (await client.put(url(catalog["earbuds"]), json={"rating": 5}, headers=customer_headers)).status_code == 403


async def test_unknown_or_deactivated_product_is_404(client, customer_headers, admin_headers, catalog):
    await buy(client, customer_headers, catalog["earbuds"])
    await client.delete(f"/products/{catalog['earbuds']['id']}", headers=admin_headers)
    assert (await client.put(url(catalog["earbuds"]), json={"rating": 5}, headers=customer_headers)).status_code == 404
    assert (await client.get(f"/products/{uuid.uuid4()}/reviews")).status_code == 404


# ---------------- writing ----------------

async def test_buyer_can_review_and_product_rating_updates(client, customer_headers, catalog):
    await buy(client, customer_headers, catalog["runner"])
    assert await rating_of(client, catalog["runner"]) == 0
    resp = await client.put(url(catalog["runner"]), json={"rating": 4, "review_text": "  Grippy and light  "}, headers=customer_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["rating"] == 4 and body["review_text"] == "Grippy and light" and body["reviewer"] == "Alice"
    assert await rating_of(client, catalog["runner"]) == 4.0


async def test_reviewing_again_replaces_it(client, customer_headers, catalog):
    await buy(client, customer_headers, catalog["runner"])
    await client.put(url(catalog["runner"]), json={"rating": 2, "review_text": "Meh"}, headers=customer_headers)
    await client.put(url(catalog["runner"]), json={"rating": 5, "review_text": "Changed my mind"}, headers=customer_headers)
    page = (await client.get(url(catalog["runner"]))).json()
    assert page["total"] == 1 and page["items"][0]["rating"] == 5 and page["items"][0]["review_text"] == "Changed my mind"
    assert await rating_of(client, catalog["runner"]) == 5.0


async def test_rating_is_the_average_of_all_reviewers(client, customer_headers, catalog, register, login):
    bob = await second_user(register, login)
    await buy(client, customer_headers, catalog["runner"])
    await buy(client, bob, catalog["runner"])
    await client.put(url(catalog["runner"]), json={"rating": 5}, headers=customer_headers)
    await client.put(url(catalog["runner"]), json={"rating": 2}, headers=bob)
    assert await rating_of(client, catalog["runner"]) == 3.5


async def test_review_without_text_is_fine(client, customer_headers, catalog):
    await buy(client, customer_headers, catalog["runner"])
    resp = await client.put(url(catalog["runner"]), json={"rating": 3}, headers=customer_headers)
    assert resp.status_code == 200 and resp.json()["review_text"] is None


async def test_review_validation(client, customer_headers, catalog):
    await buy(client, customer_headers, catalog["runner"])
    for bad in ({"rating": 0}, {"rating": 6}, {"rating": "five"}, {}, {"rating": 5, "review_text": "x" * 1001}):
        assert (await client.put(url(catalog["runner"]), json=bad, headers=customer_headers)).status_code == 422, bad


# ---------------- reading ----------------

async def test_reviews_are_public_with_summary_and_no_email(client, customer_headers, catalog, register, login):
    bob = await second_user(register, login)
    await client.patch("/profile", json={"full_name": "Alice Sharma"}, headers=customer_headers)
    await buy(client, customer_headers, catalog["runner"])
    await buy(client, bob, catalog["runner"])
    await client.put(url(catalog["runner"]), json={"rating": 5, "review_text": "Great"}, headers=customer_headers)
    await client.put(url(catalog["runner"]), json={"rating": 3}, headers=bob)
    page = (await client.get(url(catalog["runner"]))).json()      # no auth header
    assert page["total"] == 2 and page["average"] == 4.0
    assert page["distribution"] == {"1": 0, "2": 0, "3": 1, "4": 0, "5": 1}
    assert {r["reviewer"] for r in page["items"]} == {"Alice S.", "Alice"}    # Bob's account name is also "Alice"
    assert "@" not in str(page)


async def test_review_list_paginates_newest_first(client, customer_headers, catalog, register, login):
    for i in range(3):
        email = f"u{i}@example.com"
        h = await second_user(register, login, email)
        await buy(client, h, catalog["runner"])
        await client.put(url(catalog["runner"]), json={"rating": 1 + i, "review_text": f"r{i}"}, headers=h)
    page1 = (await client.get(url(catalog["runner"]) + "?limit=2")).json()
    page2 = (await client.get(url(catalog["runner"]) + "?limit=2&offset=2")).json()
    assert [r["review_text"] for r in page1["items"]] == ["r2", "r1"]
    assert [r["review_text"] for r in page2["items"]] == ["r0"] and page1["total"] == 3
    assert (await client.get(url(catalog["runner"]) + "?limit=0")).status_code == 422


async def test_my_review(client, customer_headers, catalog):
    assert (await client.get(url(catalog["runner"]) + "/mine", headers=customer_headers)).status_code == 404
    await buy(client, customer_headers, catalog["runner"])
    await client.put(url(catalog["runner"]), json={"rating": 4}, headers=customer_headers)
    assert (await client.get(url(catalog["runner"]) + "/mine", headers=customer_headers)).json()["rating"] == 4
    assert (await client.get(url(catalog["runner"]) + "/mine")).status_code == 401


# ---------------- deleting ----------------

async def test_delete_removes_it_and_recomputes_rating(client, customer_headers, catalog, register, login):
    bob = await second_user(register, login)
    await buy(client, customer_headers, catalog["runner"])
    await buy(client, bob, catalog["runner"])
    await client.put(url(catalog["runner"]), json={"rating": 5}, headers=customer_headers)
    await client.put(url(catalog["runner"]), json={"rating": 1}, headers=bob)
    assert await rating_of(client, catalog["runner"]) == 3.0
    assert (await client.delete(url(catalog["runner"]), headers=bob)).status_code == 204
    assert await rating_of(client, catalog["runner"]) == 5.0
    assert (await client.delete(url(catalog["runner"]), headers=customer_headers)).status_code == 204
    assert await rating_of(client, catalog["runner"]) == 0           # no reviews left
    assert (await client.delete(url(catalog["runner"]), headers=customer_headers)).status_code == 404


async def test_you_cannot_delete_someone_elses_review(client, customer_headers, catalog, register, login):
    bob = await second_user(register, login)
    await buy(client, customer_headers, catalog["runner"])
    await client.put(url(catalog["runner"]), json={"rating": 5}, headers=customer_headers)
    assert (await client.delete(url(catalog["runner"]), headers=bob)).status_code == 404     # bob has none of his own
    assert (await client.get(url(catalog["runner"]))).json()["total"] == 1


async def test_assistant_sees_review_ratings(client, customer_headers, catalog):
    from app.agent import tools as agent_tools
    await buy(client, customer_headers, catalog["runner"])
    await client.put(url(catalog["runner"]), json={"rating": 5, "review_text": "Lovely"}, headers=customer_headers)
    d = await agent_tools.get_product_details.ainvoke({"product_id": catalog["runner"]["id"]}, config={})
    assert d["rating"] == 5.0 and d["recent_reviews"] == [{"rating": 5, "text": "Lovely"}]
