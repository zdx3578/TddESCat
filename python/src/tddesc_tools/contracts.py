"""Load and validate the repository's versioned, offline JSON Schema registry."""

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource


def references(node):
    if isinstance(node, dict):
        if "$ref" in node:
            yield node["$ref"]
        for value in node.values():
            yield from references(value)
    elif isinstance(node, list):
        for value in node:
            yield from references(value)


def schema_id(version: str, name: str) -> str:
    return f"https://schemas.tddescat.org/{version}/{name}.schema.json"


class Contracts:
    def __init__(self, schema_dir: Path):
        self.schemas = {}
        for path in sorted(schema_dir.rglob("*.schema.json")):
            schema = json.loads(path.read_bytes())
            identifier = schema.get("$id")
            if not isinstance(identifier, str) or not identifier.startswith("https://"):
                raise ValueError(f"Missing absolute schema identity in {path}")
            if identifier in self.schemas:
                raise ValueError(f"Duplicate schema identity {identifier} in {path}")
            self.schemas[identifier] = schema
        if not self.schemas:
            raise ValueError(f"No schemas at {schema_dir}")
        registry = Registry().with_resources(
            (identifier, Resource.from_contents(schema)) for identifier, schema in self.schemas.items()
        )
        for schema in self.schemas.values():
            Draft202012Validator.check_schema(schema)
            resolver = registry.resolver(base_uri=schema["$id"])
            for reference in references(schema):
                resolver.lookup(reference)
        self.registry = registry

    def validate(self, name: str, document) -> None:
        Draft202012Validator(self.schemas[name], registry=self.registry).validate(
            document
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schemas", type=Path, default=Path("protocol"))
    parser.add_argument("--document", nargs=2, metavar=("SCHEMA", "JSON"))
    args = parser.parse_args()
    contracts = Contracts(args.schemas)
    if args.document:
        name, filename = args.document
        contracts.validate(name, json.loads(Path(filename).read_bytes()))
    print(f"Validated {len(contracts.schemas)} versioned schemas")


if __name__ == "__main__":
    main()
