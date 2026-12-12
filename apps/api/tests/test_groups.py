import pytest

from receiptor.groups import split


def test_equal_remainder_and_selected_group_are_stable():
    assert split(10_000, ["a", "b", "c"], "equal", {"c": "", "b": "", "a": ""}, "INR") == {
        "a": 3334,
        "b": 3333,
        "c": 3333,
    }
    assert split(7, ["a", "b", "c"], "weighted", {"a": "2", "c": "1"}, "JPY") == {"a": 5, "c": 2}


@pytest.mark.parametrize(
    ("mode", "values"),
    [
        ("exact", {"a": "3", "b": "2"}),
        ("percentage", {"a": "33", "b": "66"}),
        ("weighted", {"a": "-1", "b": "10"}),
        ("equal", {"stranger": "1"}),
    ],
)
def test_bad_splits_do_not_get_normalized(mode, values):
    with pytest.raises(ValueError):
        split(10_000, ["a", "b"], mode, values, "INR")


def test_item_level_split_allocates_invoice_adjustment_proportionately():
    from receiptor.groups import SharedItem, item_split

    items = [
        SharedItem(description="Pizza", amount="60", participants=["a", "b", "c"]),
        SharedItem(description="Coffee", amount="20", participants=["a"]),
        SharedItem(description="Dessert", amount="20", participants=["b", "c"]),
    ]
    shares, _, adjustment = item_split(12_000, ["a", "b", "c"], items, "INR")
    assert shares == {"a": 4800, "b": 3600, "c": 3600}
    assert adjustment == "20.00"
    shares, _, adjustment = item_split(9000, ["a", "b", "c"], items, "INR")
    assert shares == {"a": 3600, "b": 2700, "c": 2700}
    assert adjustment == "-10.00"
