"""Bounded declarative designs: composition is flexible; execution is host-owned."""

from typing import Annotated, Literal

from pydantic import Field, PrivateAttr, model_validator

from app.agent_schemas import StrictModel

Number = Annotated[float, Field(ge=-500, le=500, allow_inf_nan=False)]
Size = Annotated[float, Field(gt=0, le=500, allow_inf_nan=False)]
Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,23}$")]


class NumericDatum(StrictModel):
    key: Name
    value: Annotated[float, Field(ge=-1000000000, le=1000000000, allow_inf_nan=False)] | None


class SheetReferenceCase(StrictModel):
    inputs: list[NumericDatum] = Field(min_length=1, max_length=12)
    expected: list[NumericDatum] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def unique(self):
        if any(
            len({item.key for item in values}) != len(values)
            for values in (self.inputs, self.expected)
        ):
            raise ValueError("Duplicate reference case key")
        return self


class FunctionalFit(StrictModel):
    """What the part must do, as one real object it takes; the host measures it in the file."""

    id: Name
    object: str = Field(min_length=3, max_length=120)
    kind: Literal["through_hole", "blind_hole", "slot", "peg", "tab", "stand"]
    size_mm: Size
    length_mm: Size
    max_play_mm: float = Field(ge=0.1, le=20, allow_inf_nan=False)


class AcceptanceChecks(StrictModel):
    sheet_reference_cases: list[SheetReferenceCase] = Field(default_factory=list, max_length=8)
    min_extents_mm: list[Size] = Field(default_factory=list, max_length=3)
    max_extents_mm: list[Size] = Field(default_factory=list, max_length=3)
    min_volume_mm3: float = Field(default=0, ge=0, le=125000000, allow_inf_nan=False)
    watertight: bool = True
    fits: list[FunctionalFit] = Field(default_factory=list, max_length=4)
    required_text: list[str] = Field(default_factory=list, max_length=12)
    visual_criteria: list[str] = Field(default_factory=list, max_length=8)
    visual_targets: list[
        Literal["stl", "glb", "step", "blend", "svg", "xlsx", "pdf", "html", "n8n"]
    ] = Field(default_factory=list, max_length=8)

    @model_validator(mode="before")
    @classmethod
    def without_blanks(cls, value):
        """An empty line in a list once voided a complete paid order."""
        if not isinstance(value, dict):
            return value
        texts = {
            key: [item for item in value[key] if not isinstance(item, str) or item.strip()]
            for key in ("required_text", "visual_criteria")
            if isinstance(value.get(key), list)
        }
        return {**value, **texts}

    @model_validator(mode="after")
    def bounded(self):
        for values in (self.min_extents_mm, self.max_extents_mm):
            if values and len(values) != 3:
                raise ValueError("Extents require three axes")
        if (
            self.min_extents_mm
            and self.max_extents_mm
            and any(
                low > high
                for low, high in zip(self.min_extents_mm, self.max_extents_mm, strict=True)
            )
        ):
            raise ValueError("Inverted extent requirements")
        if any(
            not value or len(value) > 250 for value in self.required_text + self.visual_criteria
        ):
            raise ValueError("Acceptance checks must be bounded and nonempty")
        if len({item.id for item in self.fits}) != len(self.fits):
            raise ValueError("Duplicate functional fit")
        return self


class ProductCriterion(StrictModel):
    id: Name
    dimension: Literal["purpose", "functionality", "usability", "aesthetics"]
    requirement: str = Field(min_length=10, max_length=300)
    verification: Literal["design_review", "file_check", "measurement", "visual", "physical"]
    required: bool = True


class DesignBrief(StrictModel):
    goal: str = Field(min_length=10, max_length=1600)
    customer: str = Field(min_length=3, max_length=300)
    constraints: list[str] = Field(default_factory=list, max_length=8)
    checks: AcceptanceChecks = Field(default_factory=AcceptanceChecks)
    allowed_adapters: list[str] = Field(default_factory=list, max_length=8)
    max_revision_rounds: int = Field(default=2, ge=0, le=3)
    criteria: list[ProductCriterion] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def bounded(self):
        if len({item.id for item in self.criteria}) != len(self.criteria):
            raise ValueError("Duplicate product criterion")
        if any(not item or len(item) > 300 for item in self.constraints):
            raise ValueError("Design constraints must be bounded")
        return self


class Attachment(StrictModel):
    """Position relative to an earlier node; the host calculates the coordinates."""

    to: Name
    side: Literal["center", "top", "bottom", "left", "right", "front", "back"]
    offset_mm: list[Number] = Field(default_factory=lambda: [0, 0, 0], min_length=3, max_length=3)


