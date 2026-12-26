"""Deterministic evidence triage. Priority scores are hypotheses, never sales estimates."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.capabilities import load_config
from app.research import normalize
from app.research_contracts import MarketSignal
from app.research_sources import canonical_url

NEED = re.compile(
    r"\b(need|problem|struggle|difficult|frustrat\w*|missing|how (?:to|can|do)|"
    r"looking for|wish|cannot|can't|workaround)\b",
    re.I,
)
PAY = re.compile(r"\b(would pay|willing to pay|take my money|paid alternative|budget for)\b", re.I)
NEGATIVE_PAY = re.compile(
    r"\b(not willing|would not|wouldn't|won't|cannot|can't|never)\b.{0,30}\bpay\b", re.I
)
COMPLAINT = re.compile(
    r"\b(broken|bug|unusable|expensive|overpriced|frustrat\w*|missing|workaround|fails?|complaint)\b",
    re.I,
)
PRICE = re.compile(
    r"(?P<currency>USD|EUR|GBP|PLN|\$|€|£)\s*(?P<value>\d{1,6}(?:[.,]\d{1,2})?)(?!\d)", re.I
)
STOP_WORDS = {
    "how",
    "can",
    "the",
    "for",
    "with",
    "and",
    "need",
    "looking",
    "problem",
    "what",
    "why",
    "does",
    "this",
    "that",
    "from",
    "have",
    "there",
    "which",
    "using",
    "when",
    "into",
    "not",
    "are",
    "want",
    "would",
    "should",
}


def hypothesis_terms(niche):
    return list(
        dict.fromkeys(term for term in re.findall(r"[a-z0-9]{3,}", niche) if term not in STOP_WORDS)
    )[:6]


def relevant_to(candidate, source):
    terms = set(hypothesis_terms(candidate["niche"]))
    text = normalize(source.title + " " + source.excerpt)
    return bool(terms) and sum(
        term in set(re.findall(r"[a-z0-9]+", text)) for term in terms
    ) >= min(3, max(1, (len(terms) + 1) // 2))


def niche_key(title):
    # Lexical clustering is transparent; it does not claim semantic equivalence.
    text = normalize(re.sub(r"\[(?:closed|duplicate)\]", "", title, flags=re.I))
    text = re.sub(r"[^\w\s]", " ", text)
    return " ".join(text.split())[:128]


def candidate_from_source(source, category, *, exploration=False):
    has_need = any(
        signal["kind"] in {"need", "willingness_to_pay"} for signal in signals_for(source)
    )
    if not has_need and not exploration:
        return None
    key = niche_key(source.title)
    if len(key) < 3:
        return None
    return {
        "id": hashlib.sha256(key.encode()).hexdigest()[:24],
        "niche": key,
        "category": category,
        "evidence_ids": [str(source.id)],
        "state": "hypothesis" if has_need else "unqualified_observation",
        "customer_segment": "not_established",
    }


def unique_evidence(rows):
    seen_urls, seen_content, result = set(), set(), []
    for row in sorted(rows, key=lambda value: (value.retrieved_at, str(value.id)), reverse=True):
        try:
            url = canonical_url(row.provenance.get("origin_url") or row.url)
        except ValueError:
            continue  # Malformed legacy references are not usable evidence.
        measurements = [
            signal
            for signal in row.provenance.get("market_signals", [])
            if signal.get("kind") == "trend"
        ]
        if row.provenance.get("learning_outcome"):
            measurements.append(row.provenance["learning_outcome"])
        # Distinct periods/counters at one report URL are legitimate separate observations.
        period_key = json.dumps(measurements, sort_keys=True) if measurements else ""
        url_key = (url, period_key)
        content = (normalize(row.excerpt or row.title), period_key)
        if url_key in seen_urls or content in seen_content:
            continue
        seen_urls.add(url_key)
        seen_content.add(content)
        result.append(row)
    return result


def evidence_assessment(row, now):
    provenance = row.provenance or {}
    owner = bool(
        provenance.get("owner_import")
        or provenance.get("learning_outcome", {}).get("schema") == "v1"
    )
    age = max(0, (now - row.retrieved_at).total_seconds() / 86400)
    fresh = row.expires_at > now
    # Explicit import accountability improves attribution, not independent verification.
    score = (
        0.55
        if owner
        else 0.3
        if provenance.get("adapter") or provenance.get("search_url")
        else 0.15
    )
    score *= 1 if fresh else 0.4
    published_age = None
    published = provenance.get("published_at")
    try:
        published = (
            datetime.fromtimestamp(published, UTC)
            if isinstance(published, (int, float))
            else datetime.fromisoformat(published)
        )
        if published.tzinfo is not None:
            published_age = (now - published).total_seconds() / 86400
            score *= 0 if published_age < 0 else 0.5 if published_age > 180 else 1
    except (ValueError, TypeError, OverflowError, OSError):
        pass
    # Refetching an old complaint does not turn it into a current observation.
    current = fresh and published_age is not None and 0 <= published_age <= 180
    if owner and published_age is None:
        current = fresh and age <= 30  # Explicitly dated owner attestation, not publication time.
    return {
        "source_id": str(row.id),
        "attribution_quality": round(score, 3),
        "fresh": fresh,
        "current": current,
        "retrieval_age_days": round(age, 2),
        "publication_age_days": round(published_age, 2) if published_age is not None else None,
        "verification": "owner_attested" if owner else "public_statement_unverified",
        "limitations": ["not_independently_verified", "non_representative_sample"],
    }


def signals_for(row):
    provenance = row.provenance or {}
    signals = []
    if provenance.get("owner_import"):
        for raw in provenance.get("market_signals", [])[:12]:
            signal = MarketSignal.model_validate(raw).model_dump(mode="json")
            signals.append({**signal, "source_id": str(row.id), "origin": "owner_attested"})
    outcome = provenance.get("learning_outcome", {})
    if outcome.get("schema") == "v1":
        signals.append(
            {
                "kind": "sale",
                "source_id": str(row.id),
                "origin": "owner_attested",
                "quote": "Owner-attested outcome; structured metrics in source provenance",
                "polarity": "positive" if outcome.get("sales", 0) > 0 else "negative",
            }
        )
    text = row.title + " " + row.excerpt
    if provenance.get("collection_schema") == "public-api-v2":
        if provenance.get("adapter", "").startswith("hn.trend."):
            for raw in provenance.get("market_signals", [])[:1]:
                signal = MarketSignal.model_validate(raw).model_dump(mode="json")
                signals.append(
                    {**signal, "source_id": str(row.id), "origin": "public_api_measurement"}
                )
        entity = provenance.get("competitor_entity")
        if provenance.get("adapter") == "github.repositories" and entity:
            signals.append(
                {
                    "kind": "competitor",
                    "entity": entity,
                    "features": [],
                    "gaps": [],
                    "asking_price": None,
                    "currency": None,
                    "quote": text[:300],
                    "source_id": str(row.id),
                    "origin": "public_repository_alternative",
                }
            )
    if COMPLAINT.search(text):
        signals.append(
            {
                "kind": "complaint",
                "quote": text[:300],
                "source_id": str(row.id),
                "origin": "lexical_hypothesis",
            }
        )
    for match in list(PRICE.finditer(text))[:3]:
        currency = {"$": None, "€": "EUR", "£": "GBP"}.get(
            match["currency"], match["currency"].upper()
        )
        signals.append(
            {
                "kind": "reported_price",
                "currency": currency,
                "value": match["value"].replace(",", "."),
                "source_id": str(row.id),
                "quote": text[max(0, match.start() - 70) : match.end() + 70],
                "origin": "unverified_text_mention",
                "is_offer_or_sale": False,
            }
        )
    if NEED.search(text) and not any(signal["kind"] == "need" for signal in signals):
        signals.append(
            {
                "kind": "need",
                "quote": text[:300],
                "polarity": "unknown",
                "source_id": str(row.id),
                "origin": "lexical_hypothesis",
            }
        )
    if (PAY.search(text) or NEGATIVE_PAY.search(text)) and not any(
        signal["kind"] == "willingness_to_pay" for signal in signals
    ):
        signals.append(
            {
                "kind": "willingness_to_pay",
                "quote": text[:300],
                "polarity": "negative" if NEGATIVE_PAY.search(text) else "positive",
                "source_id": str(row.id),
                "origin": "lexical_hypothesis",
            }
        )
    return signals


def comparable_trend(signals, now):
    groups = defaultdict(list)
    changes = []
    for signal in signals:
        if signal["kind"] == "trend" and signal.get("origin") in {
            "owner_attested",
            "public_api_measurement",
        }:
            groups[(signal["metric"], signal["unit"], signal["scope"], signal["origin"])].append(
                signal
            )
    for (metric, unit, scope, origin), values in sorted(groups.items()):
        observed = defaultdict(set)
        for value in values:
            observed[(value["period_start"], value["period_end"])].add(str(value["value"]))
        if any(len(measures) > 1 for measures in observed.values()):
            return {"status": "conflicting_imported_series", "direction": "unknown"}
        values.sort(key=lambda value: datetime.fromisoformat(value["period_start"]))
        if len(values) < 2:
            continue
        previous, current = values[-2:]
        p0, p1 = (datetime.fromisoformat(previous[k]) for k in ("period_start", "period_end"))
        c0, c1 = (datetime.fromisoformat(current[k]) for k in ("period_start", "period_end"))
        if p1 != c0 or p1 - p0 != c1 - c0 or c1 > now or (now - c1).days > 30:
            continue
        before, after = float(previous["value"]), float(current["value"])
        changes.append(
            {
                "status": "public_attention_change"
                if origin == "public_api_measurement"
                else "owner_attested_change",
                "metric": metric,
                "unit": unit,
                "scope": scope,
                "direction": "up" if after > before else "down" if after < before else "flat",
                "change": after - before,
                "evidence_ids": [previous["source_id"], current["source_id"]],
                "limitation": (
                    "Comparable imported periods only; not verified sales or causal market growth"
                ),
            }
        )
    if len(changes) == 1:
        return changes[0]
    if changes:
        directions = {change["direction"] for change in changes}
        return {
            "status": "owner_attested_multiple_series",
            "direction": next(iter(directions)) if len(directions) == 1 else "mixed",
            "series": changes[:4],
            "limitation": "Imported sample; metrics are not interchangeable",
        }
    return {"status": "insufficient_comparable_series", "direction": "unknown"}


def analyze_opportunity(candidate, rows, now):
    rows = unique_evidence(rows)
    assessments = [evidence_assessment(row, now) for row in rows]
    current_ids = {item["source_id"] for item in assessments if item["current"]}
    fresh_rows = [row for row in rows if str(row.id) in current_ids]
    signals = [signal for row in fresh_rows for signal in signals_for(row)]
    recent_price_ids = {
        item["source_id"]
        for item in assessments
        if item["current"]
        and (
            item["publication_age_days"] is not None
            and item["publication_age_days"] <= 30
            or item["verification"] == "owner_attested"
            and item["retrieval_age_days"] <= 30
        )
    }
    signals = [
        signal
        for signal in signals
        if signal["kind"] != "reported_price" or signal["source_id"] in recent_price_ids
    ]
    for signal in signals:
        if signal["kind"] == "competitor" and signal["source_id"] not in recent_price_ids:
            signal["asking_price"] = None
    needs = [
        signal
        for signal in signals
        if signal["kind"] == "need" and signal["polarity"] != "negative"
    ]
    intent = [
        signal
        for signal in signals
        if signal["kind"] == "willingness_to_pay" and signal["polarity"] == "positive"
    ]
    negatives = [
        signal
        for signal in signals
        if signal["kind"] == "willingness_to_pay" and signal["polarity"] == "negative"
    ]
    competitors = sorted(
        {normalize(s["entity"]) for s in signals if s["kind"] == "competitor" and s.get("entity")}
    )
    offers = [
        {
            key: signal.get(key)
            for key in ("entity", "features", "gaps", "asking_price", "currency", "source_id")
        }
        for signal in signals
        if signal["kind"] == "competitor" and signal.get("entity")
    ]
    gaps = list(dict.fromkeys(gap for offer in offers for gap in (offer["gaps"] or [])))[:6]
    trend = comparable_trend(signals, now)
    need_ids = {signal["source_id"] for signal in needs}
    need_rows = [row for row in fresh_rows if str(row.id) in need_ids]
    origins = {
        row.provenance.get("source_family") or urlsplit(row.url).hostname for row in need_rows
    }
    authors = {
        row.provenance.get("author_key")
        for row in need_rows
        if row.provenance.get("author_key")
        and not row.provenance["author_key"].endswith(":unknown")
    }
    corroborated = len(origins) >= 2 and len(need_rows) >= 2 and len(authors) >= 2
    quality = sum(a["attribution_quality"] for a in assessments) / max(1, len(assessments))
    # Missing competitor information never earns an uncontested-market bonus.
    components = {
        "need": min(1, len({s["source_id"] for s in needs}) / 3),
        "evidence": min(1, quality * min(2, len(origins))),
        "payment_intent": max(
            0, min(1, len({s["source_id"] for s in intent}) / 3) - min(1, len(negatives) / 3)
        ),
        "trend": 0.5 if trend["direction"] == "up" else 0,
        "differentiation": 0.4 if needs and gaps else 0,  # Imported gaps are hypotheses.
        "strategy": 1 if candidate["category"] == "utility_3d" else 0.6,
    }
    config = load_config("research_engine.json")
    score = round(
        sum(config["ranking_weights"][key] * value for key, value in components.items()), 2
    )
    sales = [
        row
        for row in fresh_rows
        if row.evidence_type == "owner_sales"
        and (
            (
                row.provenance.get("owner_import")
                and (
                    not row.provenance.get("commerce_outcome")
                    or row.provenance["commerce_outcome"].get("sales", 0) > 0
                )
            )
            or row.provenance.get("learning_outcome", {}).get("sales", 0) > 0
        )
        and any(
            signal["kind"] == "sale"
            and signal.get("polarity") == "positive"
            and signal["source_id"] == str(row.id)
            for signal in signals
        )
    ]
    return {
        **candidate,
        "evidence_ids": [str(row.id) for row in rows],
        "priority_score": score,
        "ranking_version": config["ranking_version"],
        "score_meaning": "research_priority_not_sales_probability",
        "components": {key: round(value, 3) for key, value in components.items()},
        "evidence_quality": assessments,
        "verification": {
            "corroborated": corroborated,
            "need_source_ids": sorted(need_ids),
            "source_families": sorted(str(value) for value in origins),
            "distinct_attributed_authors": len(authors),
            "meaning": (
                "Cross-source corroboration, not statistical independence or sales verification"
            ),
        },
        "complaint_signals": [signal for signal in signals if signal["kind"] == "complaint"][:6],
        "reported_prices": [signal for signal in signals if signal["kind"] == "reported_price"][:8],
        "need_signals": needs[:4],
        "payment_intent_signals": intent[:3],
        "negative_payment_signals": negatives[:3],
        "competition": {
            "observed_entities": competitors[:12],
            "offers": offers[:6],
            "saturation": "unknown",
            "coverage": "bounded_public_alternatives_and_attributed_imports",
            "pressure_in_sample": "multiple_observed_alternatives"
            if len(competitors) >= 3
            else "insufficient_coverage",
            "asking_prices_are_sales": False,
        },
        "unmet_need_hypotheses": {
            "requests": needs[:3],
            "reported_competitor_gaps": gaps,
            "verified_market_gap": False,
        },
        "conflicting_payment_signals": bool(intent and negatives),
        "trend": trend,
        "demand_status": "owner_attested_sales_require_review" if sales else "unverified",
        "deep_analysis_eligible": bool(corroborated),
        "product_brief": {
            "problem_hypothesis": candidate["niche"],
            "category": candidate["category"],
            "customer_segment": candidate.get("customer_segment", "not_established"),
            "requirements_status": "requires_finance_and_independent_decisions",
            "production": "requires_current_product_engine_capability_check",
        },
        "unknowns": [
            "representative_market_size",
            "verified_conversion_and_sales",
            "unit_economics",
            "competition_coverage_and_differentiation",
            "customer_segment_and_solution_fit",
        ],
    }
