"""Load the RDF graph into Neo4j as a property graph.

  .venv/bin/python -m kg.to_neo4j

RDF and Neo4j model the same facts differently:

  RDF                                   Neo4j
  ------------------------------------  ------------------------------------
  everything is a triple                nodes and relationships have properties
  ex:P01 a eshop:Product                (:Product {id: "P01"})
  a eshop:HazardousMaterial             a second label, (:Material:Hazardous)
  ex:P01_C25 with eshop:quantity 3      (P01)-[:HAS_PART {quantity: 3}]->(C25)

The last row is the important one. RDF needed an extra node to hold the
quantity. In Neo4j the relationship itself holds it, so the PartUsage,
MaterialContent and BillLine nodes disappear.

The data is checked against the SHACL shapes first. Invalid data is not loaded.
This replaces everything in the Neo4j database it connects to.
"""
import os
import sys
from decimal import Decimal

from neo4j import GraphDatabase
from rdflib import Graph

from kg.query import GRAPH_DIR
from kg.validate import validate

PREFIXES = """
PREFIX eshop: <http://example.org/eshop#>
PREFIX ex:    <http://example.org/eshop/id/>
PREFIX rdfs:  <http://www.w3.org/2000/01/rdf-schema#>
"""
ID = 'BIND(STRAFTER(STR(?s), STR(ex:)) AS ?id)'

# One step per kind of node or relationship: a SPARQL query that reads rows
# out of the RDF graph, and a Cypher statement that writes each row to Neo4j.
STEPS = [
    ("manufacturers",
     f"SELECT ?id ?name ?country WHERE {{ ?s a eshop:Manufacturer ; rdfs:label ?name ; eshop:country ?country . {ID} }}",
     "CREATE (:Manufacturer {id: row.id, name: row.name, country: row.country})"),

    ("materials",
     f"""SELECT ?id ?name ?cas ?regulation ?hazardous ?critical WHERE {{
           ?s a eshop:Material ; rdfs:label ?name . {ID}
           OPTIONAL {{ ?s eshop:casNumber ?cas }}
           OPTIONAL {{ ?s eshop:regulation ?regulation }}
           BIND(EXISTS {{ ?s a eshop:HazardousMaterial }} AS ?hazardous)
           BIND(EXISTS {{ ?s a eshop:CriticalRawMaterial }} AS ?critical) }}""",
     """CREATE (m:Material {id: row.id, name: row.name})
        SET m.cas_number = row.cas, m.regulation = row.regulation
        FOREACH (_ IN CASE WHEN row.hazardous THEN [1] ELSE [] END | SET m:Hazardous)
        FOREACH (_ IN CASE WHEN row.critical  THEN [1] ELSE [] END | SET m:CriticalRaw)"""),

    ("components",
     f"""SELECT ?id ?name ?type ?recyclable ?maker WHERE {{
           ?s a eshop:Component ; rdfs:label ?name ; eshop:componentType ?type ; eshop:recyclable ?recyclable . {ID}
           OPTIONAL {{ ?s eshop:manufacturedBy ?m . BIND(STRAFTER(STR(?m), STR(ex:)) AS ?maker) }} }}""",
     """CREATE (c:Component {id: row.id, name: row.name, type: row.type, recyclable: row.recyclable})
        WITH c, row MATCH (m:Manufacturer {id: row.maker})
        CREATE (c)-[:MADE_BY]->(m)"""),

    ("products",
     f"""SELECT ?id ?name ?category ?condition ?price ?stock ?year ?maker WHERE {{
           ?s a eshop:Product ; rdfs:label ?name ; eshop:category ?category ;
              eshop:itemCondition ?condition ; eshop:unitPrice ?price ; eshop:stockQty ?stock ;
              eshop:releaseYear ?year ; eshop:manufacturedBy ?m . {ID}
           BIND(STRAFTER(STR(?m), STR(ex:)) AS ?maker) }}""",
     """MATCH (m:Manufacturer {id: row.maker})
        CREATE (p:Product {id: row.id, name: row.name, category: row.category, condition: row.condition,
                           unit_price: row.price, stock_qty: row.stock, release_year: row.year})
        CREATE (p)-[:MADE_BY]->(m)"""),

    ("HAS_PART",
     """SELECT ?product ?component ?quantity WHERE {
          ?p eshop:hasPartUsage ?u . ?u eshop:usedComponent ?c ; eshop:quantity ?quantity .
          BIND(STRAFTER(STR(?p), STR(ex:)) AS ?product) BIND(STRAFTER(STR(?c), STR(ex:)) AS ?component) }""",
     """MATCH (p:Product {id: row.product}), (c:Component {id: row.component})
        CREATE (p)-[:HAS_PART {quantity: row.quantity}]->(c)"""),

    ("CONTAINS",
     """SELECT ?component ?material ?mass WHERE {
          ?c eshop:hasMaterialContent ?mc . ?mc eshop:material ?m ; eshop:massGrams ?mass .
          BIND(STRAFTER(STR(?c), STR(ex:)) AS ?component) BIND(STRAFTER(STR(?m), STR(ex:)) AS ?material) }""",
     """MATCH (c:Component {id: row.component}), (m:Material {id: row.material})
        CREATE (c)-[:CONTAINS {mass_g: row.mass}]->(m)"""),

    ("customers",
     f"SELECT ?id ?name ?city WHERE {{ ?s a eshop:Customer ; rdfs:label ?name ; eshop:city ?city . {ID} }}",
     "CREATE (:Customer {id: row.id, name: row.name, city: row.city})"),

    ("bills",
     f"""SELECT ?id ?date ?customer WHERE {{
           ?s a eshop:Bill ; eshop:billDate ?date ; eshop:billedTo ?c . {ID}
           BIND(STRAFTER(STR(?c), STR(ex:)) AS ?customer) }}""",
     """MATCH (c:Customer {id: row.customer})
        CREATE (c)-[:PLACED]->(:Bill {id: row.id, date: date(row.date)})"""),

    ("INCLUDES",
     """SELECT ?bill ?product ?quantity ?price WHERE {
          ?b eshop:hasLine ?l . ?l eshop:soldProduct ?p ; eshop:quantity ?quantity ; eshop:unitPrice ?price .
          BIND(STRAFTER(STR(?b), STR(ex:)) AS ?bill) BIND(STRAFTER(STR(?p), STR(ex:)) AS ?product) }""",
     """MATCH (b:Bill {id: row.bill}), (p:Product {id: row.product})
        CREATE (b)-[:INCLUDES {quantity: row.quantity, unit_price: row.price}]->(p)"""),
]

