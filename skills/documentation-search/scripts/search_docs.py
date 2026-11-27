"""Retrieve documentation chunks from the Hydra FAISS index (no LLM call)."""

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src" / "rag"))

DEFAULT_INDEX = ROOT / "src" / "rag" / "faiss_index_local"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("-k", type=int, default=5, help="number of chunks to return")
    parser.add_argument("--index", default=os.getenv("BOIRQ_RAG_INDEX_PATH", str(DEFAULT_INDEX)))
    args = parser.parse_args()

    from rag_docling import DoclingRAG

    rag = DoclingRAG(file_paths=[], faiss_save_path=args.index, top_k=args.k)
    rag.load_index()
    text = rag.format_search_results(rag.search(args.query, k=args.k))
    sys.stdout.buffer.write((text + "\n").encode("utf-8", errors="replace"))


if __name__ == "__main__":
    main()
