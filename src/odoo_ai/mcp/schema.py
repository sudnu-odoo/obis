"""Tool input models and their JSON schemas, written the way the Rust app's schemars wrote
them, so the assistant sees the very same tools."""

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, WithJsonSchema
from pydantic.json_schema import GenerateJsonSchema, NoDefault
from pydantic_core import core_schema

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"

U32 = Annotated[
    int, Field(ge=0), WithJsonSchema({"format": "uint32", "minimum": 0, "type": "integer"})
]
I64 = Annotated[int, WithJsonSchema({"format": "int64", "type": "integer"})]


class ToolModel(BaseModel):
    """Input of a tool: unknown fields are ignored, as serde does."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")


def _without_default(schema: dict[str, Any]) -> None:
    schema.pop("default", None)


def optional(description: str | None = None) -> Any:
    """A field that may be left out, shown without a default (an `Option` without
    `#[serde(default)]`)."""
    return Field(default=None, description=description, json_schema_extra=_without_default)


class _SchemarsDefaults(GenerateJsonSchema):
    """A `default_factory` shows its value, as schemars shows `#[serde(default)]`."""

    def get_default_value(self, schema: core_schema.WithDefaultSchema) -> Any:
        factory = schema.get("default_factory")
        if factory is not None and not schema.get("default_factory_takes_data"):
            return factory()  # type: ignore[call-arg]
        return schema.get("default", NoDefault)


def tool_schema(model: type[BaseModel]) -> dict[str, Any]:
    """The input schema of a tool taking `model`."""
    raw = model.model_json_schema(
        ref_template="#/$defs/{model}", schema_generator=_SchemarsDefaults
    )
    schema = _inline_variants(_schemars(raw))
    schema.pop("description", None)
    return {"$schema": SCHEMA_DIALECT, **schema}


def _inline_variants(schema: dict[str, Any]) -> dict[str, Any]:
    """A tagged union lists its variants in place, as schemars does, not by reference."""
    defs = schema.get("$defs", {})
    inlined: set[str] = set()
    for definition in defs.values():
        options = definition.get("oneOf", [])
        if options and all("$ref" in o for o in options):
            names = [o["$ref"].rsplit("/", 1)[1] for o in options]
            definition["oneOf"] = [defs[name] for name in names]
            inlined.update(names)
    for name in inlined:
        del defs[name]
    return schema


def _schemars(node: Any) -> Any:
    if isinstance(node, list):
        return [_schemars(n) for n in node]
    if not isinstance(node, dict):
        return node
    node = {k: v for k, v in node.items() if k not in ("title", "discriminator")}
    node = _nullable(node)
    if node.get("type") == "number" or node.get("type") == ["number", "null"]:
        node.setdefault("format", "double")
    out = {}
    for key, value in node.items():
        if key in ("properties", "$defs"):
            out[key] = {name: _schemars(v) for name, v in value.items()}
        elif key == "default":
            out[key] = value
        else:
            out[key] = _schemars(value)
    return out


def _nullable(node: dict[str, Any]) -> dict[str, Any]:
    """`anyOf: [T, null]` becomes `type: [T, "null"]` for a plain type; a reference
    keeps its `anyOf`."""
    options = node.get("anyOf")
    if not (isinstance(options, list) and len(options) == 2 and {"type": "null"} in options):
        return node
    other = next(o for o in options if o != {"type": "null"})
    if "$ref" in other or not isinstance(other.get("type"), str):
        return node
    merged = {k: v for k, v in node.items() if k != "anyOf"}
    merged.update({k: v for k, v in other.items() if k != "type"})
    merged["type"] = [other["type"], "null"]
    return merged
