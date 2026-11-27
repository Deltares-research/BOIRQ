"""Class-based RAG pipeline over a Docling-parsed PDF, backed by FAISS + Azure OpenAI."""

import os
import pprint
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_community.vectorstores import FAISS
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate
from langchain_core.runnables import RunnableLambda, RunnablePassthrough
from langchain_openai import AzureOpenAIEmbeddings

sys.path.append(str(Path(__file__).resolve().parents[1]))
from agent.llm import create_llm  # noqa: E402

DEFAULT_PROMPT = PromptTemplate.from_template(
    "Context information is below.\n---------------------\n{context}\n---------------------\n"
    "Given the context information and not prior knowledge, answer the query.\n"
    "Query: {input}\nAnswer:\n",
)


class DoclingRAG:
    """Load a PDF with Docling, index it in FAISS, and answer questions with chapter-aware reranking."""

    def __init__(
        self,
        file_paths: list[str],
        faiss_save_path: str = "faiss_index_local",
        embed_model_id: str = "sentence-transformers/all-MiniLM-L6-v2",
        export_type: Any = None,  # defaults to ExportType.DOC_CHUNKS (docling is imported lazily)
        prompt: PromptTemplate = DEFAULT_PROMPT,
        top_k: int = 3,
    ):
        load_dotenv()
        # https://github.com/huggingface/transformers/issues/5486:
        os.environ["TOKENIZERS_PARALLELISM"] = "false"

        self.file_paths = file_paths
        self.faiss_save_path = faiss_save_path
        self.embed_model_id = embed_model_id
        self.export_type = export_type
        self.prompt = prompt
        self.top_k = top_k

        self.embedding = AzureOpenAIEmbeddings(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            azure_deployment=os.getenv("AZURE_OPENAI_EMBEDDING_DEPLOYMENT_NAME"),
            api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01"),
        )
        self._llm = None  # lazily created: retrieval-only usage doesn't need a chat model

        self.docs: list[Any] | None = None
        self.vectorstore: FAISS | None = None
        self.retriever: RunnableLambda | None = None
        self.rag_chain = None

    @property
    def llm(self):
        if self._llm is None:
            self._llm = create_llm()
        return self._llm

    def load_and_chunk(self) -> list[Any]:
        """Parse the PDF(s) with Docling and split into chunks (skips OCR: PDFs already have a text layer)."""
        # Heavy build-time dependencies: only needed when (re)building the index.
        from docling.chunking import HybridChunker
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
        from langchain_docling import DoclingLoader
        from langchain_docling.loader import ExportType
        from transformers import AutoTokenizer

        if self.export_type is None:
            self.export_type = ExportType.DOC_CHUNKS
        tokenizer = HuggingFaceTokenizer(
            tokenizer=AutoTokenizer.from_pretrained(self.embed_model_id)
        )
        pipeline_options = PdfPipelineOptions(do_ocr=False)
        converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options),
            }
        )
        loader = DoclingLoader(
            file_path=self.file_paths,
            converter=converter,
            export_type=self.export_type,
            chunker=HybridChunker(tokenizer=tokenizer),
        )
        self.docs = loader.load()
        return self.docs

    def build_index(self) -> FAISS:
        """Chunk the source PDF(s) (if not already done) and (re)build + persist the FAISS index."""
        if self.docs is None:
            self.load_and_chunk()
        self.vectorstore = FAISS.from_documents(documents=self.docs, embedding=self.embedding)
        self.vectorstore.save_local(self.faiss_save_path)
        self._build_retriever()
        return self.vectorstore

    def load_index(self) -> FAISS:
        """Load a previously persisted FAISS index instead of rebuilding it."""
        self.vectorstore = FAISS.load_local(
            self.faiss_save_path,
            embeddings=self.embedding,
            allow_dangerous_deserialization=True,
        )
        self._build_retriever()
        return self.vectorstore

    def _build_retriever(self) -> None:
        """Build the reranking retriever only; the rag_chain (needs an LLM) is built lazily on first use."""
        self.retriever = RunnableLambda(self._retrieve_with_chapter_rerank)

    def _ensure_rag_chain(self):
        if self.rag_chain is None:
            self.rag_chain = (
                {"context": self.retriever | self._format_docs, "input": RunnablePassthrough()}
                | self.prompt
                | self.llm
                | StrOutputParser()
            )
        return self.rag_chain

    @staticmethod
    def _format_docs(docs: list[Any]) -> str:
        return "\n\n".join(doc.page_content for doc in docs)

    @staticmethod
    def _chapter_number(headings: list[str] | None) -> int | None:
        """First heading's leading chapter number (e.g. "2.1 Foo" -> 2), or None if unnumbered."""
        if not headings:
            return None
        match = re.match(r"\s*(\d+)(?:\.\d+)*[\s.]", headings[0] + " ")
        return int(match.group(1)) if match else None

    @classmethod
    def _chapter_penalty(cls, doc, no_chapter_penalty: float = 0.15, chapter1_penalty: float = 0.08) -> float:
        """Downweight unnumbered chapters (preface/summary/etc.) and chapter 1 (introduction)."""
        chapter = cls._chapter_number(doc.metadata.get("dl_meta", {}).get("headings"))
        if chapter is None:
            return no_chapter_penalty
        if chapter == 1:
            return chapter1_penalty
        return 0.0

    def _retrieve_with_chapter_rerank(self, query: str, k: int | None = None, fetch_k: int = 25) -> list[Any]:
        """Over-fetch by similarity, rerank with the chapter penalty, then truncate to k."""
        k = k or self.top_k
        candidates = self.vectorstore.similarity_search_with_score(query, k=fetch_k)
        reranked = sorted(candidates, key=lambda pair: pair[1] + self._chapter_penalty(pair[0]))
        return [doc for doc, _ in reranked[:k]]

    def search(self, query: str, k: int | None = None) -> list[Any]:
        """Retrieve the chapter-reranked chunks for a query, without invoking any LLM."""
        return self._retrieve_with_chapter_rerank(query, k=k)

    @staticmethod
    def format_search_results(docs: list[Any]) -> str:
        """Render retrieved chunks as citable text: source, heading breadcrumb, then content."""
        blocks = []
        for doc in docs:
            source = Path(doc.metadata.get("source", "unknown")).name
            headings = doc.metadata.get("dl_meta", {}).get("headings") or []
            breadcrumb = " > ".join(headings)
            header = f"[{source}] {breadcrumb}".strip()
            blocks.append(f"{header}\n{doc.page_content}")
        return "\n\n---\n\n".join(blocks) if blocks else "No relevant chunks found."

    def ask(self, question: str) -> dict[str, Any]:
        """Retrieve context and answer a question through the RAG chain."""
        self._ensure_rag_chain()
        retrieved_docs = self.retriever.invoke(question)
        answer = self.rag_chain.invoke(question)
        return {"question": question, "answer": answer, "context": retrieved_docs}

    def run_benchmarks(self, benchmarks: dict[str, str]) -> list[dict[str, Any]]:
        """Ask each benchmark question, compare RAG vs. LLM-only, and judge the two with the LLM."""
        self._ensure_rag_chain()
        results = []
        for question, expected_answer in benchmarks.items():
            context = self.retriever.invoke(question)
            rag_result = self.rag_chain.invoke(question)
            llm_result = self.llm.invoke(f"Question: {question}")
            judge_prompt = (
                f"Compare the following two answers to the question: {question}\n"
                f"RAG Chain Result: {rag_result}\nLLM Result: {llm_result}\nWhich one is better?"
            )
            judge_result = self.llm.invoke(judge_prompt)
            results.append(
                {
                    "question": question,
                    "expected_answer": expected_answer,
                    "context": context,
                    "rag_result": rag_result,
                    "llm_result": getattr(llm_result, "content", llm_result),
                    "judge_result": getattr(judge_result, "content", judge_result),
                }
            )
        return results

    @staticmethod
    def save_benchmark_markdown(results: list[dict[str, Any]], output_path: str = "benchmark_results.md") -> Path:
        """Write benchmark results to a markdown file for easy review."""
        md_lines = [
            "# RAG Benchmark Results\n",
            f"_Generated: {datetime.now().isoformat(timespec='seconds')}_\n",
        ]
        for i, r in enumerate(results, start=1):
            md_lines.append(f"## {i}. {r['question']}\n")
            md_lines.append(f"**Expected answer:**\n\n{r['expected_answer']}\n")
            md_lines.append(f"**RAG chain answer:**\n\n{r['rag_result']}\n")
            md_lines.append(f"**LLM-only answer (no retrieval):**\n\n{r['llm_result']}\n")
            md_lines.append(f"**Judge verdict:**\n\n{r['judge_result']}\n")
            md_lines.append("<details><summary>Retrieved context</summary>\n")
            for j, doc in enumerate(r["context"], start=1):
                md_lines.append(f"\n*Chunk {j}:*\n\n```text\n{doc.page_content}\n```\n")
            md_lines.append("</details>\n")
            md_lines.append("---\n")

        path = Path(output_path)
        path.write_text("\n".join(md_lines), encoding="utf-8")
        return path

    def get_all_embeddings(self) -> tuple[Any, list[Any]]:
        """Reconstruct every vector from the FAISS index alongside its source Document."""
        ntotal = self.vectorstore.index.ntotal
        vectors = self.vectorstore.index.reconstruct_n(0, ntotal)
        docs = [
            self.vectorstore.docstore.search(self.vectorstore.index_to_docstore_id[i])
            for i in range(ntotal)
        ]
        return vectors, docs

    def plot_pca(self, output_path: str | None = "pca_scatter.png", show: bool = True):
        """Project all indexed chunk embeddings to 2D with PCA, colored by source document."""
        import matplotlib.cm as cm
        import matplotlib.pyplot as plt
        from sklearn.decomposition import PCA

        vectors, docs = self.get_all_embeddings()
        sources = [Path(doc.metadata.get("source", "unknown")).name for doc in docs]
        unique_sources = sorted(set(sources))
        color_map = {source: cm.tab10(i % 10) for i, source in enumerate(unique_sources)}

        coords = PCA(n_components=2).fit_transform(vectors)

        plt.figure(figsize=(10, 8))
        for source in unique_sources:
            idx = [i for i, s in enumerate(sources) if s == source]
            plt.scatter(
                coords[idx, 0], coords[idx, 1],
                label=source, color=color_map[source], alpha=0.6, s=15,
            )
        plt.xlabel("PC 1")
        plt.ylabel("PC 2")
        plt.title("PCA of chunk embeddings, colored by source document")
        plt.legend(loc="best", fontsize="small")
        plt.tight_layout()
        if output_path:
            plt.savefig(output_path)
        if show:
            plt.show()
        return coords, sources


