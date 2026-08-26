import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.prompts import PromptTemplate
from langchain_docling.loader import ExportType


def _get_env_from_colab_or_os(key):
    try:
        from google.colab import userdata

        try:
            return userdata.get(key)
        except userdata.SecretNotFoundError:
            pass
    except ImportError:
        pass
    return os.getenv(key)


load_dotenv()

# https://github.com/huggingface/transformers/issues/5486:
os.environ["TOKENIZERS_PARALLELISM"] = "false"

HF_TOKEN = _get_env_from_colab_or_os("HF_TOKEN")
DOCUMENTS_DIR = Path("src/rag/documents")
EMBED_MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
GEN_MODEL_ID = "mistralai/Mixtral-8x7B-Instruct-v0.1"
EXPORT_TYPE = ExportType.DOC_CHUNKS
QUESTION = "Which are the main AI models in Docling?"
PROMPT = PromptTemplate.from_template(
    "Context information is below.\n---------------------\n{context}\n---------------------\nGiven the context information and not prior knowledge, answer the query.\nQuery: {input}\nAnswer:\n",
)
TOP_K = 3
FAISS_PATH = "docling.index"

from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
from langchain_docling import DoclingLoader
from transformers import AutoTokenizer

from docling.chunking import HybridChunker

pdf_files = sorted(DOCUMENTS_DIR.glob("*.pdf"))
if not pdf_files:
    raise FileNotFoundError(f"No PDF files found in {DOCUMENTS_DIR}")

print(f"Found {len(pdf_files)} PDF files in {DOCUMENTS_DIR}")

tokenizer = HuggingFaceTokenizer(
    tokenizer=AutoTokenizer.from_pretrained(EMBED_MODEL_ID)
)

all_splits = []
for pdf_file in pdf_files:
    print(f"Processing: {pdf_file.name}")
    loader = DoclingLoader(
        file_path=[str(pdf_file)],
        export_type=EXPORT_TYPE,
        chunker=HybridChunker(tokenizer=tokenizer),
    )
    docs = loader.load()

    if EXPORT_TYPE == ExportType.DOC_CHUNKS:
        splits = docs
    elif EXPORT_TYPE == ExportType.MARKDOWN:
        from langchain_text_splitters import MarkdownHeaderTextSplitter

        splitter = MarkdownHeaderTextSplitter(
            headers_to_split_on=[
                ("#", "Header_1"),
                ("##", "Header_2"),
                ("###", "Header_3"),
            ],
        )
        splits = [split for doc in docs for split in splitter.split_text(doc.page_content)]
    else:
        raise ValueError(f"Unexpected export type: {EXPORT_TYPE}")

    all_splits.extend(splits)
    print(f"Loaded {len(splits)} chunks from {pdf_file.name}")

if not all_splits:
    raise ValueError("No chunks were created from the supplied documents.")

for d in all_splits[:3]:
    print(f"- {d.page_content=}")
print("...")


from langchain_huggingface.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

embedding = HuggingFaceEmbeddings(model_name=EMBED_MODEL_ID)

vectorstore = FAISS.from_documents(
    documents=all_splits,
    embedding=embedding,
)
vectorstore.save_local(str(FAISS_PATH))
print(f"Saved FAISS index to: {FAISS_PATH}")