from backend.main import app

METHODS = {"get", "post", "put", "patch", "delete"}


def operations():
    schema = app.openapi()
    for path, item in schema["paths"].items():
        for method, operation in item.items():
            if method in METHODS:
                yield f"{method.upper()} {path}", operation, schema


def input_schemas(node, schemas):
    """Every object schema an input is made of, however deeply nested."""
    if isinstance(node, list):
        for item in node:
            yield from input_schemas(item, schemas)
    elif isinstance(node, dict):
        if "$ref" in node:
            yield from input_schemas(schemas[node["$ref"].split("/")[-1]], schemas)
        if "properties" in node:
            yield node
        for value in node.values():
            yield from input_schemas(value, schemas)


def test_every_operation_has_an_id_and_a_one_line_docstring():
    for name, operation, _ in operations():
        assert operation.get("operationId"), name
        description = operation.get("description", "")
        assert description, name
        assert "\n" not in description.strip(), name


def test_no_operation_has_optional_inputs():
    for name, operation, schema in operations():
        for parameter in operation.get("parameters", []):
            assert parameter["required"], f"{name} {parameter['name']}"
        if "requestBody" in operation:
            assert operation["requestBody"]["required"], name
            schemas = schema["components"]["schemas"]
            for body in input_schemas(operation["requestBody"], schemas):
                required = set(body.get("required", []))
                assert required == set(body["properties"]), f"{name} {body['title']}"
