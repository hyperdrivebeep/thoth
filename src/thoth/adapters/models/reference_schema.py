"""Bind the existing span-reference fields to IDs actually supplied in this call."""

from typing import cast


def constrain_span_references(
    schema: dict[str, object],
    span_ids: tuple[str, ...],
    research_context: dict[str, object] | None = None,
) -> dict[str, object]:
    context = research_context or {}
    requirements = context.get("requirements")
    ids: list[str] = []
    if isinstance(requirements, dict):
        rows = cast(dict[str, object], requirements).get("requirements")
        if isinstance(rows, list):
            ids = [
                str(cast(dict[str, object], row)["requirement_id"])
                for row in cast(list[object], rows)
                if isinstance(row, dict) and "requirement_id" in row
            ]

    def visit(value: object) -> None:
        if isinstance(value, list):
            for child in cast(list[object], value):
                visit(child)
        elif isinstance(value, dict):
            mapping = cast(dict[str, object], value)
            properties = mapping.get("properties")
            if isinstance(properties, dict):
                fields = cast(dict[str, object], properties)
                reference_fields = ["evidence_refs", "applicability_basis", "ordered_span_ids"]
                if {"conflict_id", "requirement_set_digest", "resolution"} <= fields.keys():
                    reference_fields.append("basis_refs")
                for key in reference_fields:
                    field = fields.get(key)
                    if isinstance(field, dict):
                        array = cast(dict[str, object], field)
                        if array.get("type") == "array":
                            allowed = span_ids
                            candidate_refs = context.get("ranking_candidate_refs")
                            if key == "ordered_span_ids" and candidate_refs is not None:
                                if not isinstance(candidate_refs, (tuple, list)) or not all(
                                    isinstance(x, str) and x in span_ids
                                    for x in cast(list[object] | tuple[object, ...], candidate_refs)
                                ):
                                    raise ValueError("RANKING_CANDIDATE_SCOPE_INVALID")
                                allowed = tuple(cast(list[str] | tuple[str, ...], candidate_refs))
                            array["items"] = (
                                {"type": "string", "enum": list(allowed)}
                                if allowed
                                else {"type": "string"}
                            )
                            if not allowed:
                                array["maxItems"] = 0
                if ids:
                    for name in ("requirement_id", "requirement_ids"):
                        field = fields.get(name)
                        if isinstance(field, dict):
                            item = cast(dict[str, object], field)
                            if item.get("type") == "array":
                                item["items"] = {"type": "string", "enum": ids}
                            elif item.get("type") == "string":
                                item["enum"] = ids
            for child in tuple(mapping.values()):
                visit(child)

    visit(schema)
    return schema


def constrain_hypothesis_review(
    schema: dict[str, object], hypothesis_ids: tuple[str, ...]
) -> dict[str, object]:
    ids = list(hypothesis_ids)

    def visit(value: object) -> None:
        if isinstance(value, list):
            for child in cast(list[object], value):
                visit(child)
        elif isinstance(value, dict):
            mapping = cast(dict[str, object], value)
            properties = mapping.get("properties")
            if isinstance(properties, dict):
                fields = cast(dict[str, object], properties)
                decisions = fields.get("decisions")
                if isinstance(decisions, dict):
                    array = cast(dict[str, object], decisions)
                    if array.get("type") == "array":
                        array["minItems"] = len(ids)
                        array["maxItems"] = len(ids)
                        items = array.get("items")
                        if isinstance(items, dict):
                            item_props = cast(dict[str, object], items).get("properties")
                            if isinstance(item_props, dict):
                                hid = cast(dict[str, object], item_props).get("hypothesis_id")
                                if isinstance(hid, dict):
                                    id_field = cast(dict[str, object], hid)
                                    if ids:
                                        id_field["enum"] = ids
                                    else:
                                        id_field.pop("enum", None)
            for child in tuple(mapping.values()):
                visit(child)

    visit(schema)
    return schema


def apply_hypothesis_review_contract(
    schema: dict[str, object],
    output_model: type[object],
    research_context: dict[str, object],
) -> dict[str, object]:
    from thoth.domain.evidence_requirements import HypothesisSemanticReview

    if output_model is not HypothesisSemanticReview:
        return schema
    raw = research_context.get("hypothesis_review_target_ids")
    ids = (
        tuple(str(item) for item in cast(list[object] | tuple[object, ...], raw))
        if isinstance(raw, (list, tuple))
        else ()
    )
    return constrain_hypothesis_review(schema, ids)


def _string_enum(value: object) -> tuple[str, ...] | None:
    if not isinstance(value, dict):
        return None
    node = cast(dict[str, object], value)
    items = node.get("enum")
    if set(node) != {"type", "enum"} or node["type"] != "string" or not isinstance(items, list):
        return None
    values = cast(list[object], items)
    return tuple(str(item) for item in values) if all(isinstance(v, str) for v in values) else None


def share_repeated_enums(schema: dict[str, object]) -> dict[str, object]:
    """Define each repeated string list once under $defs and point to it with $ref.

    A review schema names the supplied span IDs in four fields; written out each time,
    160 spans no longer fit on a command line. The accepted values do not change.
    """
    counts: dict[tuple[str, ...], int] = {}

    def count(value: object) -> None:
        key = _string_enum(value)
        if key is not None:
            counts[key] = counts.get(key, 0) + 1
        elif isinstance(value, dict):
            for child in cast(dict[str, object], value).values():
                count(child)
        elif isinstance(value, list):
            for child in cast(list[object], value):
                count(child)

    count(schema)
    raw_defs = schema.get("$defs")
    defs = cast(dict[str, object], raw_defs) if isinstance(raw_defs, dict) else {}
    names: dict[tuple[str, ...], str] = {}
    for key, seen in counts.items():
        if seen > 1:
            name = f"SharedEnum{len(names) + 1}"
            while name in defs:
                name += "_"
            names[key] = name

    def replace(value: object) -> object:
        key = _string_enum(value)
        if key is not None and key in names:
            return {"$ref": f"#/$defs/{names[key]}"}
        if isinstance(value, dict):
            return {k: replace(v) for k, v in cast(dict[str, object], value).items()}
        if isinstance(value, list):
            return [replace(child) for child in cast(list[object], value)]
        return value

    if not names:
        return schema
    shared = cast(dict[str, object], replace(schema))
    shared["$defs"] = {
        **cast(dict[str, object], shared.get("$defs", {})),
        **{name: {"type": "string", "enum": list(key)} for key, name in names.items()},
    }
    return shared
