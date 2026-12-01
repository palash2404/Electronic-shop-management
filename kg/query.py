"""Run a SPARQL query file against the graph and print the result as a table.

  .venv/bin/python -m kg.query                 list the queries
  .venv/bin/python -m kg.query 1               run the query whose name starts with 1
  .venv/bin/python -m kg.query 1 --reason      same, after running the reasoner
"""
import sys
from pathlib import Path

from rdflib import Graph, URIRef

GRAPH_DIR = Path(__file__).parent.parent / "graph"
QUERY_DIR = GRAPH_DIR / "queries"


def load() -> Graph:
    """The ontology and the data are just two files of triples in one graph."""
    g = Graph()
    g.parse(GRAPH_DIR / "ontology.ttl")
    g.parse(GRAPH_DIR / "data.ttl")
    return g


def table(cols: list[str], rows: list[list[str]]) -> None: #printing the res
    if not rows:
        print("(no rows)")
        return
    # Each column is as wide as its longest entry (the column name or a value).
    widths = []
    for i, name in enumerate(cols):
        widest = len(name)
        for row in rows:
            widest = max(widest, len(row[i]))
        widths.append(widest)

    def line(values: list[str]) -> str:
        padded = []
        for value, width in zip(values, widths):
            padded.append(value.ljust(width))
        return "  ".join(padded)

    print(line(cols))
    print(line(["-" * width for width in widths]))
    for row in rows:
        print(line(row))
    print(f"({len(rows)} rows)")


def show(g: Graph, result) -> None:
    def text(term) -> str:
        if term is None:
            return ""
        # Print ex:P01 rather than the full IRI.
        if isinstance(term, URIRef):
            return g.namespace_manager.normalizeUri(term)
        return str(term)

    cols = [str(var) for var in result.vars]       # the ?names from the SELECT line
    rows = []
    for row in result:
        values = []
        for col in cols:
            values.append(text(row[col]))
        rows.append(values)
    table(cols, rows) #print


def main() -> None:
    args = []                                 # what was typed, without --reason
    for arg in sys.argv[1:]:
        if arg != "--reason":
            args.append(arg)

    files = sorted(QUERY_DIR.glob("*.rq"))
    if not args:
        print("Queries:")
        for file in files:
            print(f"  {file.stem}")           # stem: the file name without .rq
        return

    matches = []
    for file in files:
        if file.stem.startswith(args[0]):
            matches.append(file)
    if len(matches) != 1:
        sys.exit(f"No single query starts with '{args[0]}'.")
    g = load()
    if "--reason" in sys.argv:
        from kg.reason import infer
        infer(g)

    sparql = matches[0].read_text()
    result = g.query(sparql)
    show(g, result)


if __name__ == "__main__":
    main()
