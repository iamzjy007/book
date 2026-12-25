"""Per-job budget ledger. Prices are integer microyuan per million tokens.

Reserve an upper bound (including framing and hidden output) before dispatch.
Leave uncertain requests reserved until billable usage is known. Never release a
hold merely because a process restarted or an HTTP response was lost.
"""
from collections.abc import Mapping
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import time
from uuid import uuid4


class BudgetExceededError(RuntimeError):
    """Reservation refused, or a verified bill exceeded the available budget."""


class ModelBlockedError(RuntimeError):
    """Provider/model combination is cooling down or permanently blocked."""


def _count(value: int) -> int:
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError("expected a non-negative SQLite integer")
    return value


def _charge(prompt, cached, completion, rates, written=0):
    normal_rate, cache_rate, output_rate, write_rate = rates
    if cached + written > prompt:
        raise ValueError("cache reads and writes must be disjoint parts of prompt tokens")
    numerator = ((prompt - cached - written) * normal_rate + cached * cache_rate
                 + written * write_rate + completion * output_rate)
    return _count((numerator + 999_999) // 1_000_000)


_VERSION = 2
_USAGE_COLUMNS = {"actual_cache_write_tokens": "INTEGER", "request_id": "TEXT",
                  "attempt_id": "TEXT", "batch_key": "TEXT"}


def _balances(db):
    return db.execute("""SELECT (SELECT count(*) FROM usage),count(*),sum(reserved_microyuan),
        sum(actual_microyuan),(SELECT remaining FROM ledger_budget WHERE id=1) FROM costs""").fetchone()


def _backup(path, db):
    # BEGIN IMMEDIATE already excludes other writers. Use a separate reader
    # for sqlite_backup (the writing connection would wait on its own lock).
    for table, required in {
        "usage": {"id", "provider", "model", "job_id", "stage", "est_tokens", "actual_prompt_tokens",
                  "actual_cached_tokens", "actual_completion_tokens", "status", "stamp"},
        "costs": {"usage_id", "reserved_microyuan", "actual_microyuan", "input_rate", "cached_rate", "output_rate"},
        "provider_blocks": {"provider", "model", "reason", "cooldown_until"},
    }.items():
        if not required <= {r[1] for r in db.execute(f"PRAGMA table_info({table})")}:
            raise ValueError("旧账本字段不完整，拒绝迁移")
    before = _balances(db)
    if before[0] != before[1] or db.execute("""SELECT 1 FROM usage LEFT JOIN costs ON usage.id=costs.usage_id
            WHERE usage_id IS NULL OR (status='reserved') != (actual_microyuan IS NULL) LIMIT 1""").fetchone():
        raise ValueError("旧账本票据与金额不一致，拒绝迁移")
    backup = path.with_name(f"{path.name}.pre-v{_VERSION}-{uuid4().hex}.bak")
    with backup.open("xb"):
        pass
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as source, \
            closing(sqlite3.connect(backup)) as copy:
        source.backup(copy)
        if copy.execute("PRAGMA quick_check").fetchone() != ("ok",) or _balances(copy) != before:
            raise ValueError("账本迁移备份校验失败")
    return before


def billing_summary(path, job_id, accepted_tickets):
    """Classify settled tickets by job acceptance, never by HTTP outcome."""
    accepted_ids = set(accepted_tickets) - {None}
    expected = accepted_tickets if isinstance(accepted_tickets, Mapping) else {}
    accepted = failed = pending = 0
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)) as db, db:
        db.execute("BEGIN")
        # Reading the summary of an old ledger must not trigger a migration.
        columns = {row[1] for row in db.execute("PRAGMA table_info(usage)")}
        identity = "request_id" if "request_id" in columns else "NULL"
        rows = db.execute(f"""SELECT id,status,reserved_microyuan,actual_microyuan,{identity}
                FROM usage LEFT JOIN costs ON usage.id=costs.usage_id WHERE job_id=?""", (job_id,))
        for ticket, status, held, cost, request_id in rows:
            if held is None or (status == "reserved") != (cost is None):
                raise ValueError("账本票据与金额不一致")
            if status == "reserved":
                pending += held
            elif ticket in accepted_ids:
                if ticket in expected and request_id is not None and expected[ticket] != request_id:
                    raise ValueError("账本与作业的 request_id 不一致")
                accepted_ids.remove(ticket)
                accepted += cost
            else:
                failed += cost
    if accepted_ids:
        raise ValueError("指定账本缺少已验收票据，请核对账本")
    return dict(accepted_cost_microyuan=accepted, failed_settled_cost_microyuan=failed,
                pending_reserved_microyuan=pending, total_ledger_settled_microyuan=accepted + failed)