class Shape(StrictModel):
    """What only the richer bodies need; every other node leaves it null."""

    radius_mm: float = Field(default=1, ge=0, le=250, allow_inf_nan=False)
    outline: list[Annotated[list[Number], Field(min_length=2, max_length=2)]] = Field(
        default_factory=list, max_length=24
    )
    smooth: bool = False
    twist_deg: float = Field(default=0, ge=-360, le=360, allow_inf_nan=False)
    top_scale: float = Field(default=1, ge=0.1, le=4, allow_inf_nan=False)
    count: int = Field(default=1, ge=1, le=36)
    step_mm: list[Number] = Field(default_factory=lambda: [0, 0, 0], min_length=3, max_length=3)


Line = Annotated[
    list[Annotated[list[Number], Field(min_length=4, max_length=4)]],
    Field(min_length=1, max_length=8),
]


class Limb(StrictModel):
    """Points [x, y, z, radius]; the host runs one soft limb through them."""

    name: str = Field(default="", max_length=30)
    line: Line
    mirror: bool = False
    # Below 1 the limb is pressed thin along flat_along: an ear, a fin, a leaf, a petal.
    flat: float = Field(default=1, ge=0.1, le=1, allow_inf_nan=False)
    flat_along: list[Number] = Field(default_factory=lambda: [0, 1, 0], min_length=3, max_length=3)


class Mark(StrictModel):
    """A chisel stroke along [x, y, z, reach]: raised when positive, carved when negative."""

    name: str = Field(default="", max_length=30)
    line: Line
    crisp: bool = False  # A clean edge at its reach instead of a soft slope.
    depth_mm: float = Field(ge=-6, le=6, allow_inf_nan=False)
    mirror: bool = False


class Feature(StrictModel):
    """A ready facial detail that the host chisels on the nearest skin."""

    name: str = Field(default="", max_length=30)
    kind: Literal["eye_open", "eye_closed", "nose", "smile"]
    at_mm: list[Number] = Field(min_length=3, max_length=3)
    facing: list[Number] = Field(min_length=3, max_length=3)
    size_mm: float = Field(ge=2, le=80, allow_inf_nan=False)
    mirror: bool = False


class Sculpture(StrictModel):
    limbs: list[Limb] = Field(min_length=1, max_length=24)
    marks: list[Mark] = Field(default_factory=list, max_length=24)
    features: list[Feature] = Field(default_factory=list, max_length=8)
    softness: float = Field(default=0.4, ge=0, le=1, allow_inf_nan=False)
    surface: Literal["none", "rough", "hair", "wood", "scales"] = "none"
    surface_mm: float = Field(default=0.4, ge=0, le=2, allow_inf_nan=False)
    surface_size_mm: float = Field(default=2, ge=0.8, le=30, allow_inf_nan=False)


class SolidNode(StrictModel):
    id: Name
    operation: Literal[
        "box",
        "cylinder",
        "cone",
        "sphere",
        "rounded_box",
        "ellipsoid",
        "extrude",
        "revolve",
        "sculpture",
        "union",
        "difference",
        "intersection",
        "hull",
        "ring",
        "row",
    ]
    inputs: list[Name] = Field(default_factory=list, max_length=8)
    size_mm: list[Size] = Field(default_factory=lambda: [10, 10, 10], min_length=3, max_length=3)
    position_mm: list[Number] = Field(default_factory=lambda: [0, 0, 0], min_length=3, max_length=3)
    rotation_deg: list[Number] = Field(
        default_factory=lambda: [0, 0, 0], min_length=3, max_length=3
    )
    shape: Shape | None = None
    attach: Attachment | None = None
    # The middle of the body; the compilers' own position_mm is then calculated by the host.
    center_mm: list[Number] | None = Field(default=None, min_length=3, max_length=3)
    _sculpture: Sculpture | None = PrivateAttr(default=None)


class SolidDesign(StrictModel):
    sculpture: Sculpture | None = None
    nodes: list[SolidNode] = Field(min_length=1, max_length=32)
    output: Name

    @model_validator(mode="after")
    def graph(self):
        from app import sculpture
        from app.solid_shapes import PRIMITIVES, REPEATED, check

        sculpture.check(self)
        depths, work = {}, {}
        for node in self.nodes:
            if node.id in depths or any(key not in depths for key in node.inputs):
                raise ValueError("Solid nodes must form a unique topologically ordered DAG")
            primitive = node.operation in PRIMITIVES
            fewest = 1 if node.operation in REPEATED | {"hull"} else 2
            if (primitive and node.inputs) or (not primitive and len(node.inputs) < fewest):
                raise ValueError("Invalid operand count")
            check(node)
            if node.operation == "sculpture":
                node._sculpture = self.sculpture
            if node.attach and (node.attach.to not in depths or node.attach.to in node.inputs):
                raise ValueError("Attach a node only to an earlier separate node")
            depths[node.id] = 1 + max((depths[key] for key in node.inputs), default=0)
            work[node.id] = 1 + sum(work[key] for key in node.inputs)
            if node.operation in REPEATED:
                work[node.id] *= node.shape.count
            if depths[node.id] > 10 or work[node.id] > 256:
                raise ValueError("Solid expression depth exceeded")
        if self.output not in depths:
            raise ValueError("Missing solid output")
        if any(node.attach or node.center_mm is not None for node in self.nodes):
            from app.design_geometry import place

            place(self.nodes)
            if any(abs(value) > 500 for node in self.nodes for value in node.position_mm):
                raise ValueError("Attached node leaves the build volume")
        return self


