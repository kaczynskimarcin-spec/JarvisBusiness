import base64
import io
import json
import uuid
import zipfile
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Decision
from app.approvals import decide, expire_pending
from app.bootstrap import seed
from app.errors import DomainError
from app.execution import enqueue_agent
from app.main import create_app
from app.mock_agents import execute
from app.models import Agent, Approval, Artifact, ArtifactFile, CostEntry, Job, ModelRoute
from app.product_engine import build_files, capabilities, prepare_product
from app.product_specs import ProductSpec
from app.product_validation import validate_bundle, validate_file, validate_workflow
from app.queue import claim_job, finish_job
from app.worker import execute_claim


def sample_product():
    return execute({"role": "product_creator"}, "{}")["result"]


def decode(bundle):
    return {name: base64.b64decode(value) for name, value in bundle["files"].items()}


@pytest.mark.parametrize(
    "bad",
    [
        {"formats": ["shell"]},
        {"formats": ["pdf", "pdf"]},
        {"dimensions": {"wall_mm": 8, "height_mm": 8}},
        {"dimensions": {"width_mm": float("nan")}},
        {"dimensions": {"width_mm": -1}},
        {"path": "../secret"},
        {"workflow_fields": [{"name": "x", "value": "={{$env.SECRET}}"}]},
        {"workflow_fields": [{"name": "x", "value": "a"}, {"name": "x", "value": "b"}]},
    ],
)
def test_recipes_reject_unbounded_or_executable_inputs(bad):
    with pytest.raises(ValidationError):
        ProductSpec.model_validate(bad)


def test_real_document_files_roundtrip_and_active_content_rejection():
    spec = ProductSpec(formats=["html", "xlsx", "pdf", "svg", "n8n"])
    product = sample_product()
    product["title"] = '=HYPERLINK("https://invalid.example", "x") <script>'
    bundle = build_files(product, spec)
    files = decode(bundle)
    assert bundle["qa"]["passed"], bundle["qa"]
    assert files["expense-tracker.xlsx"].startswith(b"PK")
    assert files["workbook.pdf"].startswith(b"%PDF")
    assert b"<script>" not in files["tray-drawing.svg"]
    assert not validate_file(
        "bad.svg", b'<svg xmlns="http://www.w3.org/2000/svg"><script/></svg>', spec.model_dump()
    )["passed"]
    assert not validate_file(
        "bad.svg", b'<!DOCTYPE svg [<!ENTITY x "bad">]><svg/>', spec.model_dump()
    )["passed"]
    assert not validate_file("workbook.pdf", b"%PDF broken", spec.model_dump())["passed"]
    files.pop("workbook.pdf")
    assert not validate_bundle(files, spec.model_dump())["passed"]


def test_n8n_validator_rejects_live_nodes_cycles_credentials_and_expressions():
    bundle = build_files(sample_product(), ProductSpec(formats=["n8n"]))
    original = json.loads(decode(bundle)["workflow.n8n.json"])
    assert validate_workflow(original)["inactive"]
    for mutate in [
        lambda d: d.update(active=True),
        lambda d: d["nodes"][1].update(type="n8n-nodes-base.executeCommand"),
        lambda d: d["nodes"][1].update(credentials={"secret": "reference"}),
        lambda d: d["connections"].update(
            {"Product record": {"main": [[{"node": "Manual start", "type": "main", "index": 0}]]}}
        ),
        lambda d: d["nodes"][1]["parameters"]["assignments"]["assignments"][0].update(
            value="={{$env.SECRET}}"
        ),
    ]:
        value = json.loads(json.dumps(original))
        mutate(value)
        with pytest.raises((ValueError, ValidationError)):
            validate_workflow(value)


