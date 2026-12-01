// Graph of ../2_critical_material_mass.cypher
// Shows where the critical raw materials are. The grams are only in the table version.
MATCH path = (p:Product)-[:HAS_PART]->(:Component)-[:CONTAINS]->(:CriticalRaw)
RETURN path
