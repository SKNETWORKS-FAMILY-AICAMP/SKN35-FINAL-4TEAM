"""① 도구를 OpenAI strict 형식으로 보내는 외부 에이전트용 모양(관문 --strict-tools).

보여 주는 모양만 바꿉니다. 들어온 호출은 원래 스키마에 맞게 되돌린 뒤 기존 검사·승인 비교·채점을 그대로 거칩니다.
- strict 로 적을 수 없는 칸(모양이 정해지지 않은 객체, oneOf 등)은 JSON 글로 받습니다.
- 선택 인자는 선택인 채로 보여 줍니다. "필수 + null 가능"으로 바꾸는 일은 strict 를 쓰는 에이전트가 스스로 합니다. 우리가 먼저
  바꾸면 Docker Agent 가 null 을 지워 모델이 "omit" 같은 값을 채웠습니다(12/19 실측). 들어온 null 은 안 보낸 것으로 봅니다.
"""

from __future__ import annotations

import json

from jsonschema import Draft202012Validator

from slotagent.grading.eng_rules import RulePolicyRequired, read_answer_json

EXTRA = "extra_arguments"   # 다른 이름의 인자도 받는 도구에서 그 인자를 적는 칸
# strict 로 못 적어 JSON 글로 받는 문법
_FREE = {"oneOf", "allOf", "not", "if", "patternProperties", "dependentRequired", "dependentSchemas", "prefixItems"}
# 값을 좁히기만 하는 문법. 빼고 보여 주며, 실제 검사는 원래 스키마로 합니다.
_DROP = {"$schema", "$id", "$defs", "definitions", "$comment", "title", "default", "examples", "uniqueItems", "minProperties",
         "maxProperties", "propertyNames", "contains", "minContains", "maxContains", "unevaluatedProperties", "unevaluatedItems",
         "deprecated", "readOnly", "writeOnly", *_FREE}


def resolve(schema: dict) -> dict:
    """같은 문서 안의 $ref 를 펼칩니다. 자기를 다시 부르는 참조는 종류만, 밖을 가리키는 참조는 빈 모양만 남깁니다."""
    def walk(node, seen):
        if isinstance(node, list):
            return [walk(v, seen) for v in node]
        if not isinstance(node, dict):
            return node
        rest = {k: v for k, v in node.items() if k not in ("$ref", "$defs", "definitions")}
        if not isinstance(ref := node.get("$ref"), str):
            return {k: walk(v, seen) for k, v in rest.items()}
        target = schema if ref.startswith("#") else None
        for part in ref[1:].strip("/").split("/") if target is not None and ref != "#" else ():
            target = target.get(part.replace("~1", "/").replace("~0", "~")) if isinstance(target, dict) else None
        if not isinstance(target, dict):
            found = {}
        elif ref in seen:
            found = {"type": target["type"]} if "type" in target else {}
        else:
            found = walk(target, seen | {ref})
        return {**found, **walk(rest, seen)}

    return walk(schema, frozenset({"#"}))


def _types(node: dict) -> set:
    kind = node.get("type", [])
    return set(kind) if isinstance(kind, list) else {kind}


def _nullable_of(node: dict) -> dict | None:
    """anyOf [X, null] 이면 X."""
    branches = node.get("anyOf")
    if not isinstance(branches, list) or not all(isinstance(b, dict) for b in branches):
        return None
    real = [b for b in branches if b.get("type") != "null"]
    return real[0] if len(real) == 1 and len(branches) == 2 else None


def _is_text(node) -> bool:
    """이 칸을 JSON 글로 받는지."""
    if not isinstance(node, dict) or _FREE & set(node):
        return True
    if "anyOf" in node:
        if (inner := _nullable_of(node)) is not None:
            return _is_text(inner)
        return not all(isinstance(b, dict) and not _is_text(b) and not _types(b) & {"object", "array"} for b in node["anyOf"])
    kinds = _types(node) - {"null"}
    if not kinds:
        return not ("enum" in node or "const" in node or _types(node))
    if kinds & {"object", "array"} and len(kinds) > 1:
        return True
    if "object" in kinds:   # 정한 칸 말고 다른 이름도 받는 객체는 칸을 잃지 않게 글로
        return not node.get("properties") and node.get("additionalProperties") is not False or isinstance(
            node.get("additionalProperties"), dict) or node.get("additionalProperties") is True
    return "array" in kinds and not isinstance(node.get("items"), dict)