def test_real_native_tools_create_equivalent_closed_trays_and_render():
    # Required in CI and the Docker test image: no fake native success or silent skip.
    available = capabilities()
    assert all(available[name]["available"] for name in ("blender", "openscad", "cadquery"))
    spec = ProductSpec(formats=["blender", "openscad", "cadquery"])
    bundle = build_files(sample_product(), spec)
    assert bundle["qa"]["passed"], bundle["qa"]
    files = decode(bundle)
    assert files["render.png"].startswith(b"\x89PNG")
    for name in ("blender.stl", "openscad.stl", "cadquery.stl"):
        report = bundle["qa"]["files"][name]
        assert report["checks"]["watertight"] and report["checks"]["volume"]
        assert report["details"]["dimensions_mm"] == pytest.approx([100, 70, 25])
    changed = spec.model_dump()
    changed["dimensions"]["width_mm"] = 120
    assert not validate_file("blender.stl", files["blender.stl"], changed)["passed"]
    assert not validate_file("blender.stl", files["blender.stl"][:90], spec.model_dump())["passed"]


def test_missing_tool_is_an_explicit_failure(monkeypatch):
    monkeypatch.setattr("app.product_sandbox.shutil.which", lambda name: None)
    assert not capabilities()["openscad"]["available"]
    with pytest.raises(DomainError, match="product_tool_unavailable"):
        build_files(sample_product(), ProductSpec(formats=["openscad"]))


def create_product(factory, settings, formats=None, child=False):
    spec = ProductSpec(formats=formats or ["xlsx", "pdf", "svg", "n8n"])
    with factory.begin() as s:
        seed(s)
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(
                agent_id="product-creator",
                max_output_tokens=4096,
                timeout_seconds=240,
                text=json.dumps({"generation": spec.model_dump()}),
            ),
            str(uuid.uuid4()),
            settings,
        )
        job_id = job.id
    claim = claim_job(factory, "product-test", settings=settings, only_job_id=job_id)
    if child:
        outcome = execute_claim(claim, settings=settings)
    else:
        outcome = prepare_product(
            execute(claim.snapshot, claim.payload["text"]), claim.snapshot, claim.payload["text"]
        )
    assert outcome["status"] == "succeeded", outcome.get("error_code")
    assert finish_job(factory, claim, outcome)
    assert not finish_job(factory, claim, outcome)
    with factory() as s:
        artifact = s.scalar(select(Artifact).where(Artifact.job_id == job_id))
        assert artifact is not None
        return artifact.id, job_id


def run_quality(factory, settings, artifact_id):
    with factory.begin() as s:
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(
                agent_id="quality",
                max_output_tokens=4096,
                text=json.dumps({"artifact_id": str(artifact_id), "artifact_qa": {"passed": True}}),
            ),
            str(uuid.uuid4()),
            settings,
        )
        job_id = job.id
    claim = claim_job(factory, "qa-test", settings=settings, only_job_id=job_id)
    finish_job(factory, claim, execute(claim.snapshot, claim.payload["text"]))
    with factory() as s:
        return s.get(Job, job_id).result


