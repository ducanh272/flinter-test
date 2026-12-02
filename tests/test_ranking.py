from fractions import Fraction

import pytest

from ad_aggregator.aggregator import CampaignStats
from ad_aggregator.ranking import cpa, ctr, top_by_cpa, top_by_ctr


def stats(impressions=1000, clicks=10, spend_micros=1_000_000, conversions=1):
    return CampaignStats(impressions, clicks, spend_micros, conversions)


def ids(ranked):
    return [campaign_id for campaign_id, _ in ranked]


# --- metrics -------------------------------------------------------------------


def test_ctr_value():
    assert ctr(stats(impressions=12000, clicks=300)) == Fraction(1, 40)


def test_ctr_none_without_impressions():
    assert ctr(stats(impressions=0, clicks=0)) is None


def test_ctr_allows_clicks_greater_than_impressions():
    assert ctr(stats(impressions=10, clicks=20)) == 2


def test_cpa_value():
    assert cpa(stats(spend_micros=45_500_000, conversions=12)) == Fraction(455, 120)


def test_cpa_none_without_conversions():
    assert cpa(stats(conversions=0)) is None


def test_cpa_zero_spend():
    assert cpa(stats(spend_micros=0, conversions=5)) == 0


# --- top_by_ctr ----------------------------------------------------------------


def test_top_by_ctr_orders_highest_first():
    data = {
        "LOW": stats(impressions=1000, clicks=10),
        "HIGH": stats(impressions=1000, clicks=50),
        "MID": stats(impressions=1000, clicks=30),
    }

    assert ids(top_by_ctr(data, 10)) == ["HIGH", "MID", "LOW"]


def test_top_by_ctr_excludes_zero_impressions():
    data = {"ZERO": stats(impressions=0, clicks=0), "OK": stats()}

    assert ids(top_by_ctr(data, 10)) == ["OK"]


def test_top_by_ctr_ties_broken_by_id_with_equal_fractions():
    # 1/2, 2/4 and 50/100 are the same exact value.
    data = {
        "CMP003": stats(impressions=100, clicks=50),
        "CMP001": stats(impressions=4, clicks=2),
        "CMP002": stats(impressions=2, clicks=1),
    }

    assert ids(top_by_ctr(data, 10)) == ["CMP001", "CMP002", "CMP003"]


def test_top_by_ctr_uses_exact_values_beyond_display_precision():
    # Both round to 0.0300 at 4 dp, but B is strictly higher, so it must come first despite its id.
    data = {
        "A": stats(impressions=1_000_000, clicks=30_000),
        "B": stats(impressions=1_000_000, clicks=30_001),
    }

    assert ids(top_by_ctr(data, 10)) == ["B", "A"]


def test_top_by_ctr_limits_to_k():
    data = {f"CMP{n:03d}": stats(impressions=1000, clicks=n) for n in range(1, 21)}

    ranked = top_by_ctr(data, 10)

    assert ids(ranked) == [f"CMP{n:03d}" for n in range(20, 10, -1)]


def test_top_by_ctr_returns_stats_objects():
    data = {"CMP001": stats(clicks=7)}

    assert top_by_ctr(data, 1) == [("CMP001", data["CMP001"])]


@pytest.mark.parametrize("k", [1, 3, 10])
def test_top_by_ctr_fewer_candidates_than_k(k):
    data = {"A": stats(clicks=1), "B": stats(clicks=2), "C": stats(clicks=3)}

    assert ids(top_by_ctr(data, k)) == ["C", "B", "A"][:k]


def test_top_by_ctr_empty():
    assert top_by_ctr({}, 10) == []


# --- top_by_cpa ----------------------------------------------------------------


def test_top_by_cpa_orders_lowest_first():
    data = {
        "EXPENSIVE": stats(spend_micros=30_000_000, conversions=1),
        "CHEAP": stats(spend_micros=10_000_000, conversions=1),
        "MID": stats(spend_micros=40_000_000, conversions=2),
    }

    assert ids(top_by_cpa(data, 10)) == ["CHEAP", "MID", "EXPENSIVE"]


def test_top_by_cpa_excludes_zero_conversions():
    data = {"NONE": stats(spend_micros=1, conversions=0), "OK": stats()}

    assert ids(top_by_cpa(data, 10)) == ["OK"]


def test_top_by_cpa_ties_broken_by_id_with_equal_fractions():
    data = {
        "CMP002": stats(spend_micros=20_000_000, conversions=2),
        "CMP003": stats(spend_micros=10_000_000, conversions=1),
        "CMP001": stats(spend_micros=30_000_000, conversions=3),
    }

    assert ids(top_by_cpa(data, 10)) == ["CMP001", "CMP002", "CMP003"]


def test_top_by_cpa_uses_exact_values_beyond_display_precision():
    # 10/3 = 3.3333... and 3.33 both display as 3.33, but 3.33 is strictly lower.
    data = {
        "A": stats(spend_micros=10_000_000, conversions=3),
        "B": stats(spend_micros=3_330_000, conversions=1),
    }

    assert ids(top_by_cpa(data, 10)) == ["B", "A"]


def test_top_by_cpa_zero_spend_ranks_first():
    data = {"PAID": stats(spend_micros=1, conversions=1), "FREE": stats(spend_micros=0, conversions=1)}

    assert ids(top_by_cpa(data, 10)) == ["FREE", "PAID"]


def test_top_by_cpa_limits_to_k():
    data = {f"CMP{n:03d}": stats(spend_micros=n * 1_000_000, conversions=1) for n in range(1, 21)}

    assert ids(top_by_cpa(data, 10)) == [f"CMP{n:03d}" for n in range(1, 11)]


def test_top_by_cpa_empty():
    assert top_by_cpa({}, 10) == []