class FitLocation(StrictModel):
    """Where in the finished part the object of one ordered fit goes."""

    fit: Name
    node: Name | None = None
    center_mm: list[Number] = Field(default_factory=lambda: [0, 0, 0], min_length=3, max_length=3)
    axis: Literal["x", "y", "z"]


class SheetColumn(StrictModel):
    key: Name
    label: str = Field(min_length=1, max_length=80)
    kind: Literal["text", "number", "calculated"] = "text"
    operation: Literal["none", "add", "subtract", "multiply", "divide"] = "none"
    operands: list[Name] = Field(default_factory=list, max_length=2)


class SheetDesign(StrictModel):
    columns: list[SheetColumn] = Field(min_length=1, max_length=12)
    rows: int = Field(default=20, ge=1, le=200)

    @model_validator(mode="after")
    def expressions(self):
        known = {}
        for column in self.columns:
            if column.key in known:
                raise ValueError("Duplicate column")
            if column.kind == "calculated":
                if (
                    column.operation == "none"
                    or len(column.operands) != 2
                    or any(
                        known.get(key) not in {"number", "calculated"} for key in column.operands
                    )
                ):
                    raise ValueError("Calculated columns need two previous numeric operands")
            elif column.operands or column.operation != "none":
                raise ValueError("Input columns cannot execute formulas")
            known[column.key] = column.kind
        return self


class DrawingElement(StrictModel):
    kind: Literal["rectangle", "ellipse", "line", "text"]
    x: float = Field(ge=0, le=640, allow_inf_nan=False)
    y: float = Field(ge=0, le=480, allow_inf_nan=False)
    width: float = Field(default=20, gt=0, le=640, allow_inf_nan=False)
    height: float = Field(default=20, gt=0, le=480, allow_inf_nan=False)
    color: str = Field(default="#14665b", pattern=r"^#[0-9a-fA-F]{6}$")
    text: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def canvas(self):
        if self.x + self.width > 640 or self.y + self.height > 480:
            raise ValueError("Drawing element exceeds the canvas")
        return self


class WorkflowLiteral(StrictModel):
    name: Name
    value: str = Field(max_length=200)


class WorkflowRecord(StrictModel):
    fields: list[WorkflowLiteral] = Field(min_length=1, max_length=12)


class ProductConcept(StrictModel):
    id: Name
    approach: str = Field(min_length=10, max_length=350)
    # How the form of a solid is made; the host picks the tool that can do it.
    construction: Literal["plain_bodies", "curved_bodies", "sculpture"] | None = None
    adapters: list[Name] = Field(default_factory=list, max_length=3)
    tradeoff: str = Field(min_length=10, max_length=250)
    test: str = Field(min_length=10, max_length=250)


class ProductDesign(StrictModel):
    rationale: str = Field(min_length=10, max_length=1000)
    concepts: list[ProductConcept] = Field(default_factory=list, max_length=3)
    selected_concept: Name | None = None
    revision_notes: list[Annotated[str, Field(min_length=1, max_length=400)]] = Field(
        default_factory=list, max_length=8
    )
    preferred_adapters: list[Name] = Field(default_factory=list, max_length=8)
    solid: SolidDesign | None = None
    fit_locations: list[FitLocation] = Field(default_factory=list, max_length=4)
    sheet: SheetDesign | None = None
    drawing: list[DrawingElement] = Field(default_factory=list, max_length=64)
    # Each stage is a bounded literal record, not n8n expressions or remote operations.
    workflow_stages: list[WorkflowRecord] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def literal_workflow(self):
        ids = {item.id for item in self.concepts}
        if (
            len(ids) != len(self.concepts)
            or (self.concepts and (len(self.concepts) < 2 or self.selected_concept not in ids))
            or (not self.concepts and self.selected_concept is not None)
        ):
            raise ValueError("Compare at least two unique concepts and select one")
        nodes = {item.id for item in self.solid.nodes} if self.solid else set()
        if len({item.fit for item in self.fit_locations}) != len(self.fit_locations) or any(
            item.node and item.node not in nodes for item in self.fit_locations
        ):
            raise ValueError("Fit locations must name each fit once and an existing node")
        for stage in self.workflow_stages:
            if len({item.name for item in stage.fields}) != len(stage.fields) or any(
                any(token in item.value for token in ("{{", "}}", "=", "sk-proj-"))
                for item in stage.fields
            ):
                raise ValueError("Only bounded literal workflow stages are supported")
        return self
