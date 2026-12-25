"""Read-only release checks and offline test discovery for the v2 knowledge base."""
import argparse
from contextlib import closing, contextmanager, redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest

from kb import DB, ROOT, config
from kb.canon import CANON_DB
from kb.morphology import normalize_text
from . import build_knowledge
from .migrate_v1_to_v2 import LEGACY_SHA, digest


PROFILES = {"prophetic", "ancient_lit", "sermon", "theology"}
GUIDES = ROOT / "sources" / "guides"
TESTS = Path(__file__).with_name("tests")
SCRATCH = Path(r"D:\AntigravityTemp\translation-kb-v2")
CREDENTIAL = re.compile(
    r"(?i)\b(?:authorization\s*:\s*(?:bearer|basic)\s+\S+|"
    r"(?:api[_-]?key|x-api-key|x-goog-api-key|access[_-]?token|client[_-]?secret)\s*[:=]\s*\S+|"
    r"gh[pousr]_[A-Za-z0-9]+|github_pat_[A-Za-z0-9_]+|AKIA[A-Z0-9]{16})"
)


class ValidationError(ValueError):
    """A diagnostic safe to include in a public report."""


def _require(ok, message):
    if not ok:
        raise ValidationError(message)


@contextmanager
def _open(path):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA temp_store=MEMORY")
        db.execute("BEGIN")
        _require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite 完整性检查失败")
        _require(db.execute("PRAGMA foreign_key_check").fetchone() is None, "存在外键错误")
        yield db


def check_legacy(path=DB):
    actual = digest(Path(path))
    _require(actual == LEGACY_SHA, "旧库 SHA-256 不符")
    with _open(path):
        return dict(sha256=actual, integrity="ok", foreign_key_errors=0)


def _check_fts(db):
    """Catch missing, extra, swapped or stale documents, even at unchanged counts."""
    tables = ("quotes_fts", "word_concordance_fts")
    indexed = db.execute("""SELECT count(*) FROM verses
        WHERE edition IN ('engwebp','engkjv') AND text<>''""").fetchone()[0]
    _require(indexed > 0, "英文经文为空")
    for name in tables:
        count = db.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
        _require(count == indexed, f"{name} 索引行数不符")
    db.create_function("normalize_text", 1, normalize_text, deterministic=True)
    bad = db.execute("""SELECT v.rowid FROM verses v
        LEFT JOIN quotes_fts q ON q.rowid=v.rowid
        LEFT JOIN word_concordance_fts w ON w.rowid=v.rowid
        WHERE v.edition IN ('engwebp','engkjv') AND v.text<>'' AND (
            q.edition IS NOT v.edition OR w.edition IS NOT v.edition OR q.text IS NOT v.text
            OR q.text_norm IS NOT w.text_norm OR w.text_norm IS NOT normalize_text(v.text))
        LIMIT 1""").fetchone()
    _require(bad is None, "FTS5 底本、节位或归一文本不一致")
    # The FTS5 integrity command is an INSERT. Run it only on a disposable copy.
    with closing(sqlite3.connect(":memory:")) as copy, copy:
        db.backup(copy)
        copy.execute("BEGIN IMMEDIATE")
        for name in tables:
            copy.execute(f"INSERT INTO {name}({name}) VALUES('integrity-check')")
    return indexed


def check_canon(path=CANON_DB):
    with _open(path) as db:
        books = dict(db.execute("SELECT edition,count(DISTINCT code) FROM books GROUP BY edition"))
        coverage = dict(db.execute("""SELECT edition,count(DISTINCT code) FROM verses
                                    WHERE text<>'' GROUP BY edition"""))
        for edition in ("cmn-cu89s", "engwebp"):
            _require(books.get(edition) == coverage.get(edition) == 66, f"{edition} 未覆盖 66 卷")
        names = db.execute("SELECT count(*) FROM proper_names_canon").fetchone()[0]
        links = db.execute("SELECT count(*) FROM tsk_crossrefs").fetchone()[0]
        _require(names >= 1000, "正典专名不足 1,000 条")
        _require(links > 60000, "TSK 串珠不足 60,001 行")
        return dict(integrity="ok", foreign_key_errors=0, books=books, proper_names=names,
                    crossrefs=links, fts_rows=_check_fts(db))


def check_knowledge(path=build_knowledge.TARGET):
    rows = build_knowledge.check(path)
    _require(rows["translation_memory"] == 0, "交付库含翻译记忆")
    return rows


