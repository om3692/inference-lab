import logging
from pathlib import Path
from typing import Dict, List, Tuple
import chromadb
from llama_index.core import Settings as LlamaSettings
from llama_index.core import SimpleDirectoryReader, StorageContext, VectorStoreIndex
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.vector_stores.chroma import ChromaVectorStore
from backend.config import settings

logger = logging.getLogger("omnicontext.rag")
COLLECTION_NAME = "omnicontext_policies"


class RAGEngine:
    def __init__(self) -> None:
        self._index: VectorStoreIndex | None = None
        self._embed_model: HuggingFaceEmbedding | None = None
        self._client: chromadb.PersistentClient | None = None

    def _ensure_initialized(self) -> None:
        settings.pdf_dir.mkdir(parents=True, exist_ok=True)
        settings.chroma_dir.mkdir(parents=True, exist_ok=True)

        if self._embed_model is None:
            logger.info("Loading local HuggingFace embedding model: %s", settings.embedding_model)
            self._embed_model = HuggingFaceEmbedding(model_name=settings.embedding_model)
            LlamaSettings.embed_model = self._embed_model
            LlamaSettings.llm = None  # Prevents LlamaIndex from expecting OPENAI_API_KEY

        if self._client is None:
            self._client = chromadb.PersistentClient(path=str(settings.chroma_dir))

    def list_pdfs(self) -> List[str]:
        if not settings.pdf_dir.exists():
            return []
        return sorted(p.name for p in settings.pdf_dir.glob("*.pdf"))

    def rebuild_index(self) -> int:
        """Clears and rebuilds the ChromaDB collection from all PDFs in data/pdfs."""
        self._ensure_initialized()
        assert self._client is not None

        try:
            self._client.delete_collection(COLLECTION_NAME)
        except Exception:
            pass

        pdf_files = self.list_pdfs()
        if not pdf_files:
            self._index = None
            logger.info("No PDFs found in %s; vector index cleared.", settings.pdf_dir)
            return 0

        collection = self._client.get_or_create_collection(COLLECTION_NAME)
        vector_store = ChromaVectorStore(chroma_collection=collection)
        storage_context = StorageContext.from_defaults(vector_store=vector_store)

        documents = SimpleDirectoryReader(
            input_dir=str(settings.pdf_dir),
            required_exts=[".pdf"],
        ).load_data()

        if not documents:
            self._index = None
            return 0

        self._index = VectorStoreIndex.from_documents(
            documents,
            storage_context=storage_context,
            show_progress=False,
        )
        logger.info("Indexed %d document chunks from %d PDFs.", len(documents), len(pdf_files))
        return len(documents)

    def _get_or_load_index(self) -> VectorStoreIndex | None:
        self._ensure_initialized()
        assert self._client is not None

        if self._index is not None:
            return self._index

        if not self.list_pdfs():
            return None

        collection = self._client.get_or_create_collection(COLLECTION_NAME)
        if collection.count() == 0:
            self.rebuild_index()
            return self._index

        vector_store = ChromaVectorStore(chroma_collection=collection)
        self._index = VectorStoreIndex.from_vector_store(vector_store)
        return self._index

    def retrieve(self, query: str, top_k: int | None = None) -> Tuple[str, List[Dict]]:
        """Returns formatted context text and structured citations for UI display."""
        index = self._get_or_load_index()
        if index is None:
            return ("No policy PDFs are currently loaded in the workspace.", [])

        retriever = index.as_retriever(similarity_top_k=top_k or settings.rag_top_k)
        nodes = retriever.retrieve(query)

        if not nodes:
            return ("No relevant policy sections matched the query.", [])

        context_blocks: List[str] = []
        citations: List[Dict] = []

        for idx, node_with_score in enumerate(nodes, start=1):
            node = node_with_score.node
            meta = node.metadata or {}
            source = Path(meta.get("file_name", "Unknown Document")).name
            page = str(meta.get("page_label", "1"))
            score = round(float(node_with_score.score or 0.0), 3)
            snippet = node.get_content().strip()

            context_blocks.append(f"[Source {idx}: {source} | Page {page}]\n{snippet}")
            citations.append(
                {
                    "source": source,
                    "page": page,
                    "score": score,
                    "snippet": snippet[:450] + ("..." if len(snippet) > 450 else ""),
                }
            )

        return ("\n\n".join(context_blocks), citations)


rag_engine = RAGEngine()
