"""Explicit offline simulation with deterministic tools; no simulated business outcome is real."""

import json

from app.product_response import OrderQuestions
from app.role_contracts import output_contract


def execute(snapshot, text):
    role = snapshot["role"]
    try:
        context = json.loads(text)
    except ValueError:
        context = {"brief": text}
    sources = context.get("sources", [])
    refs = [source["id"] for source in sources]
    coordination = context.get("coordination", {})
    step = coordination.get("step")
    if step == "name_candidates":
        context["niches"] = [
            name
            for name in (
                "cable clip breaks",
                "drawer divider sizes",
                "invoice tracking sheet",
                "meeting notes template",
                "filament spool storage",
                "tool rack labels",
                "expense report template",
                "plant watering schedule",
                "shelf pin holder",
                "hose end cap",
                "recipe card layout",
                "reading log sheet",
            )
            if name not in context.get("brief", {}).get("rejected_niches", [])
        ][:4]
    if role == "market_research":
        result = {
            "findings": [
                {
                    "niche": niche,
                    "customer": "Requires customer interviews",
                    "need": "Hypothesis derived from owner brief and supplied evidence",
                    "opportunity": "Validate a small original digital workbook",
                    "category": "template" if step == "name_candidates" else None,
                    "evidence_ids": [s["id"] for s in sources if s.get("niche") == niche],
                    "score": None,
                    "confidence": "low",
                    "unknowns": ["Verified demand", "Acquisition cost", "Competition"],
                }
                for niche in context.get("niches", ["unclassified"])
            ],
            "limitations": ["MOCK: ranking needs comparable observations; discussion is not sales"],
        }
        if step == "compare_candidates":
            result["findings"].sort(key=lambda finding: -len(finding["evidence_ids"]))
            result["selected_niche"] = result["findings"][0]["niche"]
            for finding in result["findings"]:
                finding["purchase"] = {
                    "buyer": "MOCK buyer",
                    "occasion": "MOCK occasion",
                    "price_usd": 7,
                    "free_alternative": "MOCK: no market was observed",
                    "reason_to_pay": "MOCK placeholder; nobody was asked",
                    "against_free": "clearly_better",
                }
    elif role == "financial_analyst":
        finance = context.get("finance", {})
        result = {
            "interpretation": "Computed economics depend on supplied assumptions.",
            "risks": ["Demand is unvalidated", "Owner time and refund assumptions need testing"],
            "decision": "conditional"
            if finance.get("status") == "positive_margin"
            else "insufficient_data",
        }
        if coordination.get("kind") == "finance" and finance.get("status") == "insufficient_data":
            result["assumed_economics"] = {
                "currency": coordination.get("owner_inputs", {}).get("currency", "USD"),
                "price": 7,
                "fee_fraction": 0.1,
                "fixed_fee": 0.3,
                "variable_cost": 0,
                "marketing_per_unit": 1,
                "refund_fraction": 0.05,
                "tax_per_unit": 0,
                "fixed_cost": 0,
                "hours": 4,
                "hourly_rate": 15,
                "rationale": "MOCK placeholder values; no price or cost was observed",
            }
    elif role in {"manager", "independent_reviewer"}:
        result = {
            "recommendation": "research_more",
            "reasons": [
                "MOCK has no independent market judgement",
                "Owner may authorize an offline prototype, not publication",
            ],
            "evidence_ids": refs,
            "confidence": "low",
            "blockers": ["Unvalidated demand", "MOCK simulation"],
        }
        if coordination.get("kind") in {"assessment", "planning"}:
            # Cautious like the real model: doubts are risks, none of them stops a prototype.
            result.update(blockers=[], risks=["No evidence of payment", "Prices are unknown"])
        if step == "product_order":
            result["product_order"] = {"formats": ["html"]}
    elif step == "review_order":
        result = {"questions": []}
    elif role == "product_creator":
        brief = context.get("brief", {})
        title = (
            brief.get("title", "Original experiment workbook")
            if isinstance(brief, dict)
            else str(brief)[:128]
        )
        result = {
            "title": title,
            "description": "Owner-controlled original prototype, generated in MOCK mode.",
            "sections": [
                {
                    "heading": "Customer interview",
                    "body": "Record problem, workaround and evidence. Never invent answers.",
                },
                {
                    "heading": "Experiment log",
                    "body": "Record hypothesis, threshold, views, purchases, refunds and costs.",
                },
                {
                    "heading": "Decision record",
                    "body": "Compare with threshold. State uncertainty and seek owner approval.",
                },
            ],
            "usage_instructions": "Save HTML, open locally and print or edit. No external assets.",
            "provenance_notes": [
                "Original prototype; no copied assets; MOCK requires human review"
            ],
        }
    elif role == "quality":
        passed = context.get("artifact_qa", {}).get("passed", False)
        result = {
            "verdict": "pass" if passed else "fail",
            "issues": []
            if passed
            else [{"severity": "critical", "description": "Artifact checks did not pass"}],
            "checks": list(context.get("artifact_qa", {})),
            "limitations": [
                "MOCK is not visual or human usability review; owner acceptance required"
            ],
        }
        contract = context.get("product", {}).get("review_contract", {})
        evidence = contract.get("evidence", {})
        for criterion in contract.get("criteria", []):
            method = criterion["verification"]
            refs = (
                ["design:rationale"] + [key for key in evidence if key.startswith("file:")][:1]
                if method == "design_review" and "design:rationale" in evidence
                else [
                    key
                    for key in evidence
                    if key.startswith("measurement:" if method == "measurement" else "file:")
                ][:1]
                if method in {"measurement", "file_check"}
                else []
            )
            result.setdefault("requirement_reviews", []).append(
                {
                    "criterion_id": criterion["id"],
                    "verdict": "pass" if passed and refs else "unverifiable",
                    "evidence_refs": refs,
                    "explanation": (
                        "Simulated integration assessment; not customer or visual validation"
                    ),
                    "correction": "",
                }
            )
    elif role == "marketing":
        result = {
            "title": "Experiment workbook - draft listing",
            "description": "Original workbook for customer interviews and experiments. Draft only.",
            "keywords": ["workbook", "customer interviews", "experiment log"],
            "channels": ["Owner-chosen opt-in audience"],
            "claims_to_verify": [
                "Usability",
                "License wording",
                "Customer fit; no guaranteed revenue claims",
            ],
        }
    elif role == "performance":
        has_data = context.get("metrics", {}).get("status") == "observed"
        result = {
            "data_status": "observed" if has_data else "no_data",
            "interpretation": "Use only imported observations; no simulated sales.",
            "next_experiments": ["Collect opt-in customer feedback after owner approval"],
            "uncertainties": [] if has_data else ["No business experiment outcomes imported"],
        }
    elif role == "learning":
        result = {
            "evidence_summary": "Offline history cannot demonstrate business improvement.",
            "limitations": [
                "Do not activate changes from simulated performance; collect real feedback first"
            ],
        }
        result["campaign_reviews"] = [
            {
                "report_id": report["report_id"],
                "source_job_ids": [item["id"] for item in report.get("source_jobs", [])][:6],
                "root_causes": [
                    "Observed error code: " + item["code"]
                    for item in report.get("observed_errors", [])[:4]
                ],
                "ineffective_strategies": [],
                "missed_opportunities": report.get("unexploited_opportunities", [])[:4],
                "recommendations": ["Compare the next campaign with this one"],
                "uncertainties": [
                    "MOCK reflection does not establish a causal or business conclusion"
                ],
            }
            for report in context.get("learning_analysis", {}).get("campaign_reviews", [])
        ]
    else:
        result = {"result": text, "assumptions": [], "uncertainties": ["MOCK simulation"]}
    contract = OrderQuestions if step == "review_order" else output_contract(role)
    validated = contract.model_validate(result)
    return {
        "status": "succeeded",
        "result": validated.model_dump(),
        "usage": {"input_tokens": 0, "output_tokens": 0},
        "billing": "known",
        "simulation": True,
    }
