"""Bounded recipes; no model-supplied Python, SCAD, paths, URLs or shell commands."""

from typing import Literal

from pydantic import Field, model_validator

from app.agent_schemas import StrictModel
from app.product_design import DesignBrief, ProductDesign


class ProductRequirements(StrictModel):
    category: Literal["utility_3d", "template", "document", "graphic", "automation", "bundle"]
    deliverables: list[
        Literal["stl", "glb", "step", "blend", "scad", "png", "xlsx", "pdf", "svg", "html", "n8n"]
    ] = Field(default_factory=list, max_length=10)
    editable: bool = False
    render: bool = False
    preferred_adapters: list[
        Literal["html", "blender", "openscad", "cadquery", "photos", "xlsx", "pdf", "svg", "n8n"]
    ] = Field(default_factory=list, max_length=8)
    max_adapters: int = Field(default=3, ge=1, le=8)

    @model_validator(mode="after")
    def bounded(self):
        if self.category == "bundle" and not self.deliverables:
            raise ValueError("Bundles require explicit deliverables")
        if len(set(self.deliverables)) != len(self.deliverables):
            raise ValueError("Duplicate deliverable")
        return self


class TrayDimensions(StrictModel):
    width_mm: float = Field(default=100, ge=30, le=250, allow_inf_nan=False)
    depth_mm: float = Field(default=70, ge=30, le=250, allow_inf_nan=False)
    height_mm: float = Field(default=25, ge=8, le=100, allow_inf_nan=False)
    wall_mm: float = Field(default=3, ge=2, le=8, allow_inf_nan=False)

    @model_validator(mode="after")
    def cavity(self):
        if self.wall_mm * 2 >= min(self.width_mm, self.depth_mm, self.height_mm):
            raise ValueError("Tray must have a positive cavity and floor")
        return self


class WorkflowField(StrictModel):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    value: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def literal_only(self):
        if any(s in self.value for s in ("{{", "}}", "=", "sk-proj-")):
            raise ValueError("Only literal workflow values are supported")
        return self


class ProductSpec(StrictModel):
    selection: Literal["explicit", "auto"] = "explicit"
    requirements: ProductRequirements | None = None
    formats: list[
        Literal["html", "blender", "openscad", "cadquery", "photos", "xlsx", "pdf", "svg", "n8n"]
    ] = Field(default_factory=lambda: ["html"], min_length=1, max_length=8)
    template: Literal["utility-tray-and-business-kit-v1", "declarative-product-v1"] = (
        "utility-tray-and-business-kit-v1"
    )
    design_brief: DesignBrief | None = None
    design: ProductDesign | None = None
    dimensions: TrayDimensions = Field(default_factory=TrayDimensions)
    worksheet_rows: int = Field(default=20, ge=5, le=200)
    workflow_fields: list[WorkflowField] = Field(
        default_factory=lambda: [WorkflowField(name="product", value="Original product")],
        min_length=1,
        max_length=12,
    )

    @model_validator(mode="after")
    def unique(self):
        if self.design_brief is not None:
            self.template = "declarative-product-v1"
            if self.requirements is None:
                raise ValueError("Dynamic products require explicit deliverable requirements")
        if self.template == "declarative-product-v1" and self.design_brief is None:
            raise ValueError("Dynamic products require an immutable design brief")
        if self.design is not None and self.design_brief is None:
            raise ValueError("Design proposals require a design brief")
        if self.selection == "auto" and self.requirements is None:
            raise ValueError("Automatic technology selection requires product requirements")
        if len(set(self.formats)) != len(self.formats):
            raise ValueError("Duplicate formats")
        names = [f.name for f in self.workflow_fields]
        if len(set(names)) != len(names):
            raise ValueError("Duplicate workflow fields")
        return self
