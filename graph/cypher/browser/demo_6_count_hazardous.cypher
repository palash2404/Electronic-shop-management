// How many products contain a hazardous material? A number, so this one is a table: 16.
MATCH (p:Product)-[:HAS_PART]->(:Component)-[:CONTAINS]->(m:Hazardous)
RETURN count(DISTINCT p) AS hazardous_products
