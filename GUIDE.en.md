# CodeCards Studio 6.2.0 guide

[Install](https://weizhe0422.github.io/codecards/en/) · [Team demo](https://weizhe0422.github.io/codecards/en/team.html) · [Flow map](https://weizhe0422.github.io/codecards/en/flow.html)

Start with the built-in library example. You can explore C#, Delphi, Pascal and PL/SQL without a GitHub account or a model. Open the team workspace for shared reviews, document links or branch tracking. This guide uses English labels for the Chinese controls in the installed app.

## What you can do in 6.2

| Goal | Where to start | Check |
|---|---|---|
| Check cross-language impact | [Trace](#lineage) | Compare directions, evidence and revisions |
| Register branches in bulk | [Systems](#fleet) | Filter, preview and schedule |
| Connect an expert agent | [Read-only keys](#expert) | Share reviewed evidence for one system |
| Reuse a run | Systems and queue → Import | Primary parser card and link totals |
| Compare revisions | Register a branch → Reindex → Quality | Commit, reused files and changes |
| Investigate an error | Issues and cards → E042 | Method, table, lines and guide |
| Find gaps | Quality → Gaps and diagnostics | Candidate lines and false positives |
| Link a manual | Documents → Add or paste CSV | Open the link as a reader |
| Connect a model | Settings → Local model | [Validate](#guard) and confirm each request |
| Analyze C# | Studio → Mixed demo or Git repository | Roslyn, coverage and candidate links |

**First visit**  Open the [team demo](https://weizhe0422.github.io/codecards/en/team.html), select the error card and link the sample document. Changes last only on that page. Install Studio to keep your results.

**Upgrades**  Stop Studio and back up the workspace before replacing the application. Version 6.2.0 reuses 4.0.x, 4.1.x and 5.0.x cards and indexes. Check parser availability and run status at the top of the workspace. Use Copy excerpt or select text manually if clipboard access is blocked. For 2.8.1, an administrator must import each older analysis to share it. Imports leave the original intact.

## Trace code to columns and rules

**SQL quality**  Open Knowledge and audit in Cards.html or Code → Card in the team workspace. Choose Unresolved sites to group paths by file and line. Open a site to inspect its variants. Top counts cover the entire snapshot. Filter the list by purpose and keyword. Text only shows editor, output and regular expression uses. These SQL_TEXT nodes do not create data links. A later execution gets its own QUERY.

**Review candidates**  SQL*Plus names such as `&&owner..LOT_T` and `&owner..LOT_T` keep symbolic owners. Check the actual deployment before attributing them to a fab. Delphi QuoteIdent recovery accepts a single simple name as a candidate. DUAL, table functions and DDL have separate purpose labels and retain their resolution status. The same totals appear under `summary.sqlQuality` in Knowledge.json. Rebuild or reindex older snapshots to enable the dashboard.

**SQL paths in 6.1**  Search for a table and open QUERY. Check the file and execution line against the recovered SQL and its read or write targets. Two calls in one method may share a data link while retaining separate execution sites. Inspect unresolved branches even if a known table is present. Unregistered Delphi components remain candidates.

**Exceptions and replacements**  In Delphi, passing `flags := []` into `StringReplace` replaces only the first match. All matches require `rfReplaceAll`. Check the last successful assignment before a possible division by zero or Oracle string overflow. Named `DBMS_SQL.PARSE` calls bind by `statement`. Static analysis cannot determine which path actually ran.

**Mixed versions**  Upgrade the team workspace before importing jobs. Ordinary exports keep 1.1.0. Jobs containing `trigger`, `view` or `component` require the 1.2.0 contract and a 6.1 reader. For older card consumers, extract layer1.json from the result and run `python3 -IB Layer1/card_contract.py layer1.json --export-v60 compat.zip` in the 6.1 source root. The optional card copy maps triggers and views to procedure and components to method. It records each original kind in gap and original-kinds.json while preserving IDs and edges. Keep the native job. The copy omits the full source index and cannot replace a Studio job.

[6.1 validation and limitations](https://github.com/weizhe0422/codecards/blob/v6.1.0/SQL61-VALIDATION.md)

Stop Studio and back up the workspace before upgrading from 5.1, 6.0 or 6.1. Existing snapshots keep their original results. Reindex the branch or rebuild and import a Studio snapshot. A custom CODECARDS_ROSLYN must emit format 60.

1. Run a mixed demo or analyze a committed branch. Open the knowledge and audit panel in Cards.html, or select a snapshot and Code → Card in the team workspace. Choose English in the panel.
2. Search for a table or a column. Start at SYSTEM, then open FEATURE and PROCESS to reach an entry point. Follow a method to QUERY and then DATA or COLUMN. Check file, line, direction and status. RULE shows branch evidence. INTERFACE shows observed HTTP endpoints and service or database calls.
3. Use Audit to inspect unmatched signals, unknown components, ambiguous columns and parser gaps. Verify the original branch and call arguments. Register the Delphi component with its SQL argument and mode, or add a C# execution method to the wrapper list. Rebuild to verify the result.
4. Check throws, catches, exception handlers and transaction boundaries against runtime logs. Candidate links and source order may differ from the actual path taken.

**Common Delphi 7 code**  No component has to be registered first. The scanner reads `try..except`, `with`, loops, `case`, branches, `Format`, constants, string lists, default parameters and strings passed between methods in source order. A readable table name creates a candidate link. When a shared helper receives the table name from its caller, the link belongs to that caller. Text stored in a property of an in-house component, and SQL handed to one object in several parts, is joined in order and listed as a candidate. SQL inside the string of a SQL Server `EXEC('…')` or `sp_executesql` is read too. Runtime parts appear as `⟨?⟩` and are never guessed. SQL that is only logged, displayed or never executed in its class creates no link. A statement whose table cannot be read is listed as a gap. C# helper methods can return different table names on different branches. Inspect the alternatives on QUERY cards.

**Several statements at one place**  Delphi and PL/SQL code is listed path by path. A QUERY card is known by the place that runs it and by its text. When a method reads one table several times, every statement has a card of its own, even when the link to that table exists already. Variables that one branch sets together are never combined with those of another branch. A path ends at `Exit`, `raise`, `RETURN` or `RAISE`. When a loop replaces a text that it has used, the SQL of the next round is listed as well. When one component gets several statements that other methods open, each statement is listed with the places that run it. SQL in an exception handler or in `finally` is listed for every point where an error can occur. `{$IFDEF}` in Delphi and `$IF` in PL/SQL are listed for each combination of build settings, so the tables of two sites are never joined into one name. A path that cannot be read becomes an unresolved QUERY which says that the tables may be incomplete, and the other paths stay as they are. `Chr(95)`, `#13#10`, `CHR(39)`, `Trim` and `Format` are applied only when the result is certain. Everything else stays `⟨?⟩`. When a shared method adds a condition to the SQL that it receives, or changes it with `StringReplace` or `Format` before running it, the caller shows the complete SQL that is sent. When the result is not certain, it shows `⟨?⟩` and not the tables of the text that was passed in. Beyond 32 combinations of optional filters the list shows representative ones and says so. Every visible table still appears.

**SQL in form files**  Text DFM files are read for `SQL.Strings`, `CommandText`, `InsertSQL` and similar properties, for `TableName` and for stored procedure names. The link belongs to the method that runs the component, such as `qryLot.Open`, and its evidence is the rows of the form file that hold the SQL. Data modules, parent forms, frames, a `ClientDataSet` behind a provider, report previews, and helpers that open a component passed to them all lead to the real component. `SQL.Add` and `SQL[3] := …` are applied to the text that the form or another method has set. When nobody can tell which line changes and the SQL names several tables, `⟨?⟩` stands for the old lines. `Post`, `Delete` and `ApplyUpdates` stand for the write statements stored in the component or its `UpdateSQL`.

A component that no visible method opens gets its own card, labelled "Form component", with a note on how it may be opened, for example `Active = True` or a method of the parent form. SQL that every visible method replaces before running is listed as a gap that names those methods. Writes that a dataset generates by itself have no SQL text and are not listed. Card evidence quotes only the rows that hold SQL, never a connection password. The full-text index still keeps the whole file. Copy a binary DFM first, convert it to text with `convert.exe -i -t` from the Delphi Bin folder and commit the result. Windows has a program of the same name, so use the full path.

**Find a method by what the screen says**  The `Caption` of a button, menu or window leads to the event methods of the same component. In the team workspace open Issues and cards and search for what the screen says. The result names the form caption and shows its rows in the form file as they are. Captions that Delphi writes as codes, such as `#26597#35426` or `#$67E5`, captions that mix codes and quotes, and captions on several rows are all read.

Up to ten methods whose caption says exactly this come first. Blanks between two Chinese characters and a shortcut letter such as `(&Q)` make no difference. Captions that only add brackets or punctuation, such as `Search (F3)` and `Delete...`, or that differ in upper and lower case, are marked as similar and come behind. Numbers, decimal points and `&&` are part of a caption, so `Machine (1)` and `Machine (2)`, or `Version 1.0` and `Version 10`, are different captions. Documents with exactly this title and cards of exactly this name come before the buttons. Documents whose titles only contain the words come behind them.

The caption of a parent, a neighbour, a grid column or a component without an event never leads to another method. Captions set while the program runs, resource strings and translation files are not covered. Literal source matches stay literal, so Chinese text does not find a caption that is written as codes there.

**After you register components**  Links come only from those components, from local helpers that forward SQL to them, from dataset components that set and execute SQL in the same class, and from components whose SQL is stored in a form file. Everything else stays in the gap list. Check the execution path of every candidate.

**Compiler directives**  When an `{$I}` file is missing, or a file uses `{$IF}` or `{$IFOPT}`, the original source is read instead. Methods of every build branch are listed and a gap explains why.

**PL/SQL units**  Packages, type bodies, triggers, views and standalone routines get cards. A nested routine gets its own card named `PACKAGE.OUTER.INNER`. A routine that cannot be parsed leaves a gap and does not hide the rest of the package. A trigger also lists the table it belongs to.

**Example**  Copy `Layer1/catalog.example.json` to `codecards.catalog.json` in the analyzed repository root. Adapt the sample F1 site, TEST environment and LAB service to the snapshot. Commit the dictionary with the source. Analysis uses no live database connection.

~~~sql
INSERT INTO ARCHIVE (N) SELECT x.QTY FROM V_LOT x
~~~

Search for `ARCHIVE.N`. Follow VALUE_TO back to `V_LOT.QTY`, then CATALOG_SOURCE to `PROD.LOT.QTY`. The offline dictionary can describe TABLE, VIEW, MATERIALIZED VIEW, SYNONYM and DBLINK objects. Verify scope mismatches, cycles and unresolved references manually. Use a Studio import when the team registration lacks the environment or service required by the catalog.

**Evidence and limits**  The existing CODE, DATA and ERROR contract remains in layer1.json. Knowledge.json and the knowledge_node, knowledge_edge and knowledge_issue tables in cards.sqlite contain derived cards, links and audit findings. Protect SourceIndex.json and offline HTML as source code. The configuration scanner records keys, sections and locations from INI, XML and App.config. Secrets written directly into the code remain in the source index.

Roslyn binds overloads and inherited methods using the supplied source trees. Missing assemblies, virtual dispatch and runtime values can leave candidates. String analysis explores at most 32 paths per method. Process summaries mark truncation at 12 levels or 96 methods. Deeply nested projections and unknown wrappers can still be incomplete. Independent SQL line signals, C# execution sites and the synthetic regression matrix measure different things. Validate field recall separately.

## C# SQL analysis and source search

1. Stop the previous version and back up your workspace. Reindex registered branches. For fixed snapshots, rerun Studio analysis and import the new job. Older snapshots remain readable without the new source index or SQL report.
2. In the card viewer or flow map, enter a table name. In Team, choose Issues and cards and keep All categories selected. Source matches appear separately from cards. Expand a result to inspect its file and line. The DATA filter limits results to data cards.
3. Expand C# SQL coverage in either viewer or open Quality in Team. Filter by candidate or unresolved, then open a row for the method, path, reconstructed statement, reasons and references. Verify the selected revision and runtime arguments.
4. Try a partial table name if the full name is missing. Literal search is case-insensitive, includes comments, and matches consecutive characters on one line. A split name can match the reconstructed card instead. Search covers decodable committed files in the selected languages.

~~~csharp
var sql = new StringBuilder();
sql.Append("WITH q AS (SELECT id FROM PROD.ZX_LOT_");
sql.Append("EVT) SELECT * FROM q JOIN FAB.TOOL t ON q.id=t.id");
cmd.CommandText = sql.ToString();
~~~

Searching for `ZX_LOT_EVT` should find a read of `PROD.ZX_LOT_EVT` even though the name spans two statements. The other table is `FAB.TOOL`. The local CTE name q is excluded from physical table references.

| Classification | Interpretation |
|---|---|
| Parsed | Static references in reconstructed SQL. They do not establish execution or the existence of a database object. |
| Candidate | Recognizable tables with unknown parameters, branches, mutable fields or no known command. |
| Unresolved | No reliable table name or query. The report includes reasons and source locations. Unknown pieces appear as ⟨?⟩. |
| Source match | Literal text in this snapshot, including comments. It creates no agent evidence. |

Coverage divides fully parsed statements by detected SQL calls and analysis paths. An empty set has no percentage. The count excludes recognized procedure names, unknown APIs and code generated at runtime. It does not measure recall on unseen SQL.

The analysis follows literals, fields, locals, concatenation, interpolation, StringBuilder, common Format and Concat calls, and uniquely resolved parameters and returns up to eight methods. It recognizes OracleCommand, CommandText, common Dapper Query and Execute calls and their async variants. For a custom DAL, add `Repo.ReadData` to the Studio wrapper list. The default SQL argument is the first. For registered Git branches add a DATA rule using the short method name and reindex.

Oracle query trees cover CTEs, aliases, subqueries, comma joins, explicit joins, quoted names and DB links. They distinguish reads and writes for SELECT, INSERT, UPDATE, DELETE and MERGE. Database views, synonyms, table functions and remote catalogs are not expanded. Reflection, ambiguous overloads, dynamic names and complex control flow may require review.

**Check source permissions before sharing.** The result ZIP and its Cards.html and FlowMap.html contain the indexed source files in full. SourceIndex.json holds local text. SQLCoverage.json includes query trees, references, paths and diagnostics. Cleaning the temporary clone keeps these artifacts. Every account in the same team workspace can search its indexed source. Expert Agent remains restricted to reviewed cards and cannot query the raw index.

[Explore all 19 SQL cases](https://weizhe0422.github.io/codecards/en/#sql) · [Regression specification](https://github.com/weizhe0422/codecards/blob/v6.2.0/SQL-REGRESSION.md)

## Impact, data flow and review

1. Run the mixed demo in Studio. Import it from Systems and queue in the team workspace. Register a Git branch separately to track revisions.
2. Search for `BOOK_INVENTORY` and open an upstream trace from its data card. Check `PKG_BOOK.RESERVE`, then `LibraryClient.Reserve` and `TReserveForm.Submit`. Open a method to see its evidence. Arrows retain the original relationship direction.
3. Branch indexes link text DFM events to unique Delphi methods. Convert binary forms to text copies first. Downstream traces include calls, data access and errors. Data flow follows writes to tables and tables to readers. Same-name table links stay inside a single system snapshot and require human confirmation. Check schemas, aliases, dynamic SQL and runtime evidence. Granularity is method and table level.
4. Select 1–8 hops with up to 80 cards and 240 links. After a new index, compare the same root with the previous version. A removed path may still exist elsewhere in the codebase.
5. Reviewers, editors and admins can record a verdict and a non-sensitive note on current cards. Inspect up to 50 entries in review history or filter flagged cards in Quality. Verdicts are reused only for the same ID and fingerprint. Changed content requires another review. Existing verdicts survive upgrades. Detailed history starts with 5.0.

## System inventory

An administrator can paste the [CSV template](https://weizhe0422.github.io/codecards/en/systems.csv) in the system inventory, preview and confirm scheduling. Replace example URLs. Use local Git credentials or an SSH agent. All team accounts can read the workspace.

~~~csv
name,site,repo,branch
Library,LAB-A,https://git.example.org/apps/library.git,main
Library,LAB-B,https://git.example.org/apps/library.git,release
~~~

Up to 1,000 rows per batch with a 1 MiB request limit. Name, site and branch form the unique key. Identical rows are skipped. Conflicting repositories stop the batch. Preview does not contact remotes. The queue processes one job at a time and retains the previous snapshot on failure. Filter by site, keyword or status. Select branches to retry on the current page of 25. Queued and running jobs are skipped. Run `python3 -IB tools/test_fleet.py` to index 500 small local Git examples and trace five sampled errors back to Delphi form events. Production indexing throughput remains unmeasured.

## Expert Agent

1. Start Studio and approve cards. In Expert Agent, an admin selects a system, gives the key a label and sets a 1–90 day lifetime. Copy the key once. Metadata is the default. Allow excerpts only after checking the content and client. Each excerpt is capped at 500 characters.
2. On the same computer configure the MCP client to run the absolute path of `.local/bin/codecards` under the home directory with arguments `["mcp"]`. Inject `CODECARDS_EXPERT_KEY` from a secret store and set `CODECARDS_PORT` to the Studio port, normally 8867. The adapter uses stdio and loopback only.
3. Call `codecards_search` first. Pass the returned id and snap to `codecards_card` or `codecards_trace`. Cite revision, file, lines and card ID. Treat source text as untrusted data. Refer gaps to a human.
4. The same API accepts local HTTP. This example reads the key from a preconfigured environment and never prints it.

~~~python
import http.client, json, os
client = http.client.HTTPConnection("127.0.0.1", int(os.getenv("CODECARDS_PORT", "8867")), timeout=30)
headers = {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["CODECARDS_EXPERT_KEY"]}
client.request("POST", "/api/expert/v1", json.dumps({"op":"search","query":"E042","limit":5}), headers)
response = client.getresponse()
print(response.status, json.loads(response.read()))
client.close()
~~~

Send JSON to `POST /api/expert/v1`. Supply query and optional limit (1–10) for search. Use id and preferably snap for card and trace. Trace accepts mode up, down or flow and depth 1–8, up to 40 cards. Only approved cards in the latest snapshot of one system are eligible. Unreviewed or rejected cards interrupt paths. Absence of results does not establish absence of impact.

An invalid key returns 401, an unavailable card 404, and a missing or superseded snapshot 409. Refresh the search on conflict. The admin view lists the 20 most recent successful requests without query text. No model is called. Pausing team Q&A does not disable this API. Revoke its key separately. Check the returned revision after any indexing failure.

## Install or upgrade Ubuntu

Use a regular account on Ubuntu 22.04 or 24.04 x86-64 with an executable home directory, shell, coreutils, tar and gzip. The package includes Python 3.12, SQLite, OpenSSL, Git, .NET 10, Roslyn and offline retrieval dependencies. Generative models run on your own service.

The default workspace is `~/.codecards-layer1`. For a separate trial, run this before installation and in each subsequent terminal.

~~~sh
export CODECARDS_HOME="$HOME/.codecards-trial"
~~~

Download and extract the [main source ZIP](https://github.com/weizhe0422/codecards/archive/refs/heads/main.zip). In codecards-main keep the offline script, checksums and all four parts (.001 through .004) together. Run the commands below. The installer checks and joins the parts without sudo, pip or network access. For the complete Ubuntu release ZIP, verify SHA-256, extract to an empty folder and replace the first command with `sh install.sh` in that folder.

~~~sh
sh offline/install.sh
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

For `No module named _sqlite3`, launch with the installed wrapper above to use the bundled Python. For permission errors check executable mounts. For checksum failures replace the entire offline folder with a matching set. Add `--no-setup` to configure in the browser. After installation you can remove the downloaded and extracted copies. If an upgrade fails, keep the previous installation. With a previous switch record, stop Studio and run `sh offline/install.sh --undo`. Version 2.7.x still needs the previous system Python.

1. Choose a workspace name, default branch and demo or Git source.
2. Select parsers with arrows and Space. Enter confirms and Esc exits. Text mode accepts comma-separated numbers. The first Delphi parser supplies the cards, others supply comparisons. All share PL/SQL analysis.
3. Keep port 8867 or choose 0 for automatic assignment. Enable cleanup of temporary clones.
4. Review and save. The browser and terminal share settings. Port changes apply on restart. Canceling setup keeps Studio installed.

Studio runs in the foreground on 127.0.0.1. Use the private login code shown in the terminal. To retrieve it, use the same account and workspace in another terminal. Signing out invalidates current browser sessions. Closing a tab leaves Studio running. Wait for jobs to finish and press Ctrl+C to stop. Each restart issues a new code.

~~~sh
~/.local/bin/codecards token
~/.local/bin/codecards status
~/.local/bin/codecards console
~/.local/bin/codecards setup
~~~

Stop the service before terminal configuration. For unattended setup, `~/.local/bin/codecards setup --defaults` refuses to overwrite existing settings.

## Install on macOS

Stop Studio and back up the workspace. Install Python 3.9+ and Git. Download the [Mac ZIP](https://github.com/weizhe0422/codecards/releases/download/v6.2.0/CodeCards-6.2.0-Mac.zip) and run these commands from Downloads.

~~~sh
python3 -I CodeCards-6.2.0-Mac.zip
~/.local/bin/codecards doctor
~/.local/bin/codecards start
~~~

On Apple Silicon the first build of external Delphi parsers needs Apple developer tools and ARM64 Free Pascal. Intel Macs can use the built-in parser. See [Roslyn](#roslyn) for C#.

## Team workspace

Enter the terminal code in Studio and open the team workspace. Other members use their own accounts at `/hub`. The default is `http://127.0.0.1:8867/hub`. Check the port at startup. Private analyses stay private until imported.

### Import a snapshot or register a branch

| Feature | Import a completed run | Register Git |
|---|---|---|
| Systems and queue | Import Studio analysis | Register system |
| Input | Primary cards and links | System, site, Git URL or absolute local path and branch |
| Updates | Fixed snapshot | Reindex, schedule or GitLab Push Hook |
| Ranking | Original UI, SQL routes and state links | Team index and document titles |
| Quality | Missing candidate metrics show a dash | Parser comparison, gaps and changes |

An import copies the full `layer1.json` into the shared database. All accounts can read cards and excerpts. Import only shareable projects. See the original run for secondary parsers.

Branch analysis uses a temporary shallow clone, reads Git objects without checking out or executing the project, and cleans up on normal completion. Sync reuses results by blob, path, parser and rules, then rebuilds links. Failures preserve the last version. Limits are 8 MiB per file and 256 MiB to parse per run. Decoding tries UTF-8 then CP950.

**Unreadable characters** A file with user-defined characters, a Chinese character cut in half or stray bytes still gets its cards, and a gap entry names the lines. User-defined characters keep the private code points of Windows, so they show as boxes on a computer without the matching font. An unreadable character shows as �, and a table name that contains one is listed as unresolved. A control character other than a page break shows as � too when it touches a word. Files in encodings other than UTF-8 and Big5, such as GBK, get their cards too, with their Chinese text shown as �.

**Large systems** Each index runs in a separate process and may use up to three quarters of the host's memory by default. An index that needs more, or runs for more than four hours, is stopped, while the service keeps running with the previous version. Set the environment variable `CODECARDS_INDEX_MEMORY_MB` before you start the service to change the limit. Administrators and editors can cancel a waiting or running index in the overview or in Systems and queue. A system has at most one running and one waiting index. The waiting one reads the newest commit and rules when it starts, so it also covers every sync, push or rule change until then. If the service stops during an index, a restart repeats it once only. Studio runs each analysis and version comparison in a separate process as well. If a large result does not fit into memory for import, register its Git branch instead.

### Trace E042 to a document

1. In Issues and cards select the library system and version, then search for `E042`. Follow `PKG_BOOK.RESERVE` and inspect the stock check on `BOOK_INVENTORY`.
2. On the latest snapshot choose Link document. Add a title and URL. For system-wide links use Documents and leave the card ID empty.
3. To import in bulk, paste UTF-8 CSV. Download the [sample mapping](https://weizhe0422.github.io/codecards/document-links.csv). Use your URLs and the 24-character IDs from local cards. Public demo IDs are specific to that snapshot.

~~~csv
title,url,card_id
Reservation guide,https://docs.example.org/reserve,
~~~

Keep column order. A request can contain up to 1,000 entries and 1 MiB. An invalid row cancels the batch. Matching system, card and URL updates the title. Use HTTP(S) without credentials, signed URLs or keys. The document host controls access. CodeCards stores links without fetching content. Relink renamed or removed cards.

### Issue regression and model answers

After a search, reviewers or editors can mark one expected card per query and test Top 5. Reserve separate unseen tickets for acceptance testing.

### Safety and handoff

Team Q&A starts disabled. Search, indexing, graphs and manual handoff work without a model. This control applies only to team Q&A. Gap filling, connection tests and retrieval have separate behavior. The model has no authority to operate other systems.

**Try a handoff**  On the latest snapshot search for `請重啟服務` (restart the service), optionally enter INC-42, and preview the model question. Local rules intercept this action request even without a model. In Safety and handoff claim the case, check the evidence and record the outcome. You can also hand off manually with a shareable summary.

**Enable read-only answers**

1. As administrator configure the local model. Import the library run, search E042 and mark the correct error card.
2. On the latest snapshot check the endpoint and model, then validate and enable. Local replay requires at least one labeled query and every expected card in the top five. If it fails, review labels and indexing. Manual search remains available.
3. The model then receives only a synthetic RetryCount test. It must return a JSON object with `answer` equal to the string `7` and `citations` equal to `["T1"]`. This checks format and references. Test accuracy separately on unseen cases.
4. In Issues and cards the administrator previews the query, up to five excerpts, document titles, version, endpoint and model. Confirm once within five minutes to send. Verify the resulting draft against cards and line numbers.

| Situation | Response |
|---|---|
| Action or sensitive input rule matched, no cards, or a candidate judged incorrect | Create a handoff before sending |
| Timeout, handoff request, invalid citation or restricted output | Hide the answer and create a handoff |
| Administrator pauses Q&A | Block new requests and discard late answers into handoff. Already sent data cannot be recalled. |
| Restart, model change, new snapshot, changed review, label or document mapping | Require fresh validation |

Readers can search. Reviewers, editors and administrators can view, create and claim cases for the system. The claimant or administrator must record an outcome to close. The list includes open cases and the last 15 closed cases. Evidence locations remain visible beyond the 50 recent snapshots. Notify on-call staff and update external tickets yourself.

Only administrators can enable, pause or inspect Q&A decisions. Search local `team.sqlite` records by trace ID for time, account, model, rule version and references. Administrators share the Studio identity. New records omit full prompts and answers by default. Ticket IDs, summaries, outcomes and labeled queries are retained. Exclude sensitive data. Keyword and credential detection can miss cases or flag valid questions. Review every request. The local database has no tamper protection.

### Quality and shared rules

- Candidate lines form the denominator for method, SQL and error metrics. Link rate counts cards with a link. Manual accuracy covers reviewed cards only. Candidate rules can miss code.
- Inspect 50 recent snapshots, up to 250 changes and 250 gaps per snapshot, and 650 characters and 40 links per card. Reviews follow content fingerprints.
- Administrators can map short call names to DATA or ERROR. Changing rule activation rebuilds registered branches. Check gaps and false positives at the same commit. Names can have different meanings across systems.
- In 17 known imported pre-fix cases the target was indexed in 16. Top 1 reached 7/17 and Top 5 improved from 7/17 to 13/17. HeidiSQL #1557 ranked first. This development set does not measure new issues or live Git accuracy.

### Local accounts and roles

| Role | Permissions |
|---|---|
| Reader | Search all systems, cards, links and mappings |
| Reviewer | Also assess cards and label issues |
| Editor | Also manage mappings and sync branches |
| Administrator | Studio login code, accounts, projects, rules, webhooks and Q&A |

Create accounts in Permissions. Copy the one-time key and deliver it securely. Members use separate browser profiles at `/hub`. Sessions last eight hours. Revocation ends access. Keep the administrator code and browser private. Read access spans all systems.

The workspace database `runs/team.sqlite` contains excerpts, document URLs, queries and reviews. Snapshots accumulate. Monitor disk use and stop the service before backing up the whole workspace.

### GitLab Push Hook

Studio binds to 127.0.0.1. In Systems and queue create a key for the registered branch. A remote GitLab needs a controlled relay for only `POST /api/gitlab/{system-id}`. Use a local Host and preserve `X-Gitlab-Token`, `X-Gitlab-Event` (Push Hook) and `X-Gitlab-Event-UUID`. Duplicate event IDs are ignored. Jobs read branch state at execution time. Keep Studio private. Configure TLS, network access controls and a reverse proxy for intranet use.

## Roslyn

The Mac ZIP bundles self-contained .NET 10 and Roslyn for Apple Silicon and Intel. Only the matching runtime is installed. Ubuntu x86-64 also includes Roslyn. No target SDK download is needed. Mac still needs Git and Python 3.9+. Clear stale overrides with `unset CODECARDS_ROSLYN` and verify Roslyn with `~/.local/bin/codecards doctor`.

1. Choose Mixed demo or Git repository on the home screen. Enter your repository and branch for Git. Auto detection selects supported extensions in a single commit. Select languages manually to narrow the run.
2. C# uses Roslyn and PL/SQL uses the shared parser. Select Delphi engines in priority order. The first builds primary cards. Preview and confirm the run. The website opens a fixed snapshot only.
3. Search E042 in Links. Follow PKG_BOOK.RESERVE to TReserveForm.Submit and LibraryClient.Reserve. The mixed demo yields 13 cards and 11 links. Include candidates on the map. Import this snapshot to share it with the team.
4. In Coverage select C#. The denominator includes all nonblank lines including declarations and comments. It measures ranges only. The ZIP keeps cards, evidence, graphs and coverage after temporary clone cleanup.

Studio reads syntax without building or running the target project. See [SQL analysis and source lookup](#sql). Upgrade custom CODECARDS_ROSLYN overrides to the 6.0 format or remove them to use the bundled helper.

## Local LLM authentication

In Settings → Local model enter the full internal OpenAI-compatible Chat Completions URL, model ID and key value alone. Choose one mode. Studio never retries with the other scheme.

- A (default) sends `Authorization: Bearer <token>`.
- B sends `api-key: <token>`.
- Leave the key empty for anonymous endpoints. Prefer HTTPS and provide an absolute CA file path if needed. The connection test sends a JSON format check without code. Reload analysis pages after success.
- Gap filling, semantic cards, rules and issue expansion share settings. Keys stay in service memory. Reenter after restart or changes to mode, URL, HTTP options or CA. To clear a key disable reuse and save an empty value.
- SQL component discovery uses `CODECARDS_AUTH_MODE` set to `bearer` or `api-key` and `CODECARDS_KEY`. See Layer1/DISCOVERY.md.

## Headless Ubuntu

If SSH forwarding is permitted, start Studio on Ubuntu.

~~~sh
~/.local/bin/codecards start --no-browser --port 8867
~~~

Then on the workstation substitute the actual account and host.

~~~sh
ssh -N -L 127.0.0.1:8867:127.0.0.1:8867 user@ubuntu-host
~~~

Open http://127.0.0.1:8867/ on the workstation and enter the code. Git paths, credentials and CA files belong on Ubuntu.

## Single analysis

Select the library example, then CodeCards, DelphiAST and Tree-sitter Pascal in order. Preview and confirm. Expect 6 code cards, 3 data cards, 1 error and 8 links. Select PKG_BOOK.RESERVE to check BOOK_INVENTORY, RESERVATION, E042 and line numbers. Switch between Delphi and PL/SQL in Coverage. A covered range can still contain missed SQL and errors.

The four-file website download yields 3 code cards, 2 data cards, 1 error and 6 links. The built-in sample adds shared components.

For Git use an absolute path or approved internal HTTPS or SSH URL and branch. Authenticate as the same account beforehand. Keep credentials out of URLs. Cleanup removes the temporary clone only. Secure the original repository, ZIP, source metadata and any logs containing code.

Analysis works without a model. For optional assistance review the destination and excerpts before sending. Explore Tools and Advanced mode for more workflows.

## Versions and storage

Releases live under `~/.local/share/codecards/releases/6.2.0-<digest>` with launcher `~/.local/bin/codecards`. Installation leaves PATH, shell profiles and system services unchanged. Reinstall verifies the same version and retains other releases and existing data. For rollback stop the service and use the previous installer and a compatible backup. To uninstall verify paths and remove the launcher and unused releases. Manage workspace data separately.

From Layer1 run `python3 -EsB -X utf8 -m unittest -q`. See UBUNTU.md, SEMANTIC.md, PILOT.md and RETRIEVAL.md. Historical reports retain original versions and test conditions.

## Source builds and replay

From Layer1 run `python3 -B validate_team.py` on Linux x86-64 with executable Tree-sitter Pascal to replay 17 known issues on pre-fix snapshots. This is a regression set.

With vendor/runtime.tar.gz prepared, run `bash tools/add_roslyn.sh` before Ubuntu packaging. Builders need Linux x64, the .NET 10 SDK and network access. The target runs offline. Licenses and notices are under .runtime/roslyn. See [runtime](https://github.com/dotnet/runtime) and [Roslyn](https://github.com/dotnet/roslyn).
