"""Exact CTR/CPA metrics and top-k selection.

Metrics are exact Fractions so rankings never depend on floating-point rounding;
values are rounded only when written out.
"""

from __future__ import annotations

import heapq
from fractions import Fraction

from ad_aggregator.aggregator import CampaignStats
from ad_aggregator.reader import MICROS_PER_UNIT

RankedCampaign = tuple[str, CampaignStats]


def ctr(stats: CampaignStats) -> Fraction | None:
    """Clicks per impression, or None when there are no impressions."""
    if stats.impressions == 0:
        return None
    return Fraction(stats.clicks, stats.impressions)


def cpa(stats: CampaignStats) -> Fraction | None:
    """Spend (USD) per conversion, or None when there are no conversions."""
    if stats.conversions == 0:
        return None
    return Fraction(stats.spend_micros, stats.conversions * MICROS_PER_UNIT)


def top_by_ctr(stats_by_campaign: dict[str, CampaignStats], k: int) -> list[RankedCampaign]:
    """Highest CTR first; ties broken by campaign_id ascending. Zero-impression campaigns are excluded."""
    candidates = [
        (-value, campaign_id, stats)
        for campaign_id, stats in stats_by_campaign.items()
        if (value := ctr(stats)) is not None
    ]
    return _smallest(candidates, k)


def top_by_cpa(stats_by_campaign: dict[str, CampaignStats], k: int) -> list[RankedCampaign]:
    """Lowest CPA first; ties broken by campaign_id ascending. Zero-conversion campaigns are excluded."""
    candidates = [
        (value, campaign_id, stats)
        for campaign_id, stats in stats_by_campaign.items()
        if (value := cpa(stats)) is not None
    ]
    return _smallest(candidates, k)


def _smallest(candidates: list[tuple[Fraction, str, CampaignStats]], k: int) -> list[RankedCampaign]:
    # Keys are (metric, campaign_id); campaign_id is unique, so stats is never compared.
    best = heapq.nsmallest(k, candidates, key=lambda item: (item[0], item[1]))
    return [(campaign_id, stats) for _, campaign_id, stats in best]
