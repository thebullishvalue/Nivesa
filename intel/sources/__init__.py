# -*- coding: utf-8 -*-
"""Nivesa intel — one module per public source. Each has pure ``parse_*`` functions (tested on saved
samples) and ``collect(ctx) -> rows`` that fetches and stores. A source that fails is reported and
skipped; the others still run."""

from dataclasses import dataclass, field
from datetime import date, timedelta


@dataclass
class Ctx:
    conn: object                       # intel.db connection
    fetch: object                      # intel.net.Fetcher
    watch: "list[dict]"                # [{"isin", "issuer", "legal", "held"}]
    lookback_days: int = 10            # how far back daily feeds are re-read (late and back-dated filings)
    log: list = field(default_factory=list)

    def recent(self, iso_date: "str | None") -> bool:
        """Whether an action dated ``iso_date`` falls inside the lookback window: only those are news.
        An older action found for the first time (the first run, or a newly bought issuer) is stored
        and shown on Ratings, but is not posted to the change feed."""
        cut = (date.today() - timedelta(days=self.lookback_days)).isoformat()
        return bool(iso_date) and iso_date >= cut

    def issuers(self) -> "list[dict]":
        """One entry per issuer: its ledger name, the legal name a platform gave, and its ISINs."""
        out: "dict[str, dict]" = {}
        for w in self.watch:
            e = out.setdefault(w["issuer"], {"issuer": w["issuer"], "legal": w.get("legal"), "isins": []})
            e["legal"] = e["legal"] or w.get("legal")
            e["isins"].append(w["isin"])
        # 4.7.3: and what is on offer to buy. A platform can be slow to copy a downgrade, and Pick had only the platform's
        # word for a bond the book does not hold. A new issuer is marked "offered": its ratings are kept, its news is not.
        seen = {i for e in out.values() for i in e["isins"]}
        for isin, legal in self.conn.execute(
                "SELECT o.isin, b.legal FROM offer o JOIN bond b USING (isin) WHERE o.day = (SELECT MAX(day) FROM offer) "
                "AND LOWER(o.frequency) = 'monthly' AND b.legal <> '' ORDER BY o.isin").fetchall():
            if isin in seen:
                continue
            e = next((e for e in out.values() if e["legal"] == legal), None)
            if e is None:
                e = out.setdefault(f"offer:{legal}", {"issuer": legal, "legal": legal, "isins": [], "offered": True})
            e["isins"].append(isin)
        return list(out.values())
