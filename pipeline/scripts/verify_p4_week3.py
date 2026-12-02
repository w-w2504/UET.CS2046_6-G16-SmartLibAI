"""Verify P4 handoffs from a checkout without model downloads or hidden data roots."""
from pathlib import Path
import argparse,hashlib,json,sys

from p3_artifacts import check_files, contained, manifest_group

ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'pipeline'),str(ROOT/'api')]
sys.stdout.reconfigure(encoding='utf-8')


def verify(component: str, root: Path) -> dict:
    relative = {'index':'data/archive/demo/search/initial-289',
                'reader':'data/archive/demo/reader/two-works'}[component]
    directory=root/relative
    group = {'index': 'initial_index', 'reader': 'reader_two'}[component]
    manifest = manifest_group(root, group)
    assert manifest['component']==component and manifest['schema_version']==1
    check_files(root, manifest['files'])
    if component=='index':
        import numpy as np
        from ai_library.book_index import load_book_index
        from ai_library.c11_bundle import load_c11_bundle
        source=root/'data/archive/demo/search/v4'
        bundle=load_c11_bundle(source/'bundle',batch_dir=root/'data/archive/input/catalog/source-v4/search',taxonomy_path=source/'taxonomy.json',classroom_demo=True)
        index=load_book_index(directory/'index',classroom_demo=True)
        assert len(index.book_ids)==289 and index.book_ids==bundle.book_ids
        assert all(np.array_equal(index.get_vector(bid),v) for bid,v in zip(bundle.book_ids,bundle.vectors))
        assert sum(index.search(v,1)[0].book_id==bid for bid,v in zip(bundle.book_ids,bundle.vectors))==289
        return {'component':component,'files':len(manifest['files']),'vectors_roundtrip':289,'self_top1':289,'scope':manifest['scope']}
    from src.services.catalog import open_catalog
    sid=manifest['snapshot_id']
    with open_catalog(directory/'snapshots'/sid,sid) as handle:
        books=handle.rows('SELECT * FROM books WHERE has_fulltext=1')
        chapters=handle.rows('SELECT * FROM chapters')
        paragraphs=handle.rows('SELECT * FROM paragraphs')
        assert len(books)==2 and len(chapters)==28 and len(paragraphs)==4301
        assert not handle.rows("SELECT * FROM sources WHERE rights_status='approved' AND (reviewed_at IS NULL OR reviewed_by IS NULL)")
        raw=[json.loads(line) for line in (root/'data/archive/input/reader/reviewed-two/chapters.jsonl').read_bytes().splitlines()]
        expected={r['chapter_id']:r for r in raw}
        for c in chapters:
            assert c['text']=='\n\n'.join(expected[c['chapter_id']]['paragraphs'])
    return {'component':component,'files':len(manifest['files']),'books':2,'chapters':28,'paragraphs':4301,'scope':manifest['scope']}


def verify_demo(root: Path) -> dict:
    from ai_library.importer import validate_and_load_batch
    from src.services.catalog import open_catalog

    group_names = ('catalog', 'search_r8', 'reader_demo')
    catalog, search, reader = (manifest_group(root, name) for name in group_names)
    for group in (catalog, search, reader):
        check_files(root, group['files'])

    catalog_path = contained(root, catalog['catalog'])
    report, imported = validate_and_load_batch(
        catalog_path.parent, taxonomy_path=contained(root, catalog['taxonomy']), metadata_only=True,
    )
    books = imported['books']
    assert not report.errors and report.valid['books'] == catalog['counts']['book_count']
    reader_ids = {book_id for book_id, book in books.items() if book.fulltext_approved}
    counts = reader['counts']
    assert len({books[book_id].work_id for book_id in reader_ids}) == counts['fulltext_work_count']
    with open_catalog(contained(root, reader['snapshot']), reader['snapshot_id']) as handle:
        assert {row['book_id'] for row in handle.rows('SELECT book_id FROM books WHERE has_fulltext = 1')} == reader_ids
        assert handle.rows('SELECT count(*) AS total FROM chapters')[0]['total'] == counts['chapter_count']
    with open_catalog(contained(root, search['snapshot']), search['verification']['snapshot_id'],
                      classroom_demo=True) as handle:
        search_rows = handle.rows('SELECT book_id, has_fulltext FROM books')
        assert len(search_rows) == search['verification']['books']
        assert all(row['book_id'] in books and not row['has_fulltext'] for row in search_rows)
        assert not handle.rows('SELECT chapter_id FROM chapters LIMIT 1')
    assert set(books) == reader_ids | {row['book_id'] for row in search_rows}

    return {
        'component': 'demo', 'catalog_books': len(books), 'search_books': len(search_rows),
        'reader_works': counts['fulltext_work_count'], 'reader_chapters': counts['chapter_count'],
        'files_sha256_checked': sum(len(group['files']) for group in (catalog, search, reader)),
    }


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--component',choices=['index','reader','all','demo'],default='all')
    parser.add_argument('--root',type=Path,default=ROOT)
    args=parser.parse_args()
    root = args.root.resolve()
    if args.component == 'demo':
        result = [verify_demo(root)]
    else:
        components = ['index', 'reader'] if args.component == 'all' else [args.component]
        result = [verify(component, root) for component in components]
    print(json.dumps(result, ensure_ascii=False))
