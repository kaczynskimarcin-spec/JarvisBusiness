"""Real local CAD/render tests; Mock models, isolated PostgreSQL, no paid API."""

import io
import json
import struct
import uuid

import pytest
from PIL import Image
from sqlalchemy import select

from app.agent_schemas import AgentJobCreate
from app.bootstrap import seed
from app.execution import enqueue_agent
from app.mock_agents import execute
from app.models import Artifact, ArtifactFile, Job
from app.product_engine import build_files, plan_production
from app.product_glb import glb_as_stl
from app.product_sandbox import ProductSandbox
from app.product_specs import ProductSpec
from app.product_validation import validate_file
from app.products import quality_from_storage
from app.queue import claim_job, finish_job
from app.worker import execute_claim


@pytest.mark.parametrize("adapter", ["blender", "openscad", "cadquery"])
def test_real_declarative_solid_and_exports(adapter):
    deliverables = ["stl", "glb", "png"] if adapter == "blender" else ["stl"]
    spec = ProductSpec.model_validate(
        {
            "formats": [adapter],
            "requirements": {"category": "utility_3d", "deliverables": deliverables},
            "design_brief": {
                "goal": "Create a small original hollow utility tray",
                "customer": "Local technical verification",
                "checks": {"min_extents_mm": [40, 30, 12], "max_extents_mm": [40, 30, 12]},
            },
            "design": {
                "rationale": "Compose an outer box and subtract a raised cavity with a solid floor",
                "solid": {
                    "nodes": [
                        {"id": "outer", "operation": "box", "size_mm": [40, 30, 12]},
                        {
                            "id": "cavity",
                            "operation": "cone",
                            "size_mm": [24, 18, 12],
                            "position_mm": [0, 0, 2],
                        },
                        {"id": "tray", "operation": "difference", "inputs": ["outer", "cavity"]},
                    ],
                    "output": "tray",
                },
            },
        }
    )
    bundle = build_files(execute({"role": "product_creator"}, "{}")["result"], spec)
    assert bundle["qa"]["passed"], bundle["qa"]
    assert all(c["exit_code"] == 0 for a in bundle["receipt"]["adapters"] for c in a["commands"])
    if adapter == "blender":
        assert "blender.glb" in bundle["files"]
        assert bundle["qa"]["files"]["blender.glb"]["checks"]["self_contained_glb"]


def test_auto_selection_covers_glb_without_claiming_other_cad_support():
    spec = ProductSpec.model_validate(
        {
            "selection": "auto",
            "requirements": {"category": "utility_3d", "deliverables": ["stl", "glb"]},
        }
    )
    assert plan_production(spec)["resolved"]["formats"] == ["blender"]


def test_equal_diameter_cone_is_a_valid_cadquery_solid():
    spec = ProductSpec.model_validate(
        {
            "formats": ["cadquery"],
            "requirements": {"category": "utility_3d", "deliverables": ["stl"]},
            "design_brief": {
                "goal": "Original constant diameter support",
                "customer": "Local fixture",
            },
            "design": {
                "rationale": "Equal taper diameters must compile as a safe cylinder",
                "solid": {
                    "nodes": [{"id": "support", "operation": "cone", "size_mm": [20, 20, 12]}],
                    "output": "support",
                },
            },
        }
    )
    bundle = build_files(execute({"role": "product_creator"}, "{}")["result"], spec)
    assert bundle["qa"]["passed"]


def test_archived_host_source_keeps_hash_validation_after_generator_upgrade(monkeypatch, tmp_path):
    import base64
    import hashlib
    from types import SimpleNamespace

    spec = ProductSpec.model_validate(
        {
            "formats": ["cadquery"],
            "requirements": {"category": "utility_3d", "deliverables": ["stl"]},
            "design_brief": {
                "goal": "Original archived utility support",
                "customer": "Local fixture",
            },
            "design": {
                "rationale": "Simple bounded original support for archive compatibility",
                "solid": {"nodes": [{"id": "support", "operation": "box"}], "output": "support"},
            },
        }
    )
    bundle = build_files(execute({"role": "product_creator"}, "{}")["result"], spec)
    artifact = SimpleNamespace(
        id=uuid.uuid4(),
        qa=bundle["qa"],
        manifest={
            "generation": bundle["spec"],
            "production": {"plan": bundle["plan"], "receipt": bundle["receipt"]},
        },
    )
    files = [
        SimpleNamespace(
            name=name,
            content=base64.b64decode(data),
            sha256=hashlib.sha256(base64.b64decode(data)).hexdigest(),
            size_bytes=len(base64.b64decode(data)),
        )
        for name, data in bundle["files"].items()
    ]
    upgraded = tmp_path / "new-host-interpreter.py"
    upgraded.write_text("# Different trusted host version; never execute archived sources\n")
    monkeypatch.setattr("app.dynamic_products.NATIVE", upgraded)
    monkeypatch.setattr("app.products.get_artifact", lambda *args: artifact)
    monkeypatch.setattr("app.products.stored_files", lambda *args: files)
    report = quality_from_storage(None, artifact.id)
    assert report["passed"] and report["production_receipt"]
    assert report["files"]["generate-cadquery.py"]["checks"]["archived_host_source_integrity"]
    source = next(item for item in files if item.name == "generate-cadquery.py")
    source.content += b"# tampering"
    assert not quality_from_storage(None, artifact.id)["passed"]


