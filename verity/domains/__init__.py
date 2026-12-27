"""Business domains for the v2 generic engine (verity/engine.py)."""

from __future__ import annotations

from verity.domains.base import Domain


def domain_for(kind: str) -> type[Domain]:
    from verity.domains.dental import DentalDomain
    from verity.domains.hotel import HotelDomain
    from verity.domains.lending import LendingDomain
    from verity.domains.pizza import PizzaDomain
    from verity.domains.repair import RepairDomain
    table = {"pizza": PizzaDomain, "dental": DentalDomain, "hotel": HotelDomain, "repair": RepairDomain,
             "lender": LendingDomain}
    if kind not in table:
        raise ValueError(f"no domain for business kind {kind!r}")
    return table[kind]
