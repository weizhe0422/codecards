-- Bind :message to E042. Carry uncertainty upstream. Prevent cycles.
WITH RECURSIVE upstream(id, route, candidate, depth) AS (
 SELECT id, '/'||id||'/', 0, 0 FROM error_card WHERE message_literal=:message
 UNION ALL
 SELECT e.src, '/'||e.src||u.route, max(u.candidate,e.resolution='CANDIDATE'), u.depth+1
 FROM upstream u JOIN edge e ON e.dst=u.id
 WHERE e.kind IN ('RAISES','CALLS','DB_CALL') AND instr(u.route,'/'||e.src||'/')=0 AND u.depth<30
)
SELECT c.name, u.route, CASE WHEN candidate THEN 'CANDIDATE' ELSE 'STATIC' END AS resolution,
 b.event, v.path, v.start_line FROM upstream u JOIN card c ON c.id=u.id
 JOIN evidence v ON c.evidence_id=v.id LEFT JOIN binding b ON b.target=c.id ORDER BY u.depth;