def test_dynamic_versions_feed_observed_results_to_creator_and_independent_quality(
    factory, settings
):
    from app.execution import dispatch
    from app.product_engine import prepare_product
    from app.quality_gate import quality_passed

    spec = ProductSpec.model_validate(
        {
            "selection": "auto",
            "requirements": {"category": "graphic", "deliverables": ["svg"]},
            "design_brief": {
                "goal": "Create a readable workshop label graphic",
                "customer": "Workshop organizer",
            },
            "design": {
                "rationale": "Compare a compact label with a large high contrast label",
                "concepts": [
                    {
                        "id": key,
                        "approach": "Original self contained workshop label",
                        "adapters": ["svg"],
                        "tradeoff": "Readability versus compact size",
                        "test": "Inspect real SVG elements and raster preview",
                    }
                    for key in ["compact", "large"]
                ],
                "selected_concept": "compact",
                "drawing": [{"kind": "rectangle", "x": 10, "y": 10, "width": 120, "height": 40}],
            },
        }
    )
    with factory.begin() as s:
        seed(s)

    def run(role, context):
        with factory.begin() as s:
            job, _ = enqueue_agent(
                s,
                AgentJobCreate(agent_id=role, max_output_tokens=4096, text=json.dumps(context)),
                str(uuid.uuid4()),
                settings,
            )
            job_id = job.id
        claim = claim_job(factory, "design-offline", settings=settings, only_job_id=job_id)
        dispatch(factory, claim, settings)
        response = execute(claim.snapshot, claim.payload["text"])
        if role == "product-creator":
            response["result"]["generation"] = context["generation"]
            response = prepare_product(response, claim.snapshot, claim.payload["text"])
        assert finish_job(factory, claim, response)
        with factory() as s:
            job = s.get(Job, job_id)
            assert job.status == "succeeded", job.error_code
            return job.result, json.loads(job.payload["text"])

    first, _ = run("product-creator", {"generation": spec.model_dump(mode="json")})
    qa, _ = run("quality", {"artifact_id": first["artifact_id"]})
    assert quality_passed(qa) and qa["simulation"]
    assert any(
        row["id"] == "aesthetics" and row["verdict"] == "unverifiable"
        for row in qa["product_review"]["criteria"]
    )
    revised = spec.model_dump(mode="json")
    revised["design"]["drawing"][0]["width"] = 180
    revised["design"]["selected_concept"] = "large"
    revised["design"]["revision_notes"] = [
        "Increase label width for a controlled readability trial"
    ]
    second, context = run(
        "product-creator",
        {
            "generation": revised,
            "parent_artifact_id": first["artifact_id"],
            "feedback": qa,
            "version_note": "Controlled larger-label trial",
        },
    )
    assert context["feedback"]["observed_validation"]["passed"]
    assert second["product_id"] == first["product_id"] and second["product_version"] == 2
    qa2, context = run("quality", {"artifact_id": second["artifact_id"]})
    assert quality_passed(qa2)
    experiment = context["product"]["experiment"]
    assert experiment["selected_concept"] == "large"
    assert experiment["unbuilt_concepts"] == ["compact"]
    assert experiment["parent_artifact_id"] == first["artifact_id"]
    assert experiment["business_validation"] is False


