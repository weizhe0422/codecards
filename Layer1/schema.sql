PRAGMA foreign_keys=ON;
-- One database per immutable source/config snapshot. Short IDs are local to that file.
CREATE TABLE scope(snapshot TEXT PRIMARY KEY, system TEXT NOT NULL, fab TEXT NOT NULL,
 environment TEXT NOT NULL, revision TEXT NOT NULL, db_service TEXT, deployment_ref TEXT);
CREATE TABLE evidence(id TEXT PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL,
 start_line INTEGER NOT NULL CHECK(start_line>0), end_line INTEGER NOT NULL CHECK(end_line>=start_line), snippet TEXT);
CREATE TABLE card(id TEXT PRIMARY KEY, type TEXT CHECK(type IN ('CODE','DATA','ERROR')) NOT NULL,
 logical_key TEXT UNIQUE NOT NULL, name TEXT NOT NULL, evidence_id TEXT NOT NULL REFERENCES evidence);
CREATE TABLE code_card(id TEXT PRIMARY KEY REFERENCES card, language TEXT, kind TEXT,
 qualified_name TEXT, signature_raw TEXT);
CREATE TABLE data_card(id TEXT PRIMARY KEY REFERENCES card, raw_name TEXT,
 owner TEXT, object_type TEXT, resolution TEXT NOT NULL, reference_scope TEXT);
CREATE TABLE error_card(id TEXT PRIMARY KEY REFERENCES card, mechanism TEXT, error_number INTEGER,
 message_literal TEXT, guard_raw TEXT, site_no INTEGER);
CREATE INDEX errors ON error_card(message_literal,error_number);
CREATE TABLE binding(event TEXT, target TEXT NOT NULL REFERENCES code_card, evidence_id TEXT REFERENCES evidence);
CREATE TABLE edge(id TEXT PRIMARY KEY, src TEXT NOT NULL REFERENCES code_card,
 kind TEXT NOT NULL CHECK(kind IN ('CALLS','DB_CALL','READS','INSERTS','UPDATES','DELETES','RAISES','LOOKUP','TRUNCATES')),
 dst TEXT NOT NULL REFERENCES card, resolution TEXT NOT NULL CHECK(resolution IN ('STATIC','CANDIDATE')),
 evidence_id TEXT NOT NULL REFERENCES evidence, literal TEXT);
CREATE INDEX reverse_edge ON edge(dst,kind);
CREATE INDEX forward_edge ON edge(src,kind);
CREATE TABLE gap(path TEXT, start_line INTEGER, reason TEXT);
CREATE VIEW trace AS SELECT e.id,s.name AS caller,e.kind,t.name AS target,e.resolution,
 v.path,v.start_line,v.end_line,v.snippet FROM edge e JOIN card s ON e.src=s.id
 JOIN card t ON e.dst=t.id JOIN evidence v ON e.evidence_id=v.id;
CREATE TABLE sql_call(edge_id TEXT PRIMARY KEY REFERENCES edge, rule_id TEXT, service TEXT,
 method TEXT, sql_arg INTEGER, call_line INTEGER, operation TEXT, sql_text TEXT);
CREATE TABLE sql_flow(id TEXT PRIMARY KEY, source_card TEXT REFERENCES code_card, method TEXT,
 sql_arg INTEGER, state TEXT, reason TEXT, sql_text TEXT, is_template INTEGER, operation TEXT, rule_id TEXT, service TEXT);
CREATE TABLE flow_step(flow_id TEXT REFERENCES sql_flow, seq INTEGER, kind TEXT, detail TEXT,
 card_id TEXT REFERENCES code_card, evidence_id TEXT REFERENCES evidence, PRIMARY KEY(flow_id,seq));
CREATE TABLE flow_edge(flow_id TEXT REFERENCES sql_flow, edge_id TEXT REFERENCES edge, PRIMARY KEY(flow_id,edge_id));
CREATE INDEX flow_by_card ON flow_step(card_id,flow_id);
CREATE VIEW flow_trace AS SELECT s.flow_id,s.seq,s.kind,s.detail,c.name AS method,v.path,
 v.start_line,v.snippet FROM flow_step s LEFT JOIN card c ON s.card_id=c.id JOIN evidence v ON s.evidence_id=v.id;
CREATE TABLE flow_condition(
  flow_id TEXT NOT NULL, seq INTEGER NOT NULL, branch_type TEXT NOT NULL,
  test_line INTEGER NOT NULL, basis TEXT NOT NULL,
  PRIMARY KEY(flow_id,seq), FOREIGN KEY(flow_id,seq) REFERENCES flow_step(flow_id,seq));
CREATE VIEW branch_trace AS
  SELECT f.id AS flow_id,b.seq,f.state,f.operation,f.method AS sink,
         t.method AS origin,t.path,b.test_line,t.start_line AS arm_line,
         b.branch_type,t.detail AS predicate,b.basis,t.snippet
  FROM flow_condition b JOIN sql_flow f ON f.id=b.flow_id
  JOIN flow_trace t ON t.flow_id=b.flow_id AND t.seq=b.seq;

CREATE TABLE ui_label(target TEXT REFERENCES code_card, caption TEXT, evidence_id TEXT REFERENCES evidence);
CREATE TABLE sql_route(entry TEXT REFERENCES code_card, getter TEXT REFERENCES code_card, config TEXT REFERENCES code_card,
 executor TEXT REFERENCES code_card, ref TEXT REFERENCES data_card, branch TEXT, setting TEXT, prefix TEXT,
 call_ev TEXT REFERENCES evidence, assignment_ev TEXT REFERENCES evidence, factory_ev TEXT REFERENCES evidence);
CREATE TABLE card_contract(schema_version TEXT NOT NULL, engine TEXT NOT NULL);
CREATE TABLE card_identity(id TEXT PRIMARY KEY REFERENCES card, uid TEXT NOT NULL UNIQUE,
 match_key TEXT NOT NULL UNIQUE);
CREATE VIEW card_record AS SELECT c.*,i.uid,i.match_key FROM card c JOIN card_identity i USING(id);
