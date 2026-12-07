"""Load admission must preserve request deadlines and never cache snapshots."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from time import monotonic, sleep

import pytest

from src.services import recommendation_snapshot as loader
from src.services.catalog import CatalogError
from src.services.catalog import CatalogHandle
from src.services.snapshot import snapshot_service
from src.schemas.common import BookSummary
from src.config import settings
from recommendation_fixture import create_snapshot


def test_waiting_for_loader_consumes_request_deadline(monkeypatch):
    entered, release = Event(), Event()
    def slow(sid, **kwargs):
        entered.set()
        assert release.wait(2)
        return sid
    monkeypatch.setattr(loader, '_load_recommendation_snapshot', slow)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(loader.load_recommendation_snapshot, 'first')
        try:
            assert entered.wait(1)
            with pytest.raises(CatalogError) as caught:
                loader.load_recommendation_snapshot('queued', deadline=monotonic()+.03)
            assert caught.value.status == 504 and caught.value.code == 'request_timeout'
        finally:
            release.set()
        assert first.result(timeout=1) == 'first'
    assert loader.load_recommendation_snapshot('next') == 'next'


def test_concurrent_callers_retain_own_snapshot_and_preflight(monkeypatch):
    counter, active, maximum, seen = Lock(), 0, 0, []
    def fake(sid, *, deadline, validate_catalog):
        nonlocal active, maximum
        with counter:
            active += 1
            maximum = max(maximum, active)
        try:
            sleep(.005)
            validate_catalog(sid)
            return sid
        finally:
            with counter:
                active -= 1
    monkeypatch.setattr(loader, '_load_recommendation_snapshot', fake)
    def call(i):
        sid = f'snapshot-{i}'
        return loader.load_recommendation_snapshot(sid,
            validate_catalog=lambda actual: seen.append((sid, actual)))
    with ThreadPoolExecutor(max_workers=5) as pool:
        assert list(pool.map(call, range(10))) == [f'snapshot-{i}' for i in range(10)]
    assert maximum == 1
    assert sorted(seen) == sorted((f'snapshot-{i}', f'snapshot-{i}') for i in range(10))


def test_validation_failure_releases_gate_without_reusing_result(monkeypatch):
    def fake(sid, *, deadline, validate_catalog):
        if validate_catalog:
            validate_catalog(sid)
        return object()
    monkeypatch.setattr(loader, '_load_recommendation_snapshot', fake)
    def invalid(catalog):
        raise CatalogError(422, 'invalid_input', 'Rejected seed', 'seed_book_ids', 'recommend')
    with pytest.raises(CatalogError) as caught:
        loader.load_recommendation_snapshot('one', validate_catalog=invalid)
    assert caught.value.status == 422
    first = loader.load_recommendation_snapshot('one')
    second = loader.load_recommendation_snapshot('one')
    assert first is not second


def test_bulk_metadata_matches_catalog_reference_with_bounded_queries(tmp_path, monkeypatch):
    create_snapshot(tmp_path)
    monkeypatch.setattr(settings, 'SNAPSHOT_ROOT', str(tmp_path/'snapshots'))
    monkeypatch.setattr(settings, 'CONTROL_ROOT', str(tmp_path/'control'))
    monkeypatch.setattr(settings, 'SMARTLIBAI_DEMO_SNAPSHOT', None)
    monkeypatch.setattr(settings, 'CLASSROOM_DEMO_SNAPSHOT', None)
    original_validate, original_rows = CatalogHandle.validate, CatalogHandle.rows
    queries = []
    def validate(handle, **kwargs):
        original_validate(handle, **kwargs)
        handle._c44_metadata_phase = True
    def rows(handle, sql, params=()):
        if getattr(handle, '_c44_metadata_phase', False):
            queries.append(sql)
        return original_rows(handle, sql, params)
    monkeypatch.setattr(CatalogHandle, 'validate', validate)
    monkeypatch.setattr(CatalogHandle, 'rows', rows)
    source = loader.load_recommendation_snapshot()
    # Includes taxonomy, all authors/labels/books and mapping; not 3*N queries.
    assert len(queries) <= 6
    with snapshot_service.open_catalog(filter_ai_sources=True) as handle:
        for book in handle.rows('SELECT * FROM books'):
            bid = book['book_id']
            assert source.books[bid] == BookSummary(**handle.summary(book))
            expected = tuple(row[0] for row in handle.rows(
                "SELECT code FROM book_labels WHERE book_id=? AND kind='topic' ORDER BY code COLLATE BINARY", (bid,)))
            assert source.metadata[bid].topics == expected
