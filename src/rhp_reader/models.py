"""Plain data objects returned by the reader. Amounts ending in _cr are in Rs crore (1 crore = 10 million)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from statistics import median
from typing import Any


@dataclass(frozen=True)
class FinancialYear:
    label: str  # "FY26", or "latest" / "latest-1" when the table header shows no year
    revenue_cr: float
    pat_cr: float
    ebitda_cr: float | None = None
    eps: float | None = None


@dataclass(frozen=True)
class Peer:
    name: str
    pe: float


@dataclass(frozen=True)
class Offer:
    fresh_cr: float | None = None
    ofs_cr: float | None = None
    total_cr: float | None = None
    fresh_shares: int | None = None  # printed when the amount is still [●]
    ofs_shares: int | None = None


@dataclass(frozen=True)
class AnchorEntry:
    name: str
    shares: int
    amount_cr: float


@dataclass(frozen=True)
class AnchorBook:
    price: float
    entries: list[AnchorEntry]

    @property
    def total_cr(self) -> float:
        return round(sum(entry.amount_cr for entry in self.entries), 4)

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "total_cr": self.total_cr}


@dataclass
class RhpResult:
    """Everything read from one RHP. A field that was not read is None or empty, and `fields` says why."""

    offer: Offer = field(default_factory=Offer)
    eps_basic: float | None = None
    eps_year: str | None = None
    pe_at_upper_band: float | None = None
    pe_stated: float | None = None
    financials: list[FinancialYear] = field(default_factory=list)
    financials_basis: str | None = None  # "consolidated", "standalone" or "unspecified"
    unverified_table: list[dict[str, Any]] = field(default_factory=list)  # rows found but rejected; do not trust as is
    peers: list[Peer] = field(default_factory=list)
    market_cap_cr: float | None = None
    checks: list[dict[str, Any]] = field(default_factory=list)
    fields: dict[str, str] = field(default_factory=dict)
    problems: list[dict[str, str]] = field(default_factory=list)
    reason: str = ""
    document: dict[str, Any] = field(default_factory=dict)

    @property
    def peer_median_pe(self) -> float | None:
        return round(median(peer.pe for peer in self.peers), 2) if self.peers else None

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "peer_median_pe": self.peer_median_pe}
