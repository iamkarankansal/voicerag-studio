from dataclasses import dataclass, field

from langchain_text_splitters import RecursiveCharacterTextSplitter

from ..config import get_settings


@dataclass
class Document:
    """One logical unit of extracted text (a web page, a PDF page, a whole docx...)."""

    text: str
    title: str = ""
    url: str | None = None
    page: int | None = None


@dataclass
class Chunk:
    text: str
    index: int
    meta: dict = field(default_factory=dict)


def chunk_documents(docs: list[Document]) -> list[Chunk]:
    s = get_settings()
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=s.chunk_size,
        chunk_overlap=s.chunk_overlap,
        separators=["\n\n", "\n", ". ", "? ", "! ", " ", ""],
    )
    chunks: list[Chunk] = []
    for doc in docs:
        text = doc.text.strip()
        if not text:
            continue
        for piece in splitter.split_text(text):
            piece = piece.strip()
            if len(piece) < 20:
                continue
            chunks.append(
                Chunk(
                    text=piece,
                    index=len(chunks),
                    meta={"title": doc.title, "url": doc.url, "page": doc.page},
                )
            )
    return chunks
