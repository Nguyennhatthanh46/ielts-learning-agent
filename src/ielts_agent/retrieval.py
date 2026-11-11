"""Retrieve all band rows through strict Chroma metadata filters."""

from dataclasses import dataclass

import chromadb
from chromadb.config import Settings as ChromaSettings

from .config import COLLECTION_NAME, DESCRIPTORS_URL, RUBRIC_VERSION, Settings
from .rubric import DescriptorChunk
from .schemas import TaskType, criteria_for_task


class RubricError(RuntimeError):
    """The rubric store cannot supply a complete, valid assessment context."""


def open_client(settings: Settings):
    return chromadb.PersistentClient(
        path=str(settings.vector_dir), settings=ChromaSettings(anonymized_telemetry=False),
    )


def collection_contract(settings: Settings) -> dict:
    return {
        "rubric_version": RUBRIC_VERSION,
        "embedding_model": settings.embedding_model,
        "embedding_dimensions": settings.embedding_dimensions,
    }


@dataclass(frozen=True)
class DescriptorContext:
    test_part: TaskType
    version: str
    descriptors: tuple[DescriptorChunk, ...]
    reading_rules: str
    key_criteria: str

    @property
    def by_id(self) -> dict[str, DescriptorChunk]:
        return {chunk.chunk_id: chunk for chunk in self.descriptors}


def retrieve_descriptors(task: TaskType, settings: Settings) -> DescriptorContext:
    criteria = criteria_for_task(task)
    try:
        collection = open_client(settings).get_collection(COLLECTION_NAME, embedding_function=None)
        metadata = collection.metadata or {}
        if any(metadata.get(key) != value for key, value in collection_contract(settings).items()):
            raise RubricError("The rubric model, dimensions or version changed. Rebuild the index.")
        if metadata.get("ready") is not True:
            raise RubricError("The rubric index is incomplete. Rebuild the index.")
        rows = []
        for criterion in criteria:
            result = collection.get(
                where={"$and": [
                    {"test_part": {"$eq": task}},
                    {"criterion": {"$eq": criterion}},
                    {"version": {"$eq": RUBRIC_VERSION}},
                ]},
                include=["documents", "metadatas"], limit=11,
            )
            if len(result["ids"]) != 10:
                raise RubricError(f"Expected exactly ten band rows for {task}/{criterion}.")
            found = []
            for row_id, document, row_metadata in zip(
                result["ids"], result["documents"], result["metadatas"], strict=True,
            ):
                fields = dict(row_metadata)
                chunk = DescriptorChunk.model_validate(fields | {"text": document})
                if chunk.chunk_id != row_id or chunk.test_part != task or chunk.criterion != criterion:
                    raise RubricError("A retrieved descriptor has inconsistent identity or scope.")
                if chunk.source_url != DESCRIPTORS_URL:
                    raise RubricError("The descriptor source URL does not match the configured PDF.")
                found.append(chunk)
            if {chunk.band for chunk in found} != set(range(10)):
                raise RubricError(f"Band rows are missing or duplicated for {task}/{criterion}.")
            rows.extend(sorted(found, key=lambda chunk: chunk.band))
        reading_rules, guidance = metadata.get(f"reading_rules_{task}"), metadata.get(f"key_criteria_{task}")
        if not isinstance(reading_rules, str) or not reading_rules.strip() or not isinstance(guidance, str) or not guidance.strip():
            raise RubricError("The rubric reading rules or key assessment guidance are missing.")
        if len(rows) != 40 or len({chunk.chunk_id for chunk in rows}) != 40:
            raise RubricError("The assessment context must contain exactly 40 distinct descriptors.")
        return DescriptorContext(task, RUBRIC_VERSION, tuple(rows), reading_rules, guidance)
    except RubricError:
        raise
    except Exception as exc:
        raise RubricError("Unable to read the rubric store. Build or repair the local index.") from exc
