// Graph of ../6_most_reused_components.cypher
// The five components used in the most products, with those products.
MATCH (c:Component)<-[:HAS_PART]-(p:Product)
WITH c, count(p) AS used_in
ORDER BY used_in DESC, c.id
LIMIT 5
MATCH path = (c)<-[:HAS_PART]-(:Product)
RETURN path
