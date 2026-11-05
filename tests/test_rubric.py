"""Regression checks for source extraction and real persisted metadata retrieval."""

from dataclasses import replace
from pathlib import Path

import pytest

from ielts_agent.config import COLLECTION_NAME, Settings
from ielts_agent.retrieval import RubricError, open_client, retrieve_descriptors
from ielts_agent.rubric import descriptor_id, extract_rubric
from ielts_agent.schemas import criteria_for_task

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def bundle():
    directory = ROOT / "docs/writing_resources"
    if not (directory / "ielts-writing-band-descriptors.pdf").exists():
        pytest.skip("Download the local official source PDFs first.")
    return extract_rubric(directory / "ielts-writing-band-descriptors.pdf", directory / "ielts-writing-key-assessment-criteria.pdf")


def test_source_coverage_and_academic_scope(bundle):
    assert len(bundle.descriptors) == len({c.chunk_id for c in bundle.descriptors}) == 80
    for task in ("task1", "task2"):
        assert bundle.reading_rules[task].startswith("A script")
        assert "Page 1" not in bundle.reading_rules[task]
        for criterion in criteria_for_task(task):
            cells = [c for c in bundle.descriptors if c.test_part == task and c.criterion == criterion]
            assert {c.band for c in cells} == set(range(10))
            assert all("General Training" not in c.text for c in cells)
        assert "General Training Writing Task 1" not in bundle.key_criteria[task]
        assert "purpose of the letter" not in bundle.key_criteria[task]


def test_shared_band_zero_and_band_conditions_remain_in_text(bundle):
    zeros = [c for c in bundle.descriptors if c.band == 0]
    assert len(zeros) == 8 and len({c.text for c in zeros}) == 1
    ones = [c for c in bundle.descriptors if c.band == 1]
    assert all("20 words or fewer" in c.text for c in ones)
    no_data = next(c for c in bundle.descriptors if c.test_part == "task1" and c.criterion == "task_achievement" and c.band == 5)
    assert "no data" in no_data.text


def test_adjacent_rows_do_not_bleed_on_task2_page9(bundle):
    cells = {c.chunk_id: c for c in bundle.descriptors}
    cc2 = cells[descriptor_id("task2", "coherence_cohesion", 2)].text
    cc3 = cells[descriptor_id("task2", "coherence_cohesion", 3)].text
    tr1 = cells[descriptor_id("task2", "task_response", 1)].text
    assert cc2.startswith("There is little relevant message")
    assert "Any attempts" not in cc2 and "Any attempts" in cc3
    assert tr1.startswith("Responses of 20 words") and "development." not in tr1


@pytest.fixture(scope="module")
def live_settings():
    settings = Settings.from_env(ROOT)
    if not (settings.vector_dir / "chroma.sqlite3").exists():
        pytest.skip("Build the real Gemini rubric index to run live Chroma checks.")
    return settings


@pytest.mark.parametrize("task", ["task1", "task2"])
def test_real_persisted_context(task, live_settings):
    context = retrieve_descriptors(task, live_settings)
    assert len(context.descriptors) == len(context.by_id) == 40
    assert {c.criterion for c in context.descriptors} == set(criteria_for_task(task))
    assert all(c.test_part == task and c.version == "2023-05" for c in context.descriptors)


def test_real_vectors_upsert_filtering_and_fail_closed(tmp_path, live_settings):
    source = open_client(live_settings).get_collection(COLLECTION_NAME, embedding_function=None)
    records = source.get(include=["documents", "metadatas", "embeddings"])
    assert source.count() == 80
    assert all(len(v) == live_settings.embedding_dimensions for v in records["embeddings"])
    settings = replace(live_settings, vector_dir=tmp_path / "chroma")
    collection = open_client(settings).create_collection(
        COLLECTION_NAME, metadata=source.metadata, embedding_function=None,
    )
    kwargs = {key: records[key] for key in ("ids", "documents", "metadatas", "embeddings")}
    collection.upsert(**kwargs)
    collection.upsert(**kwargs)
    assert collection.count() == 80
    # A noisy old version must never enter the current assessment context.
    old_metadata = dict(records["metadatas"][0]) | {"version": "2020-01"}
    collection.upsert(ids=["old-version-noise"], documents=[records["documents"][0]],
                      metadatas=[old_metadata], embeddings=[records["embeddings"][0]])
    assert len(retrieve_descriptors("task1", settings).by_id) == 40
    assert len(retrieve_descriptors("task2", settings).by_id) == 40
    removed = descriptor_id("task1", "task_achievement", 6)
    collection.delete(ids=[removed])
    with pytest.raises(RubricError, match="ten band rows"):
        retrieve_descriptors("task1", settings)
    assert len(retrieve_descriptors("task2", settings).by_id) == 40
    with pytest.raises(RubricError, match="model, dimensions or version"):
        retrieve_descriptors("task2", replace(settings, embedding_dimensions=768))
    collection.modify(metadata=source.metadata | {"ready": False})
    with pytest.raises(RubricError, match="incomplete"):
        retrieve_descriptors("task2", settings)


def test_empty_store_is_an_error(tmp_path):
    settings = replace(Settings.from_env(ROOT), vector_dir=tmp_path / "empty")
    with pytest.raises(RubricError):
        retrieve_descriptors("task1", settings)
