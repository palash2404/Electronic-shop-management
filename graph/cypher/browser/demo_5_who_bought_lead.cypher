// Who bought something that contains lead? 3 paths, 2 customers.
MATCH path = (cu:Customer)-[:PLACED]->(:Bill)-[:INCLUDES]->(p:Product)
             -[:HAS_PART]->(:Component)-[:CONTAINS]->(m:Material {name: 'Lead'})
RETURN path
