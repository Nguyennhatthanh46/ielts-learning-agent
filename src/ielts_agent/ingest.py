"""Extract, review, embed and verify the local Academic Writing rubric."""

import argparse
import math
import sys
from pathlib import Path
from urllib.request import urlopen

from google import genai
from google.genai import types

from .config import COLLECTION_NAME, CRITERIA_URL, DESCRIPTORS_URL, Settings
from .retrieval import RubricError, collection_contract, open_client, retrieve_descriptors
from .rubric import RubricBundle, extract_rubric, read_bundle


def embed_descriptors(bundle: RubricBundle, settings: Settings) -> list[list[float]]:
    if not settings.api_key:
        raise ValueError("GEMINI_API_KEY is required to create real rubric embeddings.")
    vectors = []
    # Embedding 2 aggregates a list of strings; one call per chunk preserves identity.
    with genai.Client(
        api_key=settings.api_key,
        http_options=types.HttpOptions(timeout=60000, retry_options=types.HttpRetryOptions(attempts=1)),
    ) as client:
        for position, chunk in enumerate(bundle.descriptors, start=1):
            title = f"IELTS Academic Writing {chunk.test_part} {chunk.criterion} band {chunk.band}"
            config = {"output_dimensionality": settings.embedding_dimensions}
            content = f"title: {title} | text: {chunk.text}"
            response = client.models.embed_content(
                model=settings.embedding_model, contents=content,
                config=types.EmbedContentConfig(**config),
            )
            if not response.embeddings or len(response.embeddings) != 1:
                raise RubricError("The provider must return exactly one embedding per descriptor.")
            values = response.embeddings[0].values
            if values is None or len(values) != settings.embedding_dimensions:
                raise RubricError("The provider returned an unexpected embedding dimension.")
            if not all(math.isfinite(value) for value in values) or not any(values):
                raise RubricError("The provider returned an invalid embedding vector.")
            vectors.append(values)
            print(f"Embedded descriptor {position}/{len(bundle.descriptors)}.", flush=True)
    return vectors


def build_index(bundle: RubricBundle, settings: Settings) -> None:
    # Finish all network calls before touching the existing local collection.
    vectors = embed_descriptors(bundle, settings)
    client = open_client(settings)
    existing = {collection.name for collection in client.list_collections()}
    contract = collection_contract(settings)
    if COLLECTION_NAME in existing:
        collection = client.get_collection(COLLECTION_NAME, embedding_function=None)
        current = collection.metadata or {}
        if any(current.get(key) != value for key, value in contract.items()):
            # A dimension/model change needs a new physical index, under the same name.
            client.delete_collection(COLLECTION_NAME)
            collection = client.create_collection(
                COLLECTION_NAME, embedding_function=None, metadata=contract | {"ready": False},
            )
        else:
            collection.modify(metadata=contract | {"ready": False})
    else:
        collection = client.create_collection(
            COLLECTION_NAME, embedding_function=None, metadata=contract | {"ready": False},
        )
    ids = [chunk.chunk_id for chunk in bundle.descriptors]
    collection.upsert(
        ids=ids, embeddings=vectors,
        documents=[chunk.text for chunk in bundle.descriptors],
        metadatas=[chunk.metadata() for chunk in bundle.descriptors],
    )
    stale = set(collection.get(include=[])["ids"]) - set(ids)
    if stale:
        collection.delete(ids=sorted(stale))
    if collection.count() != 80:
        raise RubricError("The index must contain exactly 80 descriptors.")
    metadata = contract | {"ready": True, "source_url": bundle.source_url, "attribution": bundle.attribution}
    for task in ("task1", "task2"):
        metadata[f"reading_rules_{task}"] = bundle.reading_rules[task]
        metadata[f"key_criteria_{task}"] = bundle.key_criteria[task]
    collection.modify(metadata=metadata)
    try:
        verify_index(settings)
    except Exception:
        collection.modify(metadata=metadata | {"ready": False})
        raise


def verify_index(settings: Settings) -> None:
    for task in ("task1", "task2"):
        context = retrieve_descriptors(task, settings)
        for criterion in dict.fromkeys(chunk.criterion for chunk in context.descriptors):
            bands = [chunk.band for chunk in context.descriptors if chunk.criterion == criterion]
            print(f"Verified {task}/{criterion}: bands {','.join(map(str, bands))}.")
        print(f"Verified {task}: {len(context.by_id)} descriptors; reading rules and key criteria present.")


def download_sources(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for name, url in (("ielts-writing-band-descriptors.pdf", DESCRIPTORS_URL), ("ielts-writing-key-assessment-criteria.pdf", CRITERIA_URL)):
        target = directory / name
        if target.exists():
            print(f"Source already exists: {target}")
            continue
        with urlopen(url, timeout=60) as response:
            content = response.read()
        if not content.startswith(b"%PDF-"):
            raise ValueError(f"The source URL did not return a PDF: {url}")
        target.write_bytes(content)
        print(f"Downloaded source: {target}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("download", help="Download missing official source PDFs for local use.")
    extract = sub.add_parser("extract", help="Extract candidate rubric cells for source review.")
    extract.add_argument("--source-dir", type=Path)
    index = sub.add_parser("index", help="Embed reviewed descriptors and persist them in Chroma.")
    index.add_argument("--reviewed", action="store_true", required=True, help="Confirm review of the extracted cells against both PDFs.")
    sub.add_parser("verify", help="Check stored metadata and band coverage for both Tasks.")
    args = parser.parse_args(argv)
    try:
        settings = Settings.from_env(args.project_dir)
        source_dir = settings.project_dir / "docs/writing_resources"
        bundle_path = settings.rubric_dir / "rubric.json"
        if args.command == "download":
            download_sources(source_dir)
        elif args.command == "extract":
            source_dir = args.source_dir or source_dir
            bundle = extract_rubric(source_dir / "ielts-writing-band-descriptors.pdf", source_dir / "ielts-writing-key-assessment-criteria.pdf")
            settings.rubric_dir.mkdir(parents=True, exist_ok=True)
            bundle_path.write_text(bundle.model_dump_json(indent=2), encoding="utf-8")
            print(f"Extracted {len(bundle.descriptors)} descriptors to {bundle_path}.")
            print("Review every descriptor and guidance section against the source PDFs before indexing.")
        elif args.command == "index":
            build_index(read_bundle(bundle_path), settings)
            print("Persisted 80 real descriptor embeddings. Both Task contexts passed validation.")
        else:
            verify_index(settings)
        return 0
    except Exception as exc:
        # Provider exceptions may contain request details; keep credentials out of CLI errors.
        if type(exc).__module__.startswith("google"):
            print(f"Error: Gemini embedding request failed ({type(exc).__name__}). Check model access, quota and network connectivity.", file=sys.stderr)
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
