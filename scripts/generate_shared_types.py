"""Generate TypeScript schema definitions in packages/shared-types/src/openapi.ts from FastAPI OpenAPI."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT / "backend" / "api", ROOT / "packages" / "database", ROOT / "backend" / "ml"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

from app.main import app  # noqa: E402


def _ts_type(schema: dict[str, Any]) -> str:
    if "$ref" in schema:
        return schema["$ref"].split("/")[-1]
    if "anyOf" in schema:
        parts = [_ts_type(s) for s in schema["anyOf"]]
        return " | ".join(dict.fromkeys(parts))
    if "oneOf" in schema:
        parts = [_ts_type(s) for s in schema["oneOf"]]
        return " | ".join(dict.fromkeys(parts))
    if "enum" in schema:
        return " | ".join(json.dumps(v) for v in schema["enum"])
    if "const" in schema:
        return json.dumps(schema["const"])
    t = schema.get("type")
    if t == "string":
        return "string"
    if t in ("integer", "number"):
        return "number"
    if t == "boolean":
        return "boolean"
    if t == "null":
        return "null"
    if t == "array":
        item = _ts_type(schema.get("items") or {})
        return f"Array<{item}>"
    if t == "object":
        props = schema.get("properties") or {}
        if not props:
            addl = schema.get("additionalProperties")
            if isinstance(addl, dict):
                return f"Record<string, {_ts_type(addl)}>"
            return "Record<string, unknown>"
        req = set(schema.get("required") or [])
        lines = []
        for k, v in props.items():
            opt = "" if k in req else "?"
            lines.append(f"  {json.dumps(k)}{opt}: {_ts_type(v)};")
        return "{\n" + "\n".join(lines) + "\n}"
    return "unknown"


def main() -> None:
    spec = app.openapi()
    schemas = spec.get("components", {}).get("schemas", {})
    out_lines = [
        "/* eslint-disable */",
        "// Auto-generated from FastAPI OpenAPI schema by scripts/generate_shared_types.py.",
        "// Do not edit manually.",
        "",
        "export interface ApiErrorBody {",
        "  error: {",
        "    code: string;",
        "    message: string;",
        "    details?: unknown;",
        "    request_id: string;",
        "  };",
        "}",
        "",
        "export type ApiPath =",
    ]
    for path in sorted(spec.get("paths", {}).keys()):
        out_lines.append(f"  | {json.dumps(path)}")
    out_lines[-1] = out_lines[-1] + ";"
    out_lines.append("")

    for name in sorted(schemas.keys()):
        schema = schemas[name]
        safe_name = name.replace("-", "_")
        if schema.get("type") == "object" or "properties" in schema:
            props = schema.get("properties") or {}
            req = set(schema.get("required") or [])
            out_lines.append(f"export interface {safe_name} {{")
            for prop_name, prop_schema in props.items():
                opt = "" if prop_name in req else "?"
                out_lines.append(f"  {json.dumps(prop_name)}{opt}: {_ts_type(prop_schema)};")
            out_lines.append("}")
        else:
            out_lines.append(f"export type {safe_name} = {_ts_type(schema)};")
        out_lines.append("")

    target = ROOT / "packages" / "shared-types" / "src" / "openapi.ts"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(out_lines), encoding="utf-8")
    print(f"Generated {target} ({len(schemas)} schemas, {len(spec.get('paths', {}))} paths)")


if __name__ == "__main__":
    main()
