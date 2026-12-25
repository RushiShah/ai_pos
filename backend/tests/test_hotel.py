from datetime import date, timedelta

from tests.pos_helpers import API, product
from tests.test_services import get, pay_bill, post, setup

TODAY = date.today()
day = lambda n: (TODAY + timedelta(days=n)).isoformat()  # noqa: E731


def hotel(signup, app):
    owner, till, branch, guest = setup(signup, app, "hospitality")
    night = product(owner, "Double room night", "100", type="service", track_stock=False)
    kind = post(owner, "/hotel/room-types", {"name": "Double", "product_id": night["id"], "sleeps": 2}, 201)
    room = post(owner, "/hotel/rooms", {"branch_id": branch, "room_type_id": kind["id"], "number": "101"}, 201)
    return owner, till, branch, guest, kind, room


def book(owner, branch, guest, kind, arrives, departs, status=201):
    return post(owner, "/hotel/stays", {"branch_id": branch, "customer_id": guest["id"], "room_type_id": kind["id"],
                                        "arrives": arrives, "departs": departs, "adults": 2}, status)


def test_a_guest_books_checks_in_runs_up_a_folio_and_pays_at_the_till(signup, app):
    owner, till, branch, guest, kind, room = hotel(signup, app)
    stay = book(owner, branch, guest, kind, day(0), day(2))
    assert stay["status"] == "booked" and stay["nights"] == 2 and stay["total"] == "200.00"
    assert get(owner, "/hotel/availability", branch_id=branch, arrives=day(0), departs=day(1))[0]["free"] == 0
    assert book(owner, branch, guest, kind, day(1), day(3), 409)["error"]["code"] == "conflict"
    book(owner, branch, guest, kind, day(2), day(3))  # the room is free again that night
    path = f"/hotel/stays/{stay['id']}"
    assert post(owner, f"{path}/check-in", {"room_id": room["id"]})["status"] == "in_house"
    dinner = product(owner, "Dinner", "25", type="service", track_stock=False)
    charged = post(owner, f"{path}/charges", {"product_id": dinner["id"], "quantity": "2"})
    assert charged["total"] == "250.00"
    wrong = post(owner, f"{path}/charges", {"product_id": dinner["id"], "quantity": "1"})["charges"][-1]
    assert post(owner, f"{path}/charges/{wrong['id']}/void", {"reason": "Not theirs"})["total"] == "250.00"
    left = post(owner, f"{path}/check-out")
    assert left["status"] == "checked_out" and left["payment"] == "billed" and left["bill"]["total"] == "250.00"
    assert get(owner, "/hotel/rooms", branch_id=branch)[0]["housekeeping"] == "dirty"
    pay_bill(till, owner, left["bill"]["document_id"], guest)
    assert get(owner, path)["payment"] == "paid"


def test_check_in_needs_a_clean_free_room_and_the_module(signup, app, member):
    owner, till, branch, guest, kind, room = hotel(signup, app)
    stay = book(owner, branch, guest, kind, day(0), day(1))
    path = f"/hotel/stays/{stay['id']}"
    post(owner, f"/hotel/rooms/{room['id']}/housekeeping", {"state": "dirty"})
    assert post(owner, f"{path}/check-in", {"room_id": room["id"]}, 409)
    post(owner, f"/hotel/rooms/{room['id']}/housekeeping", {"state": "clean"})
    post(owner, f"{path}/check-in", {"room_id": room["id"]})
    post(owner, f"{path}/cancel", {}, 409)  # someone is in the room
    later = book(owner, branch, guest, kind, day(1), day(2))
    assert post(owner, f"/hotel/stays/{later['id']}/cancel")["status"] == "cancelled"
    book(owner, branch, guest, kind, day(5), day(5), 422)
    post(owner, "/modules/hospitality/deactivate")
    assert owner.get(f"{API}/hotel/rooms", params={"branch_id": branch}).status_code == 403
