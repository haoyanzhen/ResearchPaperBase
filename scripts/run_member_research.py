"""Run only the research queue in a dedicated Linux member installation."""

import argparse
import os
import signal
from contextlib import nullcontext
from pathlib import Path
from threading import Event

import sqlalchemy as sa
from alembic.config import Config
from alembic.script import ScriptDirectory
from rpb.adapters.auth import AccountStore
from rpb.adapters.local_embeddings import LocalEmbeddings
from rpb.adapters.research import ResearchStore
from rpb.adapters.research_provider import ResearchProvider
from rpb.adapters.research_worker import ResearchWorker
from rpb.adapters.search_terms import TermStore

REPO = Path(__file__).resolve().parents[1]


def connect(root, database):
    private = root / "private"
    if private.is_symlink() or private.stat().st_mode & 0o077:
        raise ValueError("Private directory must belong to this installation")
    config = private / "db.env"
    key = private / "llm-demo.key"
    files = root / "knowledge-files"
    if not files.is_dir() or files.is_symlink():
        raise ValueError("Missing knowledge store")
    for path in (config, key):
        if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
            raise ValueError("Private member configuration required")
    encryption_key = key.read_bytes()
    if not encryption_key:
        raise ValueError("Missing member encryption key")
    name, _, raw = config.read_text().strip().partition("=")
    url = sa.make_url(raw)
    host = url.query.get("host")
    if not (
        name == "RPB_DATABASE_URL"
        and database.startswith("rpb_test_")
        and url.drivername == "postgresql+psycopg"
        and url.database == url.username == database
        and url.host is None
        and set(url.query) <= {"host", "port"}
        and isinstance(host, str)
        and Path(host).is_absolute()
        and "," not in host
        and Path(host).is_dir()
        and not Path(host).is_symlink()
        and not Path(host).stat().st_mode & 0o077
    ):
        raise ValueError("Expected dedicated member socket")
    engine = sa.create_engine(url, hide_parameters=True, pool_pre_ping=True)
    try:
        head = ScriptDirectory.from_config(
            Config(str(REPO / "backend/alembic.ini"))
        ).get_current_head()
        with engine.connect() as conn:
            identity = conn.execute(
                sa.text("""
                SELECT current_database(),current_user,current_setting('rpb.test_run_id',true),
                       rolsuper OR rolcreatedb OR rolcreaterole,
                       (SELECT version_num FROM alembic_version),
                       inet_server_addr() IS NULL,
                       EXISTS(SELECT FROM pg_extension WHERE extname='vector')
                FROM pg_roles WHERE rolname=current_user
            """)
            ).one()
            if not head or tuple(identity) != (
                database,
                database,
                database,
                False,
                head,
                True,
                True,
            ):
                raise ValueError("Database identity, migration or extension mismatch")
        return ResearchStore(TermStore(AccountStore(engine), encryption_key))
    except BaseException:
        engine.dispose()
        raise


def embedding(permit):
    model = Path(os.environ["RPB_EMBEDDING_MODEL_DIR"])
    python = Path(os.environ["RPB_EMBEDDING_PYTHON"])
    if not model.is_absolute() or not model.is_dir() or not python.is_absolute():
        raise ValueError("Explicit offline runtime required")
    return LocalEmbeddings(
        [str(python), str(REPO / "embedding-runtime/worker.py")],
        {
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "RPB_EMBEDDING_MODEL_DIR": str(model),
            "RPB_EMBEDDING_WEIGHTS_SHA256": (
                "a18a44fad1d0b46ded15928144138cff1135d5cc8233bdd90be5f18822de09a7"
            ),
        },
        permit,
    )


def member_provider():
    if os.environ.get("RPB_MEMBER_QWEN") == "1":
        from rpb.adapters.research_local import LocalHTTP, MemberResearchProvider

        return MemberResearchProvider(LocalHTTP(linux_member=True))
    return ResearchProvider()


def run(root, database, mode, stopped):
    store = connect(root, database)
    try:
        # Validate the pinned offline model before claiming even one queued turn.
        with embedding(nullcontext):
            pass
        worker = ResearchWorker(
            store, root / "knowledge-files", embedding, member_provider()
        )
        if mode == "check":
            print(
                "Research database and embedding ready. No model request or queue claim."
            )
            return
        while not stopped.is_set():
            worked = worker.run_once()
            if mode == "once":
                print(
                    "Research queue item handled."
                    if worked
                    else "Research queue empty."
                )
                return
            if not worked:
                stopped.wait(1)
    finally:
        store.account.engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--mode", choices=("check", "once", "serve"), default="check")
    args = parser.parse_args()
    stopped = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopped.set())
    try:
        run(args.root.resolve(strict=True), args.database, args.mode, stopped)
    except Exception as error:  # noqa: BLE001 - redact database and model details at CLI boundary
        raise SystemExit(
            f"Research worker stopped ({type(error).__name__}). "
            "Check member files, database and offline E5 runtime."
        ) from None


if __name__ == "__main__":
    main()