@pytest.mark.integration
def test_worker_persists_native_files_and_quality_reloads_them(factory, settings):
    spec = ProductSpec(formats=["blender", "openscad", "cadquery"])
    with factory.begin() as session:
        seed(session)
        job, _ = enqueue_agent(
            session,
            AgentJobCreate(
                agent_id="product-creator",
                max_output_tokens=4096,
                timeout_seconds=240,
                text=json.dumps({"generation": spec.model_dump(mode="json")}),
            ),
            "native-production-creator",
            settings,
        )
        creator_id = job.id
    claim = claim_job(factory, "native-local", settings=settings, only_job_id=creator_id)
    outcome = execute_claim(claim, settings=settings)
    assert outcome["status"] == "succeeded", outcome.get("error_code")
    assert finish_job(factory, claim, outcome)
    assert not finish_job(factory, claim, outcome)
    with factory() as session:
        artifact = session.scalar(select(Artifact).where(Artifact.job_id == creator_id))
        artifact_id = artifact.id
        assert artifact.manifest["simulation"] is True
        assert artifact.manifest["publication"] == "not_published"
        files = {
            f.name: f
            for f in session.scalars(
                select(ArtifactFile).where(ArtifactFile.artifact_id == artifact_id)
            )
        }
        assert {
            "blender.stl",
            "blender.glb",
            "tray.blend",
            "render.png",
            "openscad.stl",
            "cadquery.stl",
            "cadquery.step",
        } <= files.keys()
        assert files["blender.glb"].media_type == "model/gltf-binary"
        assert all(0 < f.size_bytes <= 8_000_000 for f in files.values())
        report = quality_from_storage(session, artifact_id)
        assert report["passed"] and report["integrity"] and report["production_receipt"]
        for name in ("blender.stl", "blender.glb", "openscad.stl", "cadquery.stl"):
            assert report["files"][name]["details"]["dimensions_mm"] == pytest.approx([100, 70, 25])
        with Image.open(io.BytesIO(files["render.png"].content)) as image:
            assert image.size == (640, 480)
        glb = files["blender.glb"].content
        assert not validate_file("bad.glb", glb[:-8], spec.model_dump())["passed"]
        wrong_size = spec.model_dump()
        wrong_size["dimensions"]["width_mm"] = 120
        assert not validate_file("bad.glb", glb, wrong_size)["passed"]

    def quality():
        with factory.begin() as session:
            job, _ = enqueue_agent(
                session,
                AgentJobCreate(
                    agent_id="quality",
                    max_output_tokens=4096,
                    text=json.dumps(
                        {"artifact_id": str(artifact_id), "artifact_qa": {"passed": True}}
                    ),
                ),
                str(uuid.uuid4()),
                settings,
            )
            job_id = job.id
        claim = claim_job(factory, "native-quality", settings=settings, only_job_id=job_id)
        result = execute_claim(claim, settings=settings)
        assert result["status"] == "succeeded", result.get("error_code")
        assert finish_job(factory, claim, result)
        with factory() as session:
            job = session.get(Job, job_id)
            context = json.loads(job.payload["text"])
            return job.result, context["artifact_qa"]

    result, context = quality()
    assert result["verdict"] == "pass" and context["passed"]
    with factory.begin() as session:
        file = session.scalar(
            select(ArtifactFile).where(
                ArtifactFile.artifact_id == artifact_id,
                ArtifactFile.name == "blender.glb",
            )
        )
        file.content = b"glTF-corrupted"
    result, context = quality()
    assert not context["passed"] and result["verdict"] != "pass"


def test_glb_rejects_external_resources_before_loading():
    document = {
        "asset": {"version": "2.0"},
        "meshes": [{}],
        "accessors": [],
        "buffers": [{"byteLength": 4, "uri": "https://invalid.example/mesh.bin"}],
    }
    encoded = json.dumps(document).encode()
    encoded += b" " * (-len(encoded) % 4)
    data = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(encoded) + 12)
    data += struct.pack("<I4s", len(encoded), b"JSON") + encoded
    data += struct.pack("<I4s", 4, b"BIN\x00") + b"\x00" * 4
    with pytest.raises(ValueError, match="external GLB"):
        glb_as_stl(data)


def test_native_environment_is_secret_free_and_timeout_stays_enforced(monkeypatch):
    from app.errors import DomainError

    monkeypatch.setenv("JARVIS_OPENAI_API_KEY", "fake-local-test-secret")
    with ProductSandbox() as sandbox:
        sandbox.run(
            "cadquery",
            ["-c", "import os; assert not any(k.startswith('JARVIS_') for k in os.environ)"],
        )
        with pytest.raises(DomainError, match="product_tool_unavailable_or_timeout"):
            sandbox.run("cadquery", ["-c", "import time; time.sleep(5)"], timeout=0.1)


def test_generated_file_limit_is_not_relaxed():
    from app.errors import DomainError

    with ProductSandbox() as sandbox:
        with pytest.raises(DomainError):
            sandbox.run(
                "cadquery",
                [
                    "-c",
                    "import os; f=os.open('oversize.bin',os.O_WRONLY|"
                    "os.O_CREAT,0o600); os.write(f,b'x'*8000000); os.write(f,b'x')",
                ],
            )
