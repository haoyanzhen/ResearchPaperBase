"""Member trial companion for selected local model, publication and review tasks."""

import signal
from pathlib import Path
from threading import Event

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.adapters.llm_worker import LLMWorker
from rpb.adapters.paper_analysis_provider import AnalysisProvider
from rpb.adapters.paper_analysis_worker import AnalysisWorker
from rpb.adapters.paper_processing import ProcessingWorker
from rpb.adapters.paper_retrieval import PaperRetrieval
from rpb.adapters.paper_scoring_worker import ScoreProvider, ScoreWorker
from rpb.adapters.pdf_cleanup_provider import CleanupProvider
from rpb.adapters.pdf_cleanup_worker import CleanupWorker
from rpb.adapters.pdf_processing import PDFProvider
from rpb.adapters.review import ReviewStore
from rpb.adapters.review_worker import ReviewWorker
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.runs import RunStore
from rpb.adapters.search_term_worker import TermProvider, TermWorker
from rpb.adapters.txt_supplements import prepare_one
from run_member_research import connect, embedding, member_provider


def main():
    root = Path.home() / ".local/share/rpb-member-1212"
    files = root / "knowledge-files"
    stopped = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stopped.set())
    store = connect(root, "rpb_test_linux_member_1212")
    engine = store.account.engine
    try:
        runs = RunStore(store.terms)
        model = member_provider()
        tasks = (
            LLMWorker(store.terms.llm, model.http),
            TermWorker(store.terms, TermProvider(model.http)),
            RunWorker(runs, PaperRetrieval()),
            ScoreWorker(runs, ScoreProvider(model.http)),
            ProcessingWorker(runs, PDFProvider()),
            CleanupWorker(runs, PDFProvider(), CleanupProvider(model.http)),
            AnalysisWorker(runs, AnalysisProvider(model.http)),
            FirstPublicationWorker(runs, files, embedding, GraphExtractionProvider(model.http)),
            ReviewWorker(ReviewStore(store.terms), files, embedding, model),
        )
        while not stopped.is_set():
            worked = prepare_one(engine)
            for worker in tasks:
                if stopped.is_set():
                    break
                worked = worker.run_once() or worked
            if not worked:
                stopped.wait(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
