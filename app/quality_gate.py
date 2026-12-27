"""One conservative gate for persisted Quality outcomes across all controllers."""


def quality_passed(result):
    return bool(
        result
        and result.get("verdict") == "pass"
        and result.get("file_checks", {}).get("passed")
        and result.get("product_review", {}).get("passed", True)
        and not any(
            issue.get("severity") in {"critical", "major"} for issue in result.get("issues", [])
        )
    )


def review_contract(product, files):
    """Customer requirements are frozen; evidence references come from stored bytes."""
    brief = product.get("design_brief") or {}
    if not brief:
        return {"criteria": [], "evidence": {}}
    criteria = brief.get("criteria") or [
        {
            "id": "purpose",
            "dimension": "purpose",
            "requirement": brief["goal"],
            "verification": "design_review",
            "required": True,
        },
        {
            "id": "functionality",
            "dimension": "functionality",
            "requirement": "Explain how the actual design serves the stated customer and purpose",
            "verification": "design_review",
            "required": True,
        },
        {
            "id": "usability",
            "dimension": "usability",
            "requirement": "Assess use, instructions, limitations and foreseeable misuse",
            "verification": "design_review",
            "required": False,
        },
        {
            "id": "aesthetics",
            "dimension": "aesthetics",
            "requirement": "Assess visual hierarchy, finish and suitability for the customer",
            "verification": "visual",
            "required": False,
        },
    ]
    evidence = {"brief:goal": brief["goal"], "brief:customer": brief["customer"]}
    design = product.get("design") or {}
    if design:
        evidence["design:rationale"] = design["rationale"]
    if product.get("usage_instructions"):
        evidence["product:instructions"] = product["usage_instructions"][:1000]
    for name, item in files.items():
        if item.get("passed"):
            evidence[f"file:{name}"] = {"sha256": item.get("sha256")}
        for key, value in item.get("details", {}).items():
            if key in {
                "dimensions_mm",
                "volume_mm3",
                "functional_fits",
                "reference_cases_checked",
            }:
                evidence[f"measurement:{name}:{key}"] = value
    # The contents themselves are in product.contents; this only makes them citable.
    for name in product.get("contents") or {}:
        evidence[f"content:{name}"] = "product.contents"
    return {"criteria": criteria, "evidence": evidence}


def private_prototype_verdict(result):
    """A campaign product goes back only for a demonstrated fault the Creator can correct.

    What nobody here can check is a risk for the owner, like missing proof of payment.
    """
    review = result.get("product_review") or {}
    visual = result.get("visual_review") or {}
    if (
        not review.get("criteria")
        or review.get("citation_error")
        or not result["file_checks"].get("passed")
        or (visual.get("required") and not visual.get("passed"))
        or any(issue["severity"] == "critical" for issue in result["issues"])
        or any(
            row["required"] and (row["verdict"] == "fail" or not row["reviewed"])
            for row in review["criteria"]
        )
    ):
        return
    unverified = [row["id"] for row in review["criteria"] if row["verdict"] == "unverifiable"]
    result["agent_verdict"], result["verdict"] = result["verdict"], "pass"
    result["issues"] = [
        {**issue, "severity": "minor", "recorded_as": "risk"}
        if issue["severity"] == "major"
        else issue
        for issue in result["issues"]
    ]
    result["product_review"] = {**review, "passed": True, "unverified_risks": unverified}


# The order or the Creator's own rationale alone never proves a property of the product.
CHECKED = ("file:", "content:", "measurement:")
PRODUCT = (*CHECKED, "product:")


def record_product_review(result, product):
    """An inference is distinct from a measured property, a render or a physical test."""
    contract = review_contract(product, result.get("file_checks", {}).get("files", {}))
    rows = result.get("requirement_reviews", [])
    reviews = {}
    duplicate = {
        row["criterion_id"]
        for row in rows
        if sum(other["criterion_id"] == row["criterion_id"] for other in rows) > 1
    }
    for row in rows:
        reviews[row["criterion_id"]] = row
    outcomes = []
    citation_error = False
    available = contract["evidence"]
    for criterion in contract["criteria"]:
        row = reviews.get(criterion["id"], {})
        refs = row.get("evidence_refs", [])
        method = criterion["verification"]
        supported = bool(refs) and all(ref in contract["evidence"] for ref in refs)
        if method == "design_review":
            supported = supported and any(ref.startswith(PRODUCT) for ref in refs)
        elif method in {"measurement", "file_check"}:
            prefix = "measurement:" if method == "measurement" else CHECKED
            supported = supported and any(ref.startswith(prefix) for ref in refs)
        elif method == "visual":
            supported = result.get("visual_review", {}).get("passed", False)
        else:
            supported = False  # No physical testing adapter is connected.
        verdict = row.get("verdict", "unverifiable")
        citable = {
            "design_review": any(ref.startswith(PRODUCT) for ref in available),
            "file_check": any(ref.startswith(CHECKED) for ref in available),
            "measurement": any(ref.startswith("measurement:") for ref in available),
        }.get(method, False)
        citation_error |= bool(
            criterion["required"]
            and citable
            and (not row or criterion["id"] in duplicate or (verdict == "pass" and not supported))
        )
        if (
            method == "physical"
            or criterion["id"] in duplicate
            or (verdict == "pass" and not supported)
        ):
            verdict = "unverifiable"
        outcomes.append(
            {
                **criterion,
                "verdict": verdict,
                "reviewed": bool(row) and criterion["id"] not in duplicate,
                "explanation": row.get("explanation", "Required evaluation not supplied"),
                "correction": row.get("correction", ""),
                "evidence_refs": refs,
                "evidence_status": "agent_inference"
                if method == "design_review"
                else "agent_assessment_with_host_evidence"
                if supported
                else "unverified",
            }
        )
    blocked = [row for row in outcomes if row["required"] and row["verdict"] != "pass"]
    result["product_review"] = {
        "passed": not blocked,
        "criteria": outcomes,
        "citation_error": citation_error,
        "evidence_required": any(row["verdict"] == "unverifiable" for row in blocked),
        "scope": "Product requirements; inference is not customer or physical validation",
    }