@pytest.mark.integration
def test_product_queue_real_child_files_downloads_previews_and_acceptance(
    factory, pg_engine, settings
):
    artifact_id, job_id = create_product(
        factory,
        settings,
        ["blender", "openscad", "cadquery", "xlsx", "pdf", "svg", "n8n"],
        child=True,
    )
    owner_settings = settings.model_copy(
        update={"owner_token": SecretStr("product-owner-" + "x" * 32)}
    )
    headers = {"Authorization": "Bearer " + settings.api_token.get_secret_value()}
    owner_headers = {**headers, "X-Owner-Token": owner_settings.owner_token.get_secret_value()}
    with TestClient(create_app(owner_settings, pg_engine)) as client:
        assert client.get("/v1/products").status_code == 401
        product = client.get(f"/v1/products/{artifact_id}", headers=headers).json()
        assert product["qa"]["passed"] and product["manifest"]["simulation"]
        assert product["publication"] == "not_published"
        assert (
            client.post(f"/v1/products/{artifact_id}/acceptance", headers=headers).status_code
            == 409
        )
        assert run_quality(factory, settings, artifact_id)["verdict"] == "pass"
        with factory() as s:
            quality_job = s.scalar(
                select(Job).where(Job.agent_id == "quality").order_by(Job.created_at.desc())
            )
            context = json.loads(quality_job.payload["text"])
            assert context["artifact_qa"]["file_count"] == 15
            # The dossier carries hashes, checks, measurements and content excerpts of 15 files.
            assert len(quality_job.payload["text"].encode()) < 12288
        for file in product["files"]:
            path = f"/v1/products/{artifact_id}/files/{file['id']}"
            response = client.get(path, headers=headers)
            assert response.status_code == 200 and len(response.content) == file["size_bytes"]
            assert response.headers["content-security-policy"].endswith("sandbox")
            assert client.get(path + "/preview", headers=headers).status_code == 200
            assert (
                client.get(
                    f"/v1/products/{uuid.uuid4()}/files/{file['id']}", headers=headers
                ).status_code
                == 404
            )
        package = client.get(f"/v1/artifacts/{artifact_id}/download", headers=headers)
        with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
            assert set(archive.namelist()) == {f["name"] for f in product["files"]} | {
                "manifest.json",
                "qa.json",
            }
        approval = client.post(f"/v1/products/{artifact_id}/acceptance", headers=headers).json()
        assert (
            approval
            == client.post(f"/v1/products/{artifact_id}/acceptance", headers=headers).json()
        )
        path = f"/v1/approvals/{approval['id']}/decision"
        assert (
            client.post(
                path, headers=headers, json={"decision": "approve", "reason": "Unauthorized"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                path,
                headers=owner_headers,
                json={"decision": "approve", "reason": "Private prototype only"},
            ).status_code
            == 200
        )
        assert (
            client.get(f"/v1/products/{artifact_id}", headers=headers).json()["acceptance"][
                "status"
            ]
            == "approved"
        )
        assert (
            client.post(
                path, headers=owner_headers, json={"decision": "approve", "reason": "Replay"}
            ).status_code
            == 409
        )
    with factory() as s:
        assert (
            s.scalar(select(func.count()).select_from(Artifact).where(Artifact.job_id == job_id))
            == 1
        )
        assert all(c.amount == 0 for c in s.scalars(select(CostEntry)))


@pytest.mark.integration
def test_quality_reloads_stored_bytes_and_blocks_tampered_acceptance(factory, pg_engine, settings):
    artifact_id, _ = create_product(factory, settings)
    assert run_quality(factory, settings, artifact_id)["verdict"] == "pass"
    with factory.begin() as s:
        file = s.scalar(
            select(ArtifactFile).where(
                ArtifactFile.artifact_id == artifact_id, ArtifactFile.name == "workbook.pdf"
            )
        )
        file.content = b"broken"
    result = run_quality(factory, settings, artifact_id)
    assert result["verdict"] == "fail" and not result["file_checks"]["integrity"]
    with TestClient(create_app(settings, pg_engine)) as client:
        headers = {"Authorization": "Bearer " + settings.api_token.get_secret_value()}
        assert (
            client.post(f"/v1/products/{artifact_id}/acceptance", headers=headers).status_code
            == 409
        )


@pytest.mark.integration
def test_product_permission_change_fences_files_and_tool_failure_creates_no_artifact(
    factory, settings
):
    with factory.begin() as s:
        seed(s)
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="product-creator", text='{"generation":{"formats":["pdf"]}}'),
            "permission-product",
            settings,
        )
        job_id = job.id
    claim = claim_job(factory, "policy-test", settings=settings, only_job_id=job_id)
    outcome = prepare_product(
        execute(claim.snapshot, claim.payload["text"]), claim.snapshot, claim.payload["text"]
    )
    with factory.begin() as s:
        agent = s.get(Agent, "product-creator")
        agent.allowed_tools = []
        agent.policy_revision += 1
    finish_job(factory, claim, outcome)
    with factory() as s:
        assert s.get(Job, job_id).status == "failed"
        assert s.scalar(select(func.count()).select_from(Artifact)) == 0
        assert s.scalar(select(func.count()).select_from(ArtifactFile)) == 0


