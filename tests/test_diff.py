from price_watch.diff import compare, format_price
from price_watch.models import Change, ChangeKind, Snapshot


def snap(product_id="a", title="Book A", price_cents=1000, in_stock=True) -> Snapshot:
    return Snapshot(product_id, title, price_cents, in_stock)


def by_id(*snapshots: Snapshot) -> dict[str, Snapshot]:
    return {s.product_id: s for s in snapshots}


def test_same_data_has_no_changes():
    data = by_id(snap("a"), snap("b"))
    assert compare(data, data) == []


def test_product_only_in_new_run_is_new():
    assert compare({}, by_id(snap("a", price_cents=500))) == [
        Change("a", "Book A", ChangeKind.NEW, None, 500)
    ]


def test_product_only_in_old_run_is_removed():
    assert compare(by_id(snap("a", price_cents=500)), {}) == [
        Change("a", "Book A", ChangeKind.REMOVED, 500, None)
    ]


def test_removed_can_be_turned_off():
    assert compare(by_id(snap("a")), {}, same_scope=False) == []


def test_price_down_and_price_up():
    assert compare(by_id(snap(price_cents=5177)), by_id(snap(price_cents=4500))) == [
        Change("a", "Book A", ChangeKind.PRICE_DOWN, 5177, 4500)
    ]
    assert compare(by_id(snap(price_cents=4500)), by_id(snap(price_cents=5177))) == [
        Change("a", "Book A", ChangeKind.PRICE_UP, 4500, 5177)
    ]


def test_stock_changes():
    out = by_id(snap(in_stock=False))
    back = by_id(snap(in_stock=True))
    assert [c.kind for c in compare(out, back)] == [ChangeKind.BACK_IN_STOCK]
    assert [c.kind for c in compare(back, out)] == [ChangeKind.OUT_OF_STOCK]


def test_price_and_stock_change_together_give_two_rows():
    old = by_id(snap(price_cents=1000, in_stock=False))
    new = by_id(snap(price_cents=800, in_stock=True))
    assert [c.kind for c in compare(old, new)] == [
        ChangeKind.PRICE_DOWN,
        ChangeKind.BACK_IN_STOCK,
    ]


def test_new_title_is_reported():
    old = by_id(snap(title="Old title", price_cents=1000))
    new = by_id(snap(title="New title", price_cents=900))
    assert compare(old, new)[0].title == "New title"


def test_order_is_stable_whatever_the_input_order():
    old = by_id(snap("a", "Zebra"), snap("b", "Apple", price_cents=200))
    new_1 = by_id(snap("c", "Mango"), snap("b", "Apple", price_cents=100))
    new_2 = dict(reversed(list(new_1.items())))
    result = compare(old, new_1)
    assert result == compare(old, new_2)
    assert [c.kind for c in result] == [
        ChangeKind.NEW,
        ChangeKind.REMOVED,
        ChangeKind.PRICE_DOWN,
    ]


def test_different_scope_hides_new_products():
    old = {"a": Snapshot("a", "A", 100, True)}
    new = {**old, "b": Snapshot("b", "B", 100, True)}
    assert compare(old, new, same_scope=False) == []


def test_format_price_uses_the_currency_symbol():
    assert format_price(123456, "BRL") == "R$1234.56"
    assert format_price(5177) == "£51.77"