if __name__ == "__main__":
    # find all files in the documents directory
    directory = "D:\\LLMs\\BOIRQ\\src\\rag\\documents"
    FILE_PATH = [str(p) for p in Path(directory).glob("*.pdf")]

    rag = DoclingRAG(file_paths=FILE_PATH, top_k=7)
    #rag.build_index()  # use rag.load_index() instead to reuse a previously saved index

    #result = rag.ask("What is Hydra-Ring?")
    #print(f"Question: {result['question']}\nAnswer:\n{result['answer']}\n")
    rag.load_index()  # load the previously saved index
    vectors, docs = rag.get_all_embeddings()
    # get the closest two embeddings between all of the vectors
    from sklearn.metrics.pairwise import cosine_similarity
    import numpy as np

    similarity_matrix = cosine_similarity(vectors)
    np.fill_diagonal(similarity_matrix, -np.inf)  # ignore self-similarity
    closest_pair_idx = np.unravel_index(np.argmax(similarity_matrix), similarity_matrix.shape)
    print(f"Closest pair of embeddings: {closest_pair_idx}, similarity: {similarity_matrix[closest_pair_idx]}")
    # give me their texts
    closest_texts = [docs[i] for i in closest_pair_idx]
    print(f"Texts of the closest pair of embeddings:\n{closest_texts[0]}\n{closest_texts[1]}")
    rag.plot_pca()

    questions_benchmarks = {
        "Wat is Numerieke tijdsintegratie?": (
            "Refers to a method of modelling the shape of a temporal discharge wave with "
            "stochastic peak value, by discretizing it into sections of width ∆t, and computing "
            "the failure probability for each section. The probability of not failing is then "
            "multiplied across all ∆t, and the failure probability is taken as one minus the product"
        ),
        "What are the main functions of Hydra-Ring?": (
            "The main functions of Hydra-Ring are the execution of a failure probability computation "
            "as a reliability analysis of a single element (e.g., a dike section, hydraulic structure, "
            "or dune) on a yearly basis; the combination of the results of this reliability analysis "
            "into a system-level assessment involving multiple elements and multiple failure mechanisms."
        ),
        "What are the key components of the FBC method, that are used for the hydra ring calculation?": (
            "The key components of the FBC method used for the Hydra-Ring calculation include the "
            "wind-direction, closing situation, and water level variations."
        ),
    }
    benchmark_results = rag.run_benchmarks(questions_benchmarks)
    output_path = rag.save_benchmark_markdown(benchmark_results)
    print(f"Wrote {len(benchmark_results)} results to {output_path.resolve()}")
