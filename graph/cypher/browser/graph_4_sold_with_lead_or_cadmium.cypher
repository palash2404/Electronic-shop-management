// Graph of ../4_sold_with_lead_or_cadmium.cypher
// Four hops: PLACED, INCLUDES, HAS_PART, CONTAINS.
MATCH path = (:Customer)-[:PLACED]->(:Bill)-[:INCLUDES]->(:Product)
             -[:HAS_PART]->(:Component)-[:CONTAINS]->(m:Material)
WHERE m.name IN ['Lead', 'Cadmium']
RETURN path
