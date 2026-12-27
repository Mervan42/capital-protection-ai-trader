"""SEC EDGAR: amtliche Pflichtmeldungen und Geschäftszahlen (XBRL) über die dokumentierten Schnittstellen auf data.sec.gov.

Berechnet wird nur, was sich aus gemeldeten Werten eindeutig ergibt. Fehlt ein Baustein, bleibt die Kennzahl leer.
"""

import time
from datetime import date, timedelta

from app.core.config import get_settings
from app.data.providers import DataError, _get

# Neueste Firmennummer zuerst; frühere Nummern liefern die Historie nach einem Umbau des Konzerns.
# Exxon: neue Holding seit 01.07.2026 (8-K12B). SAP meldet als Auslandsfirma nur jährlich (20-F).
COMPANIES: dict[str, list[int]] = {
    "AAPL": [320193], "MSFT": [789019], "JNJ": [200406], "PG": [80424], "KO": [21344], "XOM": [2115436, 34088], "JPM": [19617], "SAP": [1000184],
}
ANNUAL = {"SAP"}
RELEASE_MATCH_DAYS = 45

REVENUE = ["Revenues", "RevenuesNetOfInterestExpense", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet", "Revenue"]
CONCEPTS: dict[str, list[str]] = {
    "revenue": REVENUE,
    "operating_income": ["OperatingIncomeLoss", "ProfitLossFromOperatingActivities"],
    "net_income": ["NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent"],
    "eps": ["EarningsPerShareDiluted", "DilutedEarningsLossPerShare"],
    "cash_flow": ["NetCashProvidedByUsedInOperatingActivities", "CashFlowsFromUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets"],
    "dividends": ["CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"],
    "equity": ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "EquityAttributableToOwnersOfParent"],
    "assets": ["Assets"],
}


def _json(path: str) -> dict:
    ua = get_settings().sec_user_agent
    if not ua:
        raise DataError("SEC_USER_AGENT fehlt")
    time.sleep(0.15)  # Die SEC erlaubt höchstens zehn Abrufe pro Sekunde.
    try:
        return _get(f"https://data.sec.gov/{path}.json", headers={"User-Agent": ua}).json()
    except ValueError as e:
        raise DataError("data.sec.gov lieferte keine lesbare Antwort") from e


def filings(key: str) -> list[dict]:
    """Alle Meldungen der jüngsten Zeit, neueste zuerst. Bricht ab, wenn die Firmennummer nicht mehr zum Börsenkürzel gehört."""
    out = []
    for n, cik in enumerate(COMPANIES[key]):
        d = _json(f"submissions/CIK{cik:010d}")
        if n == 0 and key not in d.get("tickers", []):
            raise DataError(f"SEC-Firmennummer {cik} gehört nicht mehr zu {key}")
        r = d["filings"]["recent"]
        for form, filed, acc, doc, items, rep in zip(r["form"], r["filingDate"], r["accessionNumber"], r["primaryDocument"], r["items"], r["reportDate"], strict=True):
            out.append({"form": form, "filed": date.fromisoformat(filed), "items": items.split(","), "period": date.fromisoformat(rep) if rep else None, "accession": acc,
                        "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"})
    return sorted(out, key=lambda x: x["filed"], reverse=True)


def releases(fl: list[dict]) -> list[dict]:
    """Tage, an denen Quartalszahlen erschienen: 8-K mit Punkt 2.02, zugeordnet zum jeweiligen Quartals- oder Jahresbericht.

    Andere 2.02-Meldungen (etwa Exxons Vorabhinweise) zählen nicht als Zahlentermin.
    """
    k8 = sorted((f for f in fl if f["form"] == "8-K" and "2.02" in f["items"]), key=lambda f: f["filed"])
    out: dict[date, dict] = {}
    for p in sorted((f for f in fl if f["form"] in ("10-Q", "10-K") and f["period"]), key=lambda f: f["filed"]):
        hit = [f for f in k8 if p["period"] < f["filed"] <= p["filed"] + timedelta(days=1) and (p["filed"] - f["filed"]).days <= RELEASE_MATCH_DAYS]
        if hit:
            out[hit[-1]["filed"]] = {"day": hit[-1]["filed"], "period": p["period"], "url": hit[-1]["url"]}
    if out:
        # Der ausführliche Bericht folgt oft erst Wochen nach den Zahlen: jüngste 8-K nahe am erwarteten Tag zählt schon.
        last = max(out)
        for f in k8:
            if f["filed"] > last + timedelta(days=RELEASE_MATCH_DAYS) and any(abs((f["filed"] - d).days - 364) <= 10 for d in list(out)):
                out[f["filed"]] = {"day": f["filed"], "period": None, "url": f["url"]}
    return [out[d] for d in sorted(out, reverse=True)]


# --- Kennzahlen -------------------------------------------------------------

def _near(a: date, b: date, n: int = 10) -> bool:
    return abs((a - b).days) <= n


def _series(facts: list[dict], tags: list[str], unit: str) -> dict[tuple[date | None, date], dict]:
    """Zeitraum → Wert. Führend ist der Begriff mit dem jüngsten Zeitraum; die später eingereichte Fassung ersetzt die frühere."""
    found = []
    for n, tag in enumerate(tags):
        rows: dict = {}
        for f in facts:
            for tax in ("us-gaap", "ifrs-full"):
                for v in f.get(tax, {}).get(tag, {}).get("units", {}).get(unit, []):
                    k = (date.fromisoformat(v["start"]) if v.get("start") else None, date.fromisoformat(v["end"]))
                    if k not in rows or v["filed"] >= rows[k]["filed"]:
                        rows[k] = {"value": float(v["val"]), "filed": v["filed"]}
        if rows:
            found.append((max(e for _, e in rows), -n, rows))
    out: dict = {}
    for _, _, rows in sorted(found, key=lambda x: x[:2]):
        out |= rows
    return out


