// Graph of ../1_hazardous_products.cypher
MATCH path = (p:Product)-[:HAS_PART]->(:Component)-[:CONTAINS]->(:Hazardous)
RETURN path
