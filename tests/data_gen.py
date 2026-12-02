"""Deterministic test data generation shared by the test modules."""

import random

HEADER = "campaign_id,date,impressions,clicks,spend,conversions"


def generate_lines(n_rows: int, seed: int, n_campaigns: int = 50, malformed_rate: float = 0.0) -> list[str]:
    """Deterministic random data rows (without line endings).

    Malformed rows use only forms that both parsing paths treat identically
    (no quotes, valid UTF-8), so sequential and parallel results can be compared.
    """
    rng = random.Random(seed)
    lines = []
    for _ in range(n_rows):
        campaign_id = f"CMP{rng.randint(1, n_campaigns):03d}"
        date = f"2025-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
        impressions = rng.choice([0, rng.randint(1, 50_000)])
        clicks = rng.randint(0, impressions) if impressions else 0
        spend = f"{rng.randint(0, 500_000) / 100:.2f}"
        conversions = rng.choice([0, rng.randint(0, clicks)]) if clicks else 0
        line = f"{campaign_id},{date},{impressions},{clicks},{spend},{conversions}"
        if rng.random() < malformed_rate:
            line = rng.choice(
                [
                    f"{campaign_id},{date},abc,{clicks},{spend},{conversions}",
                    f"{campaign_id},{date},{impressions},{clicks},{spend}",
                    f",{date},{impressions},{clicks},{spend},{conversions}",
                    f"{campaign_id},{date},{impressions},{clicks},-1.00,{conversions}",
                    "",
                ]
            )
        lines.append(line)
    return lines
