// Graph of ../3_sales_by_category.cypher
// Shows who bought what. The sums are only in the table version.
MATCH path = (:Customer)-[:PLACED]->(:Bill)-[:INCLUDES]->(:Product)
RETURN path
