"""Immutable catalog validation proofs must fail closed on changed bytes."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

import pytest

from recommendation_fixture import create_snapshot, refresh
from src.config import settings
from src.services.catalog import CatalogError, CatalogHandle, CatalogValidationCache
from src.services import recommendation_snapshot as loader
from src.services.snapshot import snapshot_service


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    directory = create_snapshot(tmp_path)
    monkeypatch.setattr(settings, 'SNAPSHOT_ROOT', str(tmp_path/'snapshots'))
    monkeypatch.setattr(settings, 'CONTROL_ROOT', str(tmp_path/'control'))
    monkeypatch.setattr(settings, 'SMARTLIBAI_DEMO_SNAPSHOT', None)
    monkeypatch.setattr(settings, 'CLASSROOM_DEMO_SNAPSHOT', None)
    monkeypatch.setattr(snapshot_service, 'catalog_validation', CatalogValidationCache())
    return directory


def pending(directory):
    with sqlite3.connect(directory/'catalog.sqlite') as conn:
        conn.execute("UPDATE sources SET rights_status='pending' WHERE book_id IN ('A','A_alt')")
    refresh(directory)


def test_only_validation_proof_is_cached_not_mutable_data(snapshot, monkeypatch):
    original = CatalogHandle.validate
    validations = []
    def validate(handle, **kwargs):
        validations.append(handle.snapshot_id)
        return original(handle, **kwargs)
    monkeypatch.setattr(CatalogHandle, 'validate', validate)
    first = loader.load_recommendation_snapshot()
    expected_title = first.books['A'].title
    expected_vector = first.ranker.scorer.get_vector('A')
    first.books['A'].title = 'Caller mutation'
    first.books['A'].authors.append('Caller author')
    vector = first.ranker.scorer.get_vector('A')
    vector[:] = 0
    second = loader.load_recommendation_snapshot()
    assert validations == [snapshot.name]
    assert second.books['A'].title == expected_title
    assert 'Caller author' not in second.books['A'].authors
    assert (second.ranker.scorer.get_vector('A') == expected_vector).all()


def test_rights_change_with_new_manifest_invalidates_proof(snapshot):
    assert 'A' in loader.load_recommendation_snapshot().eligible_ids
    pending(snapshot)
    source = loader.load_recommendation_snapshot()
    assert not {'A', 'A_alt'} & source.eligible_ids


@pytest.mark.parametrize('name', ['catalog.sqlite', 'books.faiss', 'mapping.jsonl', 'manifest.json'])
def test_changed_artifact_without_matching_hash_fails_after_warm_load(snapshot, name):
    loader.load_recommendation_snapshot()
    with (snapshot/name).open('ab') as stream:
        stream.write(b'corruption')
    with pytest.raises(CatalogError) as caught:
        loader.load_recommendation_snapshot()
    assert caught.value.status == 503


def test_same_book_other_snapshot_and_active_switch_do_not_mix(snapshot, tmp_path):
    first = loader.load_recommendation_snapshot()
    second_dir = create_snapshot(tmp_path, sid='rec-v2', activate=False)
    pending(second_dir)
    second = loader.load_recommendation_snapshot('rec-v2')
    assert 'A' in first.eligible_ids and 'A' not in second.eligible_ids
    (tmp_path/'control/active.json').write_text(json.dumps({'active_snapshot_id': 'rec-v2'}), encoding='utf-8')
    assert loader.load_recommendation_snapshot().snapshot_id == 'rec-v2'
    assert 'A' not in loader.load_recommendation_snapshot().eligible_ids
    assert 'A' in loader.load_recommendation_snapshot(snapshot.name).eligible_ids


def test_filtered_proof_does_not_bypass_catalog_source_checks(snapshot):
    loader.load_recommendation_snapshot()
    with pytest.raises(CatalogError) as caught:
        with snapshot_service.open_catalog():
            pass
    assert caught.value.status == 503


def test_recommendation_reuses_strict_catalog_proof(snapshot, monkeypatch):
    with sqlite3.connect(snapshot/'catalog.sqlite') as conn:
        conn.execute("UPDATE sources SET rights_status='approved'")
    refresh(snapshot)
    original = CatalogHandle.validate
    calls = []
    def validate(handle, **kwargs):
        calls.append(kwargs['filter_ai_sources'])
        return original(handle, **kwargs)
    monkeypatch.setattr(CatalogHandle, 'validate', validate)
    assert snapshot_service.is_catalog_ready()
    assert 'Pending1' in loader.load_recommendation_snapshot().eligible_ids
    assert calls == [False]


def test_proof_keys_include_validation_scope_and_are_bounded(snapshot):
    cache = CatalogValidationCache(capacity=1)
    from src.services.catalog import open_catalog
    with open_catalog(snapshot, snapshot.name, filter_ai_sources=True, validation_cache=cache):
        pass
    # Default C25 rejects pending source approvals in this fixture, even when a
    # filtered AI proof for identical bytes exists.
    with pytest.raises(CatalogError):
        with open_catalog(snapshot, snapshot.name, validation_cache=cache):
            pass
    with cache.validate_once(('synthetic-new-version',), monotonic() + 1):
        pass
    assert len(cache._tokens) == 1


def test_concurrent_first_loads_validate_once_and_return_fresh_data(snapshot, monkeypatch):
    original = CatalogHandle.validate
    calls = []
    def validate(handle, **kwargs):
        calls.append(handle.snapshot_id)
        return original(handle, **kwargs)
    monkeypatch.setattr(CatalogHandle, 'validate', validate)
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: loader.load_recommendation_snapshot(), range(5)))
    assert calls == [snapshot.name]
    assert len({id(result.books['A']) for result in results}) == 5
    assert all(result.eligible_ids == results[0].eligible_ids for result in results)


def test_failed_preflight_does_not_publish_validation_proof(snapshot):
    def reject(_):
        raise CatalogError(422, 'invalid_input', 'Invalid seed', 'seed_book_ids', 'recommend')
    with pytest.raises(CatalogError):
        loader.load_recommendation_snapshot(validate_catalog=reject)
    assert not snapshot_service.catalog_validation._tokens
    loader.load_recommendation_snapshot()
    assert len(snapshot_service.catalog_validation._tokens) == 1


def test_manifest_bytes_and_resolved_directory_are_part_of_proof(snapshot, tmp_path, monkeypatch):
    from shutil import copytree
    from src.services.catalog import open_catalog
    original = CatalogHandle.validate
    calls = []
    def validate(handle, **kwargs):
        calls.append(handle.snapshot_id)
        return original(handle, **kwargs)
    monkeypatch.setattr(CatalogHandle, 'validate', validate)
    loader.load_recommendation_snapshot()
    with (snapshot/'manifest.json').open('ab') as stream:
        stream.write(b'\n')  # Same JSON, different immutable proof bytes.
    loader.load_recommendation_snapshot()
    copied = copytree(snapshot, tmp_path/'other'/snapshot.name)
    with open_catalog(copied, snapshot.name, filter_ai_sources=True,
                      validation_cache=snapshot_service.catalog_validation):
        pass
    assert calls == [snapshot.name] * 3


def test_original_deadline_reaches_manifest_and_sql_validation(snapshot, monkeypatch):
    from src.services import catalog
    original_manifest, original_validate = catalog.validate_manifest, CatalogHandle.validate
    deadline = monotonic() + 2
    seen = []
    def manifest(directory, sid, actual_deadline, **kwargs):
        seen.append(actual_deadline)
        return original_manifest(directory, sid, actual_deadline, **kwargs)
    def validate(handle, **kwargs):
        seen.append(handle.deadline)
        return original_validate(handle, **kwargs)
    monkeypatch.setattr(catalog, 'validate_manifest', manifest)
    monkeypatch.setattr(CatalogHandle, 'validate', validate)
    loader.load_recommendation_snapshot(deadline=deadline)
    assert seen == [deadline, deadline]


def test_expiry_during_sql_validation_does_not_publish_proof(snapshot, monkeypatch):
    from src.services import catalog
    clock = [monotonic()]
    original = CatalogHandle.validate
    def validate(handle, **kwargs):
        original(handle, **kwargs)
        clock[0] = handle.deadline + 1
    monkeypatch.setattr(CatalogHandle, 'validate', validate)
    monkeypatch.setattr(catalog.time, 'monotonic', lambda: clock[0])
    with pytest.raises(CatalogError) as caught:
        loader.load_recommendation_snapshot(deadline=clock[0] + 2)
    assert caught.value.status == 504
    assert not snapshot_service.catalog_validation._tokens