class Ledger:
    """One cap per SQLite file, shared across providers, jobs and processes."""

    def __init__(self, path: Path, cap_microyuan: int):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        cap = _count(cap_microyuan)
        with self._write() as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables and not {"ledger_budget", "usage", "costs", "provider_blocks"} <= tables:
                raise ValueError("refusing to use a non-ledger database")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version > _VERSION:
                raise ValueError("unsupported ledger version")
            before = None
            if tables:
                if db.execute("SELECT cap FROM ledger_budget WHERE id=1").fetchone() != (cap,):
                    raise ValueError("cap does not match existing ledger")
                if version < _VERSION or "cache_write_rate" not in {
                        row[1] for row in db.execute("PRAGMA table_info(costs)")}:
                    before = _backup(self.path, db)
            db.execute("""CREATE TABLE IF NOT EXISTS ledger_budget(
                id INTEGER PRIMARY KEY CHECK(id=1), cap INTEGER NOT NULL, remaining INTEGER NOT NULL)""")
            db.execute("INSERT OR IGNORE INTO ledger_budget VALUES(1,?,?)", (cap, cap))
            if db.execute("SELECT cap FROM ledger_budget").fetchone()[0] != cap:
                raise ValueError("cap does not match existing ledger")
            db.execute("""CREATE TABLE IF NOT EXISTS usage(
                id INTEGER PRIMARY KEY, provider TEXT NOT NULL, model TEXT NOT NULL,
                job_id TEXT NOT NULL, stage TEXT NOT NULL, est_tokens INTEGER NOT NULL,
                actual_prompt_tokens INTEGER, actual_cached_tokens INTEGER, actual_completion_tokens INTEGER,
                status TEXT NOT NULL, stamp TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            db.execute("""CREATE TABLE IF NOT EXISTS costs(
                usage_id INTEGER PRIMARY KEY REFERENCES usage(id),
                reserved_microyuan INTEGER NOT NULL, actual_microyuan INTEGER,
                input_rate INTEGER NOT NULL, cached_rate INTEGER NOT NULL, output_rate INTEGER NOT NULL,
                cache_write_rate INTEGER)""")
            if "cache_write_rate" not in {row[1] for row in db.execute("PRAGMA table_info(costs)")}:
                db.execute("ALTER TABLE costs ADD COLUMN cache_write_rate INTEGER")
            db.execute("""CREATE TABLE IF NOT EXISTS provider_blocks(
                provider TEXT, model TEXT, reason TEXT NOT NULL, cooldown_until REAL,
                PRIMARY KEY(provider,model))""")
            columns = {row[1] for row in db.execute("PRAGMA table_info(usage)")}
            for name, kind in _USAGE_COLUMNS.items():
                if name not in columns:
                    if tables and before is None:
                        raise ValueError("账本版本与字段不一致")
                    db.execute(f"ALTER TABLE usage ADD COLUMN {name} {kind}")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS pending_batch
                ON usage(job_id, stage, batch_key) WHERE status='reserved' AND batch_key IS NOT NULL""")
            db.execute("CREATE INDEX IF NOT EXISTS job_usage ON usage(job_id,stage,status)")
            if before is not None and _balances(db) != before:
                raise ValueError("迁移前后账本不一致")
            if version != _VERSION:
                db.execute(f"PRAGMA user_version={_VERSION}")

    @contextmanager
    def _write(self):
        with closing(sqlite3.connect(self.path, timeout=30)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _blocked(db, provider, model):
        return db.execute("""SELECT 1 FROM provider_blocks WHERE provider=? AND model=?
            AND (cooldown_until IS NULL OR cooldown_until>?)""", (provider, model, time.time())).fetchone() is not None

    def is_blocked(self, provider: str, model: str) -> bool:
        with closing(sqlite3.connect(self.path)) as db:
            return self._blocked(db, provider, model)

    def remaining_budget_microyuan(self) -> int:
        with closing(sqlite3.connect(self.path)) as db:
            return max(0, db.execute("SELECT remaining FROM ledger_budget").fetchone()[0])

    def reserve(self, provider: str, model: str, job_id: str, stage: str,
                est_input_tokens: int, est_output_tokens: int, rates: Mapping[str, int], *,
                request_id=None, attempt_id=None, batch_key=None) -> int:
        if not all(isinstance(x, str) and x.strip() for x in (provider, model, job_id, stage)):
            raise ValueError("provider, model, job_id and stage are required")
        total = _count(_count(est_input_tokens) + _count(est_output_tokens))
        for value in (request_id, attempt_id, batch_key):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError("invalid reservation identifier")
        if not total:
            raise ValueError("empty token estimate")
        try:
            normal = _count(rates["input_microyuan_per_1m"])
            cache = _count(rates.get("cached_input_microyuan_per_1m", normal))
            write = _count(rates.get("cache_write_input_microyuan_per_1m", normal))
            output = _count(rates["output_microyuan_per_1m"])
        except KeyError as exc:
            raise ValueError("missing verified token rates") from exc
        # Never assume a cache hit. Even an unusual cache surcharge is covered.
        held = _charge(est_input_tokens, 0, est_output_tokens, (max(normal, cache, write), cache, output, write))
        with self._write() as db:
            if self._blocked(db, provider, model):
                raise ModelBlockedError("model blocked or cooling down")
            # A legacy ticket has no batch identity. Resolve it explicitly
            # before sending any more requests for that job and stage.
            if db.execute("""SELECT 1 FROM usage WHERE job_id=? AND stage=? AND status='reserved'
                       AND (batch_key IS NULL OR ? IS NULL OR batch_key=? OR request_id=?) LIMIT 1""",
                          (job_id, stage, batch_key, batch_key, request_id)).fetchone():
                raise ValueError("同批存在未决 reserved 票据，请先人工对账")
            if not db.execute("UPDATE ledger_budget SET remaining=remaining-? WHERE remaining>=?",
                              (held, held)).rowcount:
                raise BudgetExceededError("reservation would exceed the cap")
            ticket = db.execute("""INSERT INTO usage(provider,model,job_id,stage,est_tokens,status,
                request_id,attempt_id,batch_key) VALUES(?,?,?,?,?,'reserved',?,?,?)""",
                (provider, model, job_id, stage, total, request_id, attempt_id, batch_key)).lastrowid
            db.execute("""INSERT INTO costs(usage_id,reserved_microyuan,input_rate,cached_rate,
                          output_rate,cache_write_rate) VALUES(?,?,?,?,?,?)""",
                       (ticket, held, normal, cache, output, write))
            return ticket

    def settle(self, ticket_id: int, status: str, prompt_tokens: int, cached_tokens: int,
               completion_tokens: int, block: bool = False, cooldown_sec: int = 0,
               cache_write_tokens: int = 0) -> None:
        """Record a confirmed bill once. A NULL cooldown denotes a permanent block."""
        _count(ticket_id)
        _count(cooldown_sec)
        _count(cache_write_tokens)
        counts = tuple(map(_count, (prompt_tokens, cached_tokens, completion_tokens)))
        if type(block) is not bool or not isinstance(status, str) or status.strip().lower() in ("", "reserved"):
            raise ValueError("invalid settlement")
        if not cooldown_sec and status.strip().lower() in {"429", "http_429", "throttled"}:
            cooldown_sec = 60
        with self._write() as db:
            row = db.execute("""SELECT provider,model,reserved_microyuan,input_rate,cached_rate,output_rate,
                coalesce(cache_write_rate,input_rate)
                FROM usage JOIN costs ON usage.id=costs.usage_id
                WHERE id=? AND status='reserved'""", (ticket_id,)).fetchone()
            if row is None:
                raise ValueError("unknown or already settled ticket")
            provider, model, held, *rates = row
            actual = _charge(*counts, rates, cache_write_tokens)
            db.execute("""UPDATE usage SET status=?,actual_prompt_tokens=?,actual_cached_tokens=?,
                actual_completion_tokens=?,actual_cache_write_tokens=? WHERE id=?""",
                (status, *counts, cache_write_tokens, ticket_id))
            db.execute("UPDATE costs SET actual_microyuan=? WHERE usage_id=?", (actual, ticket_id))
            db.execute("UPDATE ledger_budget SET remaining=remaining+?", (held - actual,))
            over_cap = db.execute("SELECT remaining<0 FROM ledger_budget").fetchone()[0]
            # A late 429 on another ticket must never shorten or lift a block.
            if block or cooldown_sec or actual > held:
                until = None if block or actual > held else time.time() + cooldown_sec
                db.execute("""INSERT INTO provider_blocks VALUES(?,?,?,?)
                    ON CONFLICT(provider,model) DO UPDATE SET
                        reason=excluded.reason, cooldown_until=excluded.cooldown_until
                    WHERE excluded.cooldown_until IS NULL OR excluded.cooldown_until>cooldown_until""",
                           (provider, model, status, until))
        # The cost is already incurred. Commit the evidence and stop callers.
        if over_cap:
            raise BudgetExceededError("actual usage exhausted the cap; settlement recorded")