def _span(x: dict, lo: int, hi: int, end: date) -> tuple[date, float] | None:
    return next(((s, v["value"]) for (s, e), v in x.items() if s and e == end and lo <= (e - s).days <= hi), None)


def _ttm(x: dict, end: date) -> float | None:
    """Zwölf Monate bis `end`: Jahreswert, sonst letztes Jahr + laufendes Jahr − gleicher Vorjahreszeitraum."""
    if y := _span(x, 350, 380, end):
        return y[1]
    years = [(s, e, v["value"]) for (s, e), v in x.items() if s and 350 <= (e - s).days <= 380 and e < end and (end - e).days < 300]
    if not years:
        return None
    ys, ye, yv = max(years, key=lambda r: r[1])
    cur = next((v["value"] for (s, e), v in x.items() if s and e == end and _near(s, ye, 5)), None)
    prev = next((v["value"] for (s, e), v in x.items() if s and _near(s, ys, 5) and _near(e, end - timedelta(days=364))), None)
    return None if cur is None or prev is None else yv + cur - prev


def _quarter(x: dict, end: date) -> float | None:
    if q := _span(x, 80, 100, end):
        return q[1]
    y = _span(x, 350, 380, end)
    if not y:
        return None
    nine = next((v["value"] for (s, e), v in x.items() if s and _near(s, y[0], 2) and 80 <= (end - e).days <= 100), None)
    return None if nine is None else y[1] - nine


def _ratio(a: float | None, b: float | None) -> float | None:
    return a / b * 100 if a is not None and b and b > 0 else None


def fundamentals(key: str, raw: list[dict] | None = None) -> dict:
    """Kennzahlen aus den gemeldeten Fakten. raw: companyfacts-Antworten, neueste Firmennummer zuerst."""
    raw = raw or [_json(f"api/xbrl/companyfacts/CIK{c:010d}") for c in COMPANIES[key]]
    facts = [r["facts"] for r in raw]
    cur = "EUR" if key in ANNUAL else "USD"
    x = {k: _series(facts, t, f"{cur}/shares" if k in ("eps", "dividends") else cur) for k, t in CONCEPTS.items()}
    ends = sorted({e for (s, e), _ in x["net_income"].items() if s and 80 <= (e - s).days <= 380 and (350 <= (e - s).days or key not in ANNUAL)}, reverse=True)
    if not ends:
        raise DataError(f"SEC-Daten zu {key} enthalten keine Gewinnzahlen")
    end = ends[0]
    before = next((e for e in ends if _near(e, end - timedelta(days=364))), None)
    t = {k: _ttm(x[k], end) for k in ("revenue", "operating_income", "net_income", "eps", "cash_flow", "capex", "dividends")}
    t0 = {k: _ttm(x[k], before) if before else None for k in ("revenue", "net_income")}
    bal = {k: x[k].get((None, end), {}).get("value") for k in ("equity", "assets")}
    shares = sorted((v["end"], v["filed"], v["val"]) for f in facts for v in f.get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", []))
    n = float(shares[-1][2]) if shares else None
    notes = []
    # Ein Aktiensplit zwischen den Berichten würde Gewinn je Aktie und KGV verfälschen.
    if t["eps"] and t["net_income"] and n and abs(t["net_income"] / n / t["eps"] - 1) > 0.15:
        notes.append("Gewinn je Aktie passt nicht zu Gewinn und Aktienzahl, möglicherweise nach einem Aktiensplit. Deshalb kein KGV.")
        t["eps"] = t["dividends"] = None

    def val(s: dict, e: date) -> float | None:
        return (_span(s, 350, 380, e) or (None, None))[1] if key in ANNUAL else _quarter(s, e)

    was = val(x["net_income"], before) if before else None
    if (now := val(x["net_income"], end)) is not None and was and was > 0 and now < was * 0.4:
        notes.append("Der Gewinn im jüngsten Zeitraum liegt mehr als 60 % unter dem Vorjahr. Dahinter können Sondereffekte stehen, das KGV ist dann wenig aussagekräftig.")
    filed = max(v["filed"] for (s, e), v in x["net_income"].items() if e == end)
    return {
        "currency": cur, "period_end": end.isoformat(), "filed": filed, "annual": key in ANNUAL, "shares": n, "notes": notes,
        "revenue": t["revenue"], "revenue_growth_pct": None if (g := _ratio(t["revenue"], t0["revenue"])) is None else g - 100,
        "net_income": t["net_income"], "net_income_before": t0["net_income"], "eps": t["eps"], "dividends_per_share": t["dividends"],
        "operating_margin_pct": _ratio(t["operating_income"], t["revenue"]), "net_margin_pct": _ratio(t["net_income"], t["revenue"]),
        "free_cash_flow": None if t["cash_flow"] is None or t["capex"] is None else t["cash_flow"] - t["capex"],
        "equity_ratio_pct": _ratio(bal["equity"], bal["assets"]),
        "periods": [{"end": e.isoformat(), "revenue": val(x["revenue"], e), "net_income": val(x["net_income"], e)} for e in reversed(ends[:5 if key in ANNUAL else 8])],
    }
