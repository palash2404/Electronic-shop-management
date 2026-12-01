"""Run a Cypher query file against Neo4j and print the result as a table.

  .venv/bin/python -m kg.cypher        list the queries
  .venv/bin/python -m kg.cypher 1      run the query whose name starts with 1
"""
import sys

from kg.query import GRAPH_DIR, table
from kg.to_neo4j import driver

QUERY_DIR = GRAPH_DIR / "cypher"


def text(value) -> str:
    if isinstance(value, list):
        parts = []
        for v in value:
            parts.append(str(v))
        return ", ".join(parts)
    if value is None:
        return ""
    return str(value)


def main() -> None:
    files = sorted(QUERY_DIR.glob("*.cypher"))
    if len(sys.argv) < 2:
        print("Queries:")
        for file in files:
            print(f"  {file.stem}")           # stem: the file name without .cypher
        return

    matches = []
    for file in files:
        if file.stem.startswith(sys.argv[1]):
            matches.append(file)
    if len(matches) != 1:
        sys.exit(f"No single query starts with '{sys.argv[1]}'.")

    cypher = matches[0].read_text()
    with driver() as db:
        records, _, keys = db.execute_query(cypher)
    rows = []
    for record in records:
        values = []
        for key in keys:
            values.append(text(record[key]))
        rows.append(values)
    table(keys, rows)


if __name__ == "__main__":
    main()
