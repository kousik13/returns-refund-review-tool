"""Load and chunk policy documents while preserving clause & scope metadata."""

from __future__ import annotations

import re
from pathlib import Path
from langchain_community.document_loaders import TextLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config.settings import get_settings

CLAUSE_PATTERN = re.compile(r"\[([A-Z0-9-]+CLAUSE-\d+)\]")


def _parse_policy_header(raw_text: str, filename: str) -> tuple[dict[str, str | None], str]:
    """Extract metadata lines at top of policy document and return (metadata, body)."""
    lines = raw_text.splitlines()
    meta: dict[str, str | None] = {
        "policy_id": "",
        "policy_version": "",
        "effective_from": "",
        "effective_until": None,
        "region": "",
        "purchase_channel": "",
        "source_document": filename,
    }
    body_start = 0
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            body_start = idx + 1
            break
        if ":" in stripped and not stripped.startswith("#"):
            key, value = stripped.split(":", 1)
            k = key.strip()
            v = value.strip()
            if k in meta:
                meta[k] = v if v else None
        else:
            body_start = idx
            break
    body = "\n".join(lines[body_start:]).strip()
    return meta, body


def load_policy_documents(policies_dir: Path | str | None = None) -> list[Document]:
    """Load policy Markdown/TXT files using LangChain TextLoader and split into clause chunks."""
    settings = get_settings()
    folder = Path(policies_dir) if policies_dir else settings.policies_dir
    if not folder.exists():
        raise FileNotFoundError(f"Policies directory does not exist: {folder}")

    policy_files = sorted(
        [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in {".md", ".txt"}]
    )
    if not policy_files:
        raise FileNotFoundError(f"No policy documents found in: {folder}")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n## ", "\n\n", "\n", " ", ""],
    )

    all_chunks: list[Document] = []
    for file_path in policy_files:
        loader = TextLoader(str(file_path), encoding="utf-8")
        raw_docs = loader.load()
        raw_text = raw_docs[0].page_content if raw_docs else ""
        base_meta, body_text = _parse_policy_header(raw_text, file_path.name)

        # Split into individual clause blocks first so each clause keeps its exact clause_id,
        # then run RecursiveCharacterTextSplitter for size control.
        clause_sections = [
            sec.strip()
            for sec in re.split(r"(?=^## \[)", body_text, flags=re.MULTILINE)
            if sec.strip() and CLAUSE_PATTERN.search(sec)
        ]
        if not clause_sections:
            clause_sections = [body_text]

        split_docs = splitter.create_documents(
            clause_sections,
            metadatas=[dict(base_meta) for _ in clause_sections],
        )
        for idx, doc in enumerate(split_docs, start=1):
            match = CLAUSE_PATTERN.search(doc.page_content)
            clause_id = match.group(1) if match else f"{base_meta['policy_id']}-CHUNK-{idx:02d}"
            doc.metadata = {
                **base_meta,
                "clause_id": clause_id,
                "source_document": file_path.name,
            }
            all_chunks.append(doc)

    return all_chunks
