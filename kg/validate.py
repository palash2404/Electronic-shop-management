"""Check the graph against the SHACL shapes in graph/shapes.ttl.

  .venv/bin/python -m kg.validate                              check graph/data.ttl
  .venv/bin/python -m kg.validate graph/examples/invalid.ttl   check another file

Exit code is 0 if there are no violations (warnings are allowed), 1 otherwise.
"""
import sys
from pathlib import Path

from pyshacl import validate as shacl_validate
from rdflib import RDF, SH, Graph, URIRef

from kg.query import GRAPH_DIR

SHAPES_PATH = GRAPH_DIR / "shapes.ttl"
ONTOLOGY_PATH = GRAPH_DIR / "ontology.ttl"


def validate(data: Graph) -> tuple[bool, list[dict]]:
    """Return (ok, findings). ok is False if any finding is a violation.

    Each finding is a dict: severity, node, path, value, message.
    """
    shapes = Graph().parse(SHAPES_PATH)
    # The ontology is passed along so that subclasses count, for example a
    # HazardousMaterial is accepted where a Material is required.
    ontology = Graph().parse(ONTOLOGY_PATH)
    _, report, _ = shacl_validate(data, shacl_graph=shapes, ont_graph=ontology)

    def short(term) -> str:
        """ex:P01 for an IRI, the plain value for a literal, '' for nothing."""
        if term is None:
            return ""
        if isinstance(term, URIRef):
            return data.namespace_manager.normalizeUri(term)
        return str(term)

    findings = []
    for result in report.subjects(RDF.type, SH.ValidationResult):
        findings.append({
            "severity": report.value(result, SH.resultSeverity).split("#")[-1],
            "node": short(report.value(result, SH.focusNode)),
            "path": short(report.value(result, SH.resultPath)),
            "value": short(report.value(result, SH.value)),
            "message": str(report.value(result, SH.resultMessage)),
        })

    def sort_order(finding: dict) -> tuple:
        return finding["severity"], finding["node"], finding["path"]

    findings.sort(key=sort_order)

    ok = True
    for finding in findings:
        if finding["severity"] == "Violation":
            ok = False
    return ok, findings


def main() -> None:
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])              # the file typed after the command
    else:
        path = Path("graph/data.ttl")
    data = Graph().parse(path)
    ok, findings = validate(data)

    violations = 0
    warnings = 0
    for finding in findings:
        if finding["severity"] == "Violation":
            violations += 1
        else:
            warnings += 1
    print(f"{path}: {len(data)} triples, {violations} violations, {warnings} warnings")

    for finding in findings:
        where = finding["node"]
        if finding["path"]:                   # the RoHS rule has no path
            where += " " + finding["path"]
        if finding["value"]:                  # a missing value has nothing to show
            where += f" (value: {finding['value']})"
        print(f"  {finding['severity']:<9} {where}")
        print(f"            {finding['message']}")

    if ok:
        print("VALID")
        sys.exit(0)
    else:
        print("INVALID")
        sys.exit(1)


if __name__ == "__main__":
    main()