@pytest.mark.integration
@pytest.mark.parametrize(
    "decision,expected", [("reject", "rejected"), ("expire", "expired"), ("stale", "pending")]
)
def test_product_rejection_expiry_and_stale_hash(factory, pg_engine, settings, decision, expected):
    artifact_id, _ = create_product(factory, settings)
    run_quality(factory, settings, artifact_id)
    with TestClient(create_app(settings, pg_engine)) as client:
        approval_id = client.post(
            f"/v1/products/{artifact_id}/acceptance",
            headers={"Authorization": "Bearer " + settings.api_token.get_secret_value()},
        ).json()["id"]
    with factory.begin() as s:
        if decision == "expire":
            s.get(Approval, uuid.UUID(approval_id)).expires_at = s.scalar(
                select(func.now())
            ) - timedelta(seconds=1)
            s.flush()
            expire_pending(s)
        elif decision == "stale":
            artifact = s.get(Artifact, artifact_id)
            artifact.manifest = {
                **artifact.manifest,
                "provenance": ["Changed after decision request"],
            }
        else:
            decide(
                s,
                uuid.UUID(approval_id),
                Decision(decision="reject", reason="Needs usability testing"),
            )
    if decision == "stale":
        with pytest.raises(DomainError, match="product_acceptance_stale"), factory.begin() as s:
            decide(s, uuid.UUID(approval_id), Decision(decision="approve", reason="Stale approval"))
    with factory() as s:
        assert s.get(Approval, uuid.UUID(approval_id)).status == expected


@pytest.mark.integration
def test_new_quality_snapshot_supersedes_pending_acceptance(factory, pg_engine, settings):
    artifact_id, _ = create_product(factory, settings)
    run_quality(factory, settings, artifact_id)
    with TestClient(create_app(settings, pg_engine)) as client:
        path = f"/v1/products/{artifact_id}/acceptance"
        headers = {"Authorization": "Bearer " + settings.api_token.get_secret_value()}
        first = client.post(path, headers=headers).json()["id"]
        run_quality(factory, settings, artifact_id)
        second = client.post(path, headers=headers).json()["id"]
        assert first != second
    with factory() as s:
        assert s.get(Approval, uuid.UUID(first)).status == "expired"
        assert s.get(Approval, uuid.UUID(second)).status == "pending"


@pytest.mark.integration
def test_business_workflow_passes_recipe_to_creator_and_quality(factory, settings):
    from app.models import Workflow, WorkflowStage
    from app.workflow_schemas import WorkflowCreate
    from app.workflows import advance_workflows, create_workflow

    with factory.begin() as s:
        seed(s)
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "mock")):
            route.max_input_tokens = 65536
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Original recipe workflow",
                orchestration="legacy",
                niches=["desk organizers"],
                generation=ProductSpec(formats=["xlsx", "pdf", "n8n"]),
            ),
            "workflow-with-files",
        )
        workflow_id = workflow.id
    for _ in range(25):
        advance_workflows(factory, settings)
        while claim := claim_job(factory, "product-workflow", settings=settings):
            outcome = prepare_product(
                execute(claim.snapshot, claim.payload["text"]),
                claim.snapshot,
                claim.payload["text"],
            )
            assert finish_job(factory, claim, outcome)
        with factory.begin() as s:
            workflow = s.get(Workflow, workflow_id)
            if workflow.status == "waiting_approval":
                decide(
                    s,
                    workflow.gate_approval_id,
                    Decision(decision="approve", reason="Offline prototype only"),
                )
            if workflow.status == "completed":
                break
    with factory() as s:
        assert s.get(Workflow, workflow_id).status == "completed"
        artifact = s.scalar(select(Artifact).where(Artifact.workflow_id == workflow_id))
        assert artifact.qa["passed"] and artifact.name == "product-bundle.zip"
        assert (
            len(
                s.scalars(select(ArtifactFile).where(ArtifactFile.artifact_id == artifact.id)).all()
            )
            == 3
        )
        stage = s.scalar(
            select(WorkflowStage).where(
                WorkflowStage.workflow_id == workflow_id, WorkflowStage.stage == "quality"
            )
        )
        result = s.get(Job, stage.job_id).result
        assert result["artifact_id"] == str(artifact.id) and result["verdict"] == "pass"
