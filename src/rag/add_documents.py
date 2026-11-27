"""Add (page ranges of) PDFs to an existing FAISS index without rebuilding it.

Example:
    python src/rag/add_documents.py --index faiss_index_local \
        "gebruikershandleiding-hydra-nl-2-9-2.pdf:145-" "statistiek_en_modelonzekerheden.pdf"
"""

import argparse
import shutil
import sys
from pathlib import Path

from pypdf import PdfReader, PdfWriter

sys.path.append(str(Path(__file__).resolve().parent))
from rag_docling import DoclingRAG  # noqa: E402

DOCUMENTS_DIR = Path(__file__).resolve().parent / "documents"


def slice_pdf(spec: str) -> Path:
    """Copy 'path[:start-end]' into the documents folder (1-based, inclusive, end optional)."""
    path_str, _, pages = spec.rpartition(":") if ":" in spec[3:] else (spec, "", "")
    src = Path(path_str)
    DOCUMENTS_DIR.mkdir(exist_ok=True)
    if not pages:
        dest = DOCUMENTS_DIR / src.name
        if src.resolve() != dest.resolve():
            shutil.copy2(src, dest)
        return dest

    reader = PdfReader(src)
    start_s, _, end_s = pages.partition("-")
    start = int(start_s)
    end = int(end_s) if end_s else len(reader.pages)
    writer = PdfWriter()
    for i in range(start - 1, min(end, len(reader.pages))):
        writer.add_page(reader.pages[i])
    dest = DOCUMENTS_DIR / f"{src.stem}_p{start}-{end}.pdf"
    with open(dest, "wb") as fh:
        writer.write(fh)
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("pdfs", nargs="+", help="PDF path, optionally suffixed with :START-END (1-based)")
    parser.add_argument("--index", default="faiss_index_local", help="FAISS index directory to extend")
    args = parser.parse_args()

    files = [str(slice_pdf(spec)) for spec in args.pdfs]
    rag = DoclingRAG(file_paths=files, faiss_save_path=args.index)
    rag.load_index()
    chunks = rag.load_and_chunk()
    rag.vectorstore.add_documents(chunks)
    rag.vectorstore.save_local(args.index)
    print(f"Added {len(chunks)} chunks from {len(files)} file(s) to {args.index}")


if __name__ == "__main__":
    main()
