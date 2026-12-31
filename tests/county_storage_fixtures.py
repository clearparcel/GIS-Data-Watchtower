"""Explicit first-use fixtures for synthetic county storage."""

from pathlib import Path


def seed_county_objects(*, private: Path | None = None, public: Path | None = None):
    for root, key in ((private, "monitoring/sources.json"), (public, "directory.json")):
        if root is not None:
            path = root / "county-directory/v1" / key
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as stream:
                stream.write('{"schema_version":1,"counties":{}}')
