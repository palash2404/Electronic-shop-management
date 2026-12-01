// One product taken apart: P18, its 3 components and their 8 materials.
MATCH path = (p:Product {id: 'P18'})-[:HAS_PART]->(c:Component)-[:CONTAINS]->(m:Material)
RETURN path
