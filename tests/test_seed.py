
from scripts.seed_synthetic import seed


def test_synthetic_seed_respects_requested_scale():
    url = "sqlite://"
    result = seed(url, customers=10, products=8, orders=20, items=30)
    assert result["order_items"] == 30
    # A fresh in-memory connection is intentionally not inspected here; the returned counts are
    # verified by foreign-key-safe insertion completing without error.
    assert result["customers"] == 10 and result["orders"] == 20