def check_config(directory=config.CONFIG, guides=GUIDES):
    directory, guides = Path(directory), Path(guides)
    profiles = directory / "profiles"
    _require({p.stem for p in profiles.glob("*.toml")} == PROFILES, "体裁配置清单不符")
    expected = {"core-constitution.md", *(name.replace("_", "-") + "-addon.md" for name in PROFILES)}
    _require({p.name for p in guides.glob("*.md")} == expected, "指南清单不符")
    models_path = directory / "models.example.toml"
    routes_path = directory / "routing.example.toml"
    # Only versioned examples and guides. Never scan local production settings.
    paths = [models_path, routes_path, *sorted(profiles.glob("*.toml")), *sorted(guides.glob("*.md"))]
    for path in paths:
        text = path.read_text(encoding="utf-8-sig")
        _require(not config.SECRET.search(text) and not CREDENTIAL.search(text),
                 f"{path.name} 可能包含明文凭据")
        if path.suffix == ".md":
            title, _, body = text.partition("\n")
            _require(title.startswith("# ") and title[2:].strip() and body.strip() and "\x00" not in text,
                     f"{path.name} 需包含标题及正文")
    for name in sorted(PROFILES):
        p = config.load_profile(profiles / (name + ".toml"))
        _require(p["profile_id"] == name, "体裁文件与 profile_id 不一致")
    models = config.load_models(models_path)
    routing = config.load_routing(routes_path)
    _require(set(routing["routes"]) == PROFILES, "路由未覆盖全部体裁")
    return dict(profiles=sorted(PROFILES), models=len(models["models"]),
                routes=len(routing["routes"]), guides=len(expected))


def _suite_result(suite):
    result = unittest.TestResult()
    suite.run(result)
    cases = [case.id() for case, _ in result.failures + result.errors + result.skipped]
    return dict(ok=bool(result.testsRun and result.wasSuccessful() and not result.skipped
                        and not result.expectedFailures), ran=result.testsRun,
                failures=len(result.failures), errors=len(result.errors), skipped=len(result.skipped),
                expected_failures=len(result.expectedFailures), unexpected_successes=len(result.unexpectedSuccesses),
                failed_cases=cases + [t.id() for t, _ in result.expectedFailures]
                                   + [t.id() for t in result.unexpectedSuccesses])


@contextmanager
def _test_environment():
    """Isolate child workers and restore the caller's temporary directory on return."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SCRATCH, prefix="test_validate_v2_") as tmp:
        settings = dict(TEMP=tmp, TMP=tmp, TMPDIR=tmp, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
        settings.update(dict.fromkeys(("TRANSLATION_API_KEY", "TRANSLATION_USAGE_LOG", "TRANSLATION_THINKING",
                                      "TRANSLATION_CHAT_URL", "TRANSLATION_MODEL")))
        original = {key: os.environ.get(key) for key in settings}
        previous = tempfile.tempdir

        def apply(values):
            for key, value in values.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

        try:
            apply(settings)
            tempfile.tempdir = tmp
            yield
        finally:
            tempfile.tempdir = previous
            apply(original)


def check_tests():
    with _test_environment(), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        suite = unittest.TestLoader().discover(str(TESTS), pattern="test_*.py", top_level_dir=str(ROOT))
        return _suite_result(suite)


def run_checks():
    results = {}
    for name, check in (("legacy", check_legacy), ("canon", check_canon), ("knowledge", check_knowledge),
                        ("config", check_config), ("tests", check_tests)):
        try:
            results[name] = {"ok": True, **check()}
        except Exception as exc:
            # Library errors can contain source lines or credentials. Do not emit them.
            reason = str(exc) if isinstance(exc, ValidationError) else type(exc).__name__
            results[name] = dict(ok=False, error=reason)
    return dict(ok=all(r["ok"] for r in results.values()), checks=results)


def main():
    parser = argparse.ArgumentParser(description="校验 v2 三库、配置、指南并运行全量离线测试")
    parser.add_argument("--json", action="store_true", help="只输出结构化 JSON")
    args = parser.parse_args()
    report = run_checks()
    if args.json:
        print(json.dumps(report, ensure_ascii=True, sort_keys=True))
    else:
        for name, result in report["checks"].items():
            message = json.dumps(result, ensure_ascii=False, sort_keys=True)
            print(f"[{'通过' if result['ok'] else '失败'}] {name}  {message}")
        print("v2 总检通过" if report["ok"] else "v2 总检失败")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
