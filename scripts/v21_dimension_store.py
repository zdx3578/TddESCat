"""Transactional offline materialization of definitions, instantiations and their evidence."""
from collections import Counter
from itertools import groupby
import json
from pathlib import Path
import sqlite3

from scripts.v21_dimension_program import Catalog, encode, identify, require


SCHEMA = """
CREATE TABLE IF NOT EXISTS definition(
  id INTEGER PRIMARY KEY, digest TEXT UNIQUE NOT NULL, material TEXT NOT NULL,
  name TEXT NOT NULL, version INTEGER NOT NULL, UNIQUE(name,version));
CREATE TABLE IF NOT EXISTS argument(
  definition INTEGER REFERENCES definition, slot INTEGER, input INTEGER REFERENCES definition,
  PRIMARY KEY(definition,slot)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS users ON argument(input,definition);
CREATE TABLE IF NOT EXISTS run(
  id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL, identity TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS source(
  id INTEGER PRIMARY KEY, run INTEGER REFERENCES run, event TEXT, sequence INTEGER,
  receipt TEXT NOT NULL, UNIQUE(run,event), UNIQUE(run,sequence));
CREATE TABLE IF NOT EXISTS binding(
  id INTEGER PRIMARY KEY, source INTEGER REFERENCES source, scope TEXT NOT NULL, instance TEXT NOT NULL,
  UNIQUE(source,scope));
CREATE TABLE IF NOT EXISTS basis(
  id INTEGER PRIMARY KEY, source INTEGER REFERENCES source, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ground(
  basis INTEGER REFERENCES basis, source INTEGER REFERENCES source, PRIMARY KEY(basis,source)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_source ON ground(source,basis);
CREATE TABLE IF NOT EXISTS reading(
  id INTEGER PRIMARY KEY, binding INTEGER REFERENCES binding, definition INTEGER REFERENCES definition,
  basis INTEGER REFERENCES basis, value TEXT, unknown TEXT, elapsed_ns INTEGER NOT NULL,
  CHECK((value IS NULL)<>(unknown IS NULL)), UNIQUE(binding,definition));
CREATE INDEX IF NOT EXISTS by_basis ON reading(basis) WHERE basis IS NOT NULL;
CREATE INDEX IF NOT EXISTS by_definition ON reading(definition,binding);
CREATE TABLE IF NOT EXISTS consumer(
  reading INTEGER REFERENCES reading, purpose TEXT, uses INTEGER NOT NULL,
  PRIMARY KEY(reading,purpose)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS origin(
  id INTEGER PRIMARY KEY, definition INTEGER REFERENCES definition, task TEXT NOT NULL,
  cause TEXT NOT NULL, cost_ns INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS witness(
  origin INTEGER REFERENCES origin, reading INTEGER REFERENCES reading, kind TEXT,
  PRIMARY KEY(origin,kind,reading)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS attestations ON witness(reading,origin);
CREATE TABLE IF NOT EXISTS application(
  reading INTEGER REFERENCES reading, origin INTEGER REFERENCES origin, purpose TEXT NOT NULL,
  PRIMARY KEY(reading,origin,purpose)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS use_of_proof ON application(origin,reading);
CREATE TABLE IF NOT EXISTS change(
  revision INTEGER PRIMARY KEY, source INTEGER REFERENCES source, withdraw INTEGER NOT NULL,
  reason TEXT NOT NULL, visited INTEGER NOT NULL, changed INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS withdrawn(source INTEGER PRIMARY KEY REFERENCES source);
CREATE TABLE IF NOT EXISTS blocked(
  reading INTEGER REFERENCES reading, source INTEGER REFERENCES source,
  PRIMARY KEY(reading,source)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS by_cause ON blocked(source,reading);
PRAGMA user_version=1;
"""

# Parents of a reading are the inputs of its definition at that same binding.
# Memoizing the edges per definition avoids copying every edge at every event.
IMPACT = """
WITH RECURSIVE affected(id) AS (
  SELECT r.id FROM ground g JOIN reading r ON r.basis=g.basis WHERE g.source=?
  UNION
  SELECT child.id FROM affected a JOIN reading parent ON parent.id=a.id
  JOIN argument arg ON arg.input=parent.definition
  JOIN reading child ON child.binding=parent.binding AND child.definition=arg.definition
) SELECT id FROM affected
"""


