// Graph of ../5_recall_impact.cypher
// The faulty battery C02, the products that use it, and the customers to notify.
MATCH used = (:Component {id: 'C02'})<-[:HAS_PART]-(p:Product)
OPTIONAL MATCH sold = (:Customer)-[:PLACED]->(:Bill)-[:INCLUDES]->(p)
RETURN used, sold
