// Only the hazardous materials in P18: lead, cadmium, nickel and decaBDE.
MATCH path = (p:Product {id: 'P18'})-[:HAS_PART]->(:Component)-[:CONTAINS]->(m:Hazardous)
RETURN path