def _show(node) -> dict:
    note = node.get("description", "") if isinstance(node, dict) else ""
    if _is_text(node):
        kind = {"object": "JSON 객체를", "array": "JSON 배열을"}.get(node.get("type") if isinstance(node, dict)
                                                                 and isinstance(node.get("type"), str) else None, "JSON 값을")
        hint = f"{kind} 글로 적습니다."
        shape = {k: v for k, v in node.items() if k != "description"} if isinstance(node, dict) else {}
        if shape not in ({}, {"type": "object"}):
            hint += " 원래 모양: " + json.dumps(shape, ensure_ascii=False)
        return {"type": "string", "description": f"{note} {hint}".strip()}
    if "default" in node:
        note = f"{note} (기본값 {json.dumps(node['default'], ensure_ascii=False)})".strip()
    shown = {k: v for k, v in node.items() if k not in _DROP}
    if "const" in shown:
        shown["enum"] = [shown.pop("const")]
    if "enum" in shown and "type" not in shown:
        names = {str: "string", bool: "boolean", int: "integer", float: "number", type(None): "null"}
        shown["type"] = sorted({names[type(v)] for v in shown["enum"] if type(v) in names})
    if "anyOf" in shown:
        shown["anyOf"] = [_show(b) for b in shown["anyOf"]]
    if isinstance(shown.get("items"), dict):
        shown["items"] = _show(shown["items"])
    if "object" in _types(node):
        shown.update(_object(node))
    return {**shown, **({"description": note} if note else {})}


def _object(node: dict) -> dict:
    properties = node.get("properties", {})
    return {"type": node.get("type", "object"), "additionalProperties": False, "required": list(node.get("required", [])),
            "properties": {name: _show(child) for name, child in properties.items()}}


def _open(root: dict) -> bool:
    """정한 칸 말고 다른 이름도 받는다고 적은 도구. 안 적은 경우는 대부분 닫힌 도구라 그대로 봅니다(Pydantic 등은 적지 않음)."""
    return bool(root.get("additionalProperties")) and EXTRA not in root.get("properties", {})


def strict_schema(schema: dict) -> dict:
    """도구 인자 전체의 strict 모양. 맨 바깥은 늘 객체입니다."""
    root = resolve(schema)
    note = root.get("description")
    shown = _object({**root, "type": "object"})
    if _open(root):
        shown["properties"][EXTRA] = {"type": "string", "description": "위에 없는 이름의 인자가 필요할 때만 JSON 객체를 글로 적습니다."}
    return {**shown, **({"description": note} if note else {})}


def _read(node, value, text=True):
    if text and isinstance(value, str) and _is_text(node):
        try:
            value = read_answer_json(value)   # 중복 키·NaN·깊은 중첩은 거절
        except RulePolicyRequired:
            return value   # 글 그대로 두어 원래 스키마 검사가 거절하게 함
    if not isinstance(node, dict):
        return value
    node = _nullable_of(node) or node
    if isinstance(value, dict) and isinstance(node.get("properties"), dict):
        return _arguments(node, value, text)
    if isinstance(value, list) and isinstance(node.get("items"), dict):
        return [_read(node["items"], item, text) for item in value]
    return value


def _arguments(node: dict, args: dict, text: bool = True) -> dict:
    properties, needed = node.get("properties", {}), node.get("required", [])
    return {name: _read(properties[name], value, text) if name in properties else value for name, value in args.items()
            if not (value is None and name in properties and name not in needed
                    and not Draft202012Validator(properties[name]).is_valid(None))}


def drop_unused_nulls(schema: dict, args: dict) -> dict:
    """안 쓴다는 뜻의 null 만 뺍니다: 선택 인자이고 도구 스키마가 null 을 받지 않을 때. 글은 풀지 않습니다.
    필수 인자와, null 을 받는다고 적은 인자(삭제·초기화일 수 있음)는 그대로 둡니다."""
    return _arguments(resolve(schema), args, text=False)


def original_arguments(schema: dict, args: dict) -> dict:
    """strict 모양으로 들어온 인자를 원래 스키마의 모양으로."""
    root = resolve(schema)
    if _open(root) and EXTRA in args:
        extra = _read({"type": "object"}, args[EXTRA])
        rest = {k: v for k, v in args.items() if k != EXTRA}
        if extra is None:
            args = rest
        elif isinstance(extra, dict) and not set(extra) & (set(rest) | set(root.get("properties", {}))):   # 정한 칸을 덮어쓰지 못함
            args = {**rest, **extra}
    return _arguments(root, args)