class Library:
    """One write transaction per context. A bad receipt rolls back the entire import."""

    def __init__(self, path, *, readonly=False):
        self.path = Path(path)
        self.readonly = readonly
        self.db = None

    def __enter__(self):
        mode = "ro" if self.readonly else "rwc"
        self.db = db = sqlite3.connect(self.path.resolve().as_uri()+"?mode="+mode, uri=True)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0 and not self.readonly:
                require(not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone(), "unexpected database")
                db.executescript(SCHEMA)
                version = db.execute("PRAGMA user_version").fetchone()[0]
            require(version == 1, "unsupported dimension library")
            db.execute("BEGIN" if self.readonly else "BEGIN IMMEDIATE")
            self.shared = {}
            rows = list(db.execute("SELECT id,digest,material FROM definition ORDER BY id"))
            self.catalog = Catalog.restore([json.loads(row[2]) for row in rows])
            self.ids = {digest: key for key, digest, _ in rows}
            require(list(self.ids) == list(self.catalog.nodes), "definition digest mismatch")
            expected = [(self.ids[k], j, self.ids[p]) for k, args in self.catalog.inputs.items()
                        for j, p in enumerate(args)]
            require(expected == list(db.execute("SELECT * FROM argument ORDER BY definition,slot")),
                    "different dependency graph")
            return self
        except BaseException:
            db.close()
            raise

    def __exit__(self, kind, value, traceback):
        try:
            if kind is None:
                self.db.commit()
            else:
                self.db.rollback()
        finally:
            self.db.close()

    def publish(self):
        verified = Catalog.restore(self.catalog.export())
        require(list(verified.nodes) == list(self.catalog.nodes), "mutated program")
        for digest, material in verified.nodes.items():
            if digest in self.ids:
                continue
            uid = self.db.execute("INSERT INTO definition(digest,material,name,version) VALUES(?,?,?,?)",
                                  (digest, encode(material), material["name"], material["version"])).lastrowid
            self.ids[digest] = uid
            self.db.executemany("INSERT INTO argument VALUES(?,?,?)",
                                ((uid, j, self.ids[k]) for j, k in enumerate(verified.inputs[digest])))
        return identify(verified.export())

    def run(self, token, identity):
        require(token and identity and isinstance(identity, dict), "missing source identity")
        return self.db.execute("INSERT INTO run(token,identity) VALUES(?,?)", (token, encode(identity))).lastrowid

    def source(self, run, event, sequence, receipt):
        require(event and type(sequence) is int and sequence >= 0 and receipt, "unidentified receipt")
        return self.db.execute("INSERT INTO source(run,event,sequence,receipt) VALUES(?,?,?,?)",
                               (run, event, sequence, encode(receipt))).lastrowid

    def grounds(self, source, group, references):
        """Index the common support of a domain only once, regardless of its number of bindings."""
        db = self.db
        refs = sorted(set(references) | {source})
        uid = db.execute("INSERT INTO basis(source,name) VALUES(?,?)", (source, group)).lastrowid
        db.executemany("""INSERT INTO ground SELECT ?,s.id FROM source s JOIN source t
            ON s.run=t.run AND s.sequence<=t.sequence WHERE s.id=? AND t.id=?
            AND NOT EXISTS (SELECT 1 FROM withdrawn WHERE source=s.id)""",
                       ((uid, ref, source) for ref in refs))
        require(db.execute("SELECT COUNT(*) FROM ground WHERE basis=?", (uid,)).fetchone()[0]
                == len(refs), "withdrawn, external or future source")
        self.shared[uid] = (source, group)
        return uid

    def record(self, source, scope, instance, evaluation, *, dependencies=None, basis_by_role=None, basis_by_name=None):
        """Record one observation. Evidence sets may be shared by many separate ports."""
        require(scope and evaluation.catalog is self.catalog and evaluation.readings, "unbound evaluation")
        db = self.db
        bound = db.execute("INSERT INTO binding(source,scope,instance) VALUES(?,?,?)",
                           (source, scope, encode(instance))).lastrowid
        deps = {"current": (source,), **(dependencies or {})}
        basis = {}
        rows = {}
        for key, reading in evaluation.readings.items():
            material = self.catalog.nodes[key]
            require(key in self.ids, "publish definitions before materializing")
            origin = None
            if not self.catalog.inputs[key]:
                group = (basis_by_name or {}).get(material["name"],
                                                   (basis_by_role or {}).get(material["role"], "current"))
                if group not in basis:
                    origin = deps[group]
                    if type(origin) is int:
                        require(self.shared.get(origin) == (source, group), "stale or foreign support")
                    else:
                        origin = self.grounds(source, group, origin)
                    basis[group] = origin
                origin = basis[group]
            else:
                require(all(arg in rows for arg in self.catalog.inputs[key]), "missing value dependency")
            data = None if reading.reason else encode(reading.value)
            rows[key] = db.execute("""INSERT INTO reading(binding,definition,basis,value,unknown,elapsed_ns)
                    VALUES(?,?,?,?,?,?)""", (bound, self.ids[key], origin, data, reading.reason,
                                             reading.elapsed_ns)).lastrowid
        db.executemany("INSERT INTO consumer VALUES(?,?,?)", ((rows[k], use, n)
                       for (k, use), n in evaluation.requests.items()))
        return rows

    def explain(self, key, task, cause, cost_ns, witnesses):
        """Keep the computation even if the evidence for a particular use later fails."""
        require(task and cause and type(cost_ns) is int and cost_ns >= 0 and witnesses, "empty discovery")
        uid = self.db.execute("INSERT INTO origin(definition,task,cause,cost_ns) VALUES(?,?,?,?)",
                              (self.ids[key], task, encode(cause), cost_ns)).lastrowid
        self.db.executemany("INSERT INTO witness VALUES(?,?,?)",
                            ((uid, row, kind) for kind, rows in witnesses.items() for row in rows))
        require(self.db.execute("SELECT 1 FROM witness WHERE origin=?", (uid,)).fetchone(), "empty witness set")
        return uid

    def apply(self, origin, reading, purpose):
        """A realized decision can lose its justification without erasing the observed result."""
        found = self.db.execute("""SELECT 1 FROM reading r JOIN origin o ON o.definition=r.definition
            JOIN consumer c ON c.reading=r.id WHERE o.id=? AND r.id=? AND c.purpose=?""",
            (origin, reading, purpose)).fetchone()
        require(found and self.usable(origin) and self.value(reading)[1] is None, "unavailable proof or use")
        self.db.execute("INSERT INTO application VALUES(?,?,?)", (reading, origin, purpose))

    def supported(self, origin, purpose):
        if not self.usable(origin):
            return 0
        return self.db.execute("""SELECT COUNT(*) FROM application a JOIN reading r ON r.id=a.reading
                WHERE a.origin=? AND a.purpose=? AND r.unknown IS NULL
                AND NOT EXISTS (SELECT 1 FROM blocked b WHERE b.reading=a.reading)""",
                (origin, purpose)).fetchone()[0]

    def revise(self, source, withdraw, reason):
        db = self.db
        require(type(withdraw) is bool and reason, "unidentified change")
        inactive = db.execute("SELECT 1 FROM withdrawn WHERE source=?", (source,)).fetchone()
        require(bool(inactive) != withdraw, "already in the requested state")
        self.shared.clear()
        db.execute("CREATE TEMP TABLE IF NOT EXISTS affected_rows(id INTEGER PRIMARY KEY)")
        db.execute("DELETE FROM affected_rows")
        if withdraw:
            db.execute("INSERT INTO withdrawn VALUES(?)", (source,))
            db.execute("INSERT INTO affected_rows "+IMPACT, (source,))
        else:
            db.execute("INSERT INTO affected_rows SELECT reading FROM blocked WHERE source=?", (source,))
            db.execute("DELETE FROM blocked WHERE source=?", (source,))
            db.execute("DELETE FROM withdrawn WHERE source=?", (source,))
        changed = [i for i, in db.execute("""SELECT id FROM affected_rows a WHERE NOT EXISTS
                   (SELECT 1 FROM blocked b WHERE b.reading=a.id) ORDER BY id""")]
        visited = db.execute("SELECT COUNT(*) FROM affected_rows").fetchone()[0]
        if withdraw:
            db.execute("INSERT INTO blocked SELECT id,? FROM affected_rows", (source,))
        revision = db.execute("""INSERT INTO change(source,withdraw,reason,visited,changed) VALUES(?,?,?,?,?)""",
                              (source, int(withdraw), reason, visited, len(changed))).lastrowid
        origins = [oid for oid, in db.execute("""SELECT DISTINCT w.origin FROM affected_rows a
                   JOIN witness w ON w.reading=a.id ORDER BY w.origin""")]
        return dict(revision=revision, examined=visited, changed=changed, recheck=origins)

    def value(self, reading):
        data, reason, blocked = self.db.execute("""SELECT r.value,r.unknown,
            EXISTS(SELECT 1 FROM blocked b WHERE b.reading=r.id) FROM reading r WHERE r.id=?""",
                                               (reading,)).fetchone()
        if blocked:
            return None, "withdrawn"
        return (None, reason) if reason else (json.loads(data), None)

    def usable(self, origin):
        """Does this particular proof still have its complete set of witnesses?"""
        row = self.db.execute("""SELECT COUNT(*),SUM(r.unknown IS NOT NULL OR EXISTS
            (SELECT 1 FROM blocked b WHERE b.reading=r.id))
            FROM witness w JOIN reading r ON r.id=w.reading WHERE w.origin=?""", (origin,)).fetchone()
        return bool(row[0]) and row[1] == 0

    def proofs(self, task):
        return [(uid, key) for uid, key in self.db.execute("""SELECT o.id,d.digest FROM origin o
                JOIN definition d ON d.id=o.definition WHERE o.task=? ORDER BY o.id""", (task,))
                if self.usable(uid)]

    def verify(self):
        """Re-evaluate every program and independently rebuild all invalidation paths."""
        db = self.db
        require(db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
                and not db.execute("PRAGMA foreign_key_check").fetchone(), "damaged storage")
        require(not db.execute("""SELECT 1 FROM ground g JOIN basis x ON x.id=g.basis
                 JOIN source s ON s.id=g.source JOIN source t ON t.id=x.source
                 WHERE s.run<>t.run OR s.sequence>t.sequence LIMIT 1""").fetchone(),
                "noncausal input")
        require(not db.execute("""SELECT 1 FROM reading r JOIN binding b ON b.id=r.binding
                 JOIN basis x ON x.id=r.basis WHERE b.source<>x.source OR NOT EXISTS
                 (SELECT 1 FROM ground g WHERE g.basis=x.id AND g.source=b.source) LIMIT 1""").fetchone(),
                "detached binding")
        bad = dict(db.execute("""SELECT id,material FROM definition WHERE name<>json_extract(material,'$.name')
               OR version<>json_extract(material,'$.version')"""))
        require(not bad, "mislabelled signature")
        require(not db.execute("""SELECT 1 FROM consumer c JOIN reading r ON r.id=c.reading
                 JOIN definition d ON d.id=r.definition WHERE c.uses<1 OR NOT EXISTS
                 (SELECT 1 FROM json_each(d.material,'$.uses') j WHERE j.value=c.purpose) LIMIT 1""").fetchone(),
                "forbidden consumer")
        require(not db.execute("""SELECT 1 FROM application a JOIN origin o ON o.id=a.origin
                 JOIN reading r ON r.id=a.reading WHERE o.definition<>r.definition OR NOT EXISTS
                 (SELECT 1 FROM consumer c WHERE c.reading=a.reading AND c.purpose=a.purpose) LIMIT 1""").fetchone(),
                "detached application")
        terms = {v: k for k, v in self.ids.items()}
        unavailable = {i for i, in db.execute("SELECT source FROM withdrawn")}
        blocked = {}
        if unavailable:
            for basis, source in db.execute("SELECT basis,source FROM ground JOIN withdrawn USING(source)"):
                blocked.setdefault(basis, set()).add(source)
        records = db.execute("""SELECT binding,id,definition,value,unknown,basis FROM reading
                                ORDER BY binding,definition""")
        count = 0
        expected = set()
        for _, batch in groupby(records, key=lambda r: r[0]):
            values, missing, causes = {}, {}, {}
            evaluation = self.catalog.bind(values, unknown=missing)
            for _, uid, term, data, reason, basis in batch:
                key = terms[term]
                node, parents = self.catalog.nodes[key], self.catalog.inputs[key]
                if parents:
                    require(basis is None and all(p in causes for p in parents), "missing operand")
                    causes[key] = set().union(*(causes[p] for p in parents))
                else:
                    require(basis is not None, "missing primary evidence")
                    if reason:
                        missing[node["name"]] = reason
                    else:
                        values[node["name"]] = json.loads(data)
                    causes[key] = blocked.get(basis, set())
                read = evaluation.read(key)
                require((None if read.reason else encode(read.value), read.reason) == (data, reason),
                        "materialized value does not follow from operands")
                expected.update((uid, source) for source in causes[key])
                count += 1
        require(set(db.execute("SELECT reading,source FROM blocked")) == expected, "stale invalidation")
        return count

    def backfill(self, keys, bindings=None):
        """Extend old instances from stored operands only. Never acquire a new input."""
        require(not self.readonly, "read-only materialization")
        wanted = set()

        def visit(key):
            require(key in self.ids, "unpublished dimension")
            if key not in wanted:
                wanted.add(key)
                for parent in self.catalog.inputs[key]:
                    visit(parent)

        for key in keys:
            visit(key)
        require(wanted, "no requested dimension")
        db = self.db
        # Do not mix scopes: a missing port on this binding cannot be borrowed
        # from another binding, even if it is at the very same action.
        where = ""
        if bindings is not None:
            db.execute("CREATE TEMP TABLE IF NOT EXISTS restrict_bind(id INTEGER PRIMARY KEY)")
            db.execute("DELETE FROM restrict_bind")
            db.executemany("INSERT INTO restrict_bind VALUES(?)", ((b,) for b in set(bindings)))
            where = " AND r.binding IN (SELECT id FROM restrict_bind)"
        order = [key for key in self.catalog.nodes if key in wanted]
        terms = {self.ids[k]: k for k in order}
        primary = [i for i, k in terms.items() if not self.catalog.inputs[k]]
        created = Counter()
        # Scan raw ports only. Derived rows may be appended during the scan.
        rows = db.execute("""SELECT r.binding,r.definition,r.value,r.unknown FROM reading r
            WHERE r.definition IN (SELECT value FROM json_each(?))""" + where + " ORDER BY r.binding",
                          (encode(primary),))
        for binding, group in groupby(rows, lambda row: row[0]):
            fields, missing, ready = {}, {}, set()
            for _, uid, value, reason in group:
                key = terms[uid]
                ready.add(key)
                name = self.catalog.nodes[key]["name"]
                if reason:
                    missing[name] = reason
                else:
                    fields[name] = json.loads(value)
            evaluation = self.catalog.bind(fields, unknown=missing)
            for key in order:
                parents = self.catalog.inputs[key]
                if not parents or not all(p in ready for p in parents):
                    continue
                ready.add(key)
                uid = self.ids[key]
                if db.execute("SELECT 1 FROM reading WHERE binding=? AND definition=?", (binding, uid)).fetchone():
                    continue
                result = evaluation.get(key)
                data = None if result.reason else encode(result.value)
                rid = db.execute("""INSERT INTO reading(binding,definition,value,unknown,elapsed_ns)
                    VALUES(?,?,?,?,?)""", (binding, uid, data, result.reason, result.elapsed_ns)).lastrowid
                db.execute("""INSERT INTO blocked SELECT DISTINCT ?,b.source FROM argument a
                    JOIN reading p ON p.definition=a.input AND p.binding=?
                    JOIN blocked b ON b.reading=p.id WHERE a.definition=?""", (rid, binding, uid))
                created[key] += 1
        return dict(created)

    def vectors(self, keys, *, purpose="recall", phase="final", bindings=None):
        """Return complete, visible, supported bindings with the requested projection."""
        keys = tuple(keys)
        require(keys and len(set(keys)) == len(keys) and set(keys) <= set(self.catalog.select(purpose, phase)),
                "invalid or invisible projection")
        allowed = None if bindings is None else set(bindings)
        terms = {self.ids[k]: k for k in keys}
        rows = self.db.execute("""SELECT r.binding,r.definition,r.value FROM reading r
            WHERE r.definition IN (SELECT value FROM json_each(?)) AND r.unknown IS NULL
            AND NOT EXISTS (SELECT 1 FROM blocked b WHERE b.reading=r.id)
            ORDER BY r.binding,r.definition""", (encode(list(terms)),))
        for binding, group in groupby(rows, lambda row: row[0]):
            if allowed is not None and binding not in allowed:
                continue
            values = {terms[k]: json.loads(v) for _, k, v in group}
            if len(values) == len(terms):
                yield binding, {k: values[k] for k in keys}

    def counts(self, key, run=None):
        result = Counter()
        for value, missing, lost, count in self.db.execute("""SELECT r.value,r.unknown,
                EXISTS(SELECT 1 FROM blocked w WHERE w.reading=r.id) AS lost, COUNT(*)
                FROM reading r JOIN binding b ON b.id=r.binding JOIN source s ON s.id=b.source
                WHERE r.definition=? AND (? IS NULL OR s.run=?) GROUP BY r.value,r.unknown,lost""",
                                                         (self.ids[key], run, run)):
            result["withdrawn" if lost else "unknown:"+missing if missing else value] += count
        return dict(result)

    def statistics(self):
        tables = ("definition", "argument", "run", "source", "binding", "basis", "ground", "reading",
                  "consumer", "origin", "witness", "application", "withdrawn", "blocked", "change")
        stats = {table: self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in tables}
        stats["evaluation_ns"], stats["material_bytes"], stats["unknown"] = self.db.execute(
            "SELECT COALESCE(SUM(elapsed_ns),0),COALESCE(SUM(LENGTH(CAST(value AS BLOB))),0),"
            "COUNT(*)-COUNT(value) FROM reading").fetchone()
        stats["requests"] = self.db.execute("SELECT COALESCE(SUM(uses),0) FROM consumer").fetchone()[0]
        return stats
