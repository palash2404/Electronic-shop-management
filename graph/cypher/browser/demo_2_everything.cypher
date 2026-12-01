// Everything: all 95 nodes and 243 relationships.
MATCH (n)
OPTIONAL MATCH (n)-[r]->(m)
RETURN n, r, m