UNIQUE_ID = ["Manufacturer", "Material", "Component", "Product", "Customer", "Bill"]


def driver():
    """Connect to the local Neo4j. Set NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD to override."""
    uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    user = os.environ.get("NEO4J_USER")
    password = os.environ.get("NEO4J_PASSWORD")
    if user:
        login = (user, password)
    else:
        login = None                          # a local Neo4j without a login
    return GraphDatabase.driver(uri, auth=login)


def plain(value):
    """An RDF literal as a value Neo4j can store. Decimals become floats, dates stay text."""
    if value is None:
        return None
    py = value.toPython()                     # rdflib literal -> normal Python value
    if isinstance(py, (bool, int, str)):
        return py                             # Neo4j can store these as they are
    if isinstance(py, Decimal):
        return float(py)                      # 0.3 as a Decimal -> 0.3 as a float
    return str(py)                            # everything else, e.g. a date -> text


def read_rows(data: Graph, sparql: str) -> list[dict]:
    """Run one SPARQL query on the RDF graph. Returns one dict per result row,
    e.g. {"id": "P01", "name": "Voltaris Pulse 6"}."""
    result = data.query(PREFIXES + sparql)
    rows = []
    for row in result:
        values = {}
        for var in result.vars:               # each ?name in the SELECT line
            column = str(var)
            values[column] = plain(row[var])
        rows.append(values)
    return rows


def clear(session) -> None:
    """Delete every node and every relationship in the Neo4j database."""
    session.run("MATCH (n) DETACH DELETE n")


def create_constraints(session) -> None:
    """Make sure that no two nodes of the same kind can have the same id."""
    for label in UNIQUE_ID:
        constraint_name = label.lower() + "_id"
        session.run(f"CREATE CONSTRAINT {constraint_name} IF NOT EXISTS "
                    f"FOR (n:{label}) REQUIRE n.id IS UNIQUE")


def count(session, cypher: str) -> int:
    """Run a Cypher query that returns one number, called c."""
    record = session.run(cypher).single()
    return record["c"]


def load(data: Graph, verbose: bool = False) -> tuple[int, int]:
    """Replace the Neo4j database with this RDF graph. Returns (nodes, relationships)."""
    with driver() as db:
        with db.session() as session:
            clear(session)
            create_constraints(session)

            for step in STEPS:
                name, sparql, cypher = step
                rows = read_rows(data, sparql)                               # read from RDF
                session.run("UNWIND $rows AS row " + cypher, rows=rows)      # write to Neo4j
                if verbose:
                    print(f"  {name:<14} {len(rows)}")

            nodes = count(session, "MATCH (n) RETURN count(n) AS c")
            relationships = count(session, "MATCH ()-[r]->() RETURN count(r) AS c")
    return nodes, relationships


def main() -> None:
    # 1. Read the RDF data.
    data = Graph().parse(GRAPH_DIR / "data.ttl")

    # 2. Check it. Invalid data is never loaded.
    ok, findings = validate(data)
    if not ok:
        print(f"Not loading: the data has {len(findings)} SHACL findings. Run kg.validate.", file=sys.stderr)
        sys.exit(1)

    # 3. Load it into Neo4j and report.
    nodes, relationships = load(data, verbose=True)
    print(f"Loaded {nodes} nodes and {relationships} relationships from {len(data)} triples.")


if __name__ == "__main__":
    main()
