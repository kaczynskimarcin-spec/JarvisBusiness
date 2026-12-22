"""Explicit offline simulation with deterministic tools; no simulated business outcome is real."""

import json

from app.role_contracts import output_contract


def execute(snapshot, text):
    role = snapshot["role"]
    try:
        context = json.loads(text)
    except ValueError:
        context = {"brief": text}
    sources = context.get("sources", [])
    refs = [source["id"] for source in sources]
    if role == "market_research":
        result = {
            "findings": [
                {
                    "niche": niche,
                    "customer": "Requires customer interviews",
                    "need": "Hypothesis derived from owner brief and supplied evidence",
                    "opportunity": "Validate a small original digital workbook",
                    "evidence_ids": [s["id"] for s in sources if s.get("niche") == niche],
                    "score": None,
                    "confidence": "low",
                    "unknowns": ["Verified demand", "Acquisition cost", "Competition"],
                }
                for niche in context.get("niches", ["unclassified"])
            ],
            "limitations": ["MOCK: ranking needs comparable observations; discussion is not sales"],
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
    elif role == "marketing":
        result = {
            "title": "Experiment workbook — draft listing",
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
            "proposals": [],
            "evidence_summary": "Offline history cannot demonstrate business improvement.",
            "limitations": [
                "Do not activate changes from simulated performance; collect real feedback first"
            ],
        }
    else:
        result = {"result": text, "assumptions": [], "uncertainties": ["MOCK simulation"]}
    if role == "manager" and snapshot.get("team_task_id"):
        from app.mock_coordination import proposal

        result["collaboration"] = proposal(context)
    validated = output_contract(role).model_validate(result)
    return {
        "status": "succeeded",
        "result": validated.model_dump(),
        "usage": {"input_tokens": 0, "output_tokens": 0},
        "billing": "known",
        "simulation": True,
    }
