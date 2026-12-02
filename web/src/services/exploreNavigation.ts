const KEY = 'smartlib_explore_return_v1';
let memory: { path: string; scroll: number; snapshotId: string | null } | null = null;
export type ExploreFilterKey = 'authors' | 'genres' | 'topics';
export interface ExploreState { q: string; fulltext: boolean; authors: string[]; genres: string[]; topics: string[]; view: 'grid' | 'list'; page: number }
export const EXPLORE_BATCH = 30;

export function readExploreState(search: string): ExploreState {
  const p = new URLSearchParams(search);
  const page = Number(p.get('page') ?? '1');
  const selected = (key: ExploreFilterKey) => [...new Set(p.getAll(key).filter(value => value.trim() && value.length <= 256))].slice(0, 100);
  return { q: (p.get('q') ?? '').slice(0, 500), fulltext: p.get('fulltext') === '1',
    authors: selected('authors'), genres: selected('genres'), topics: selected('topics'),
    view: p.get('view') === 'list' ? 'list' : 'grid', page: Number.isSafeInteger(page) && page >= 1 && page <= 10000 ? page : 1 };
}
export function explorePath(state: ExploreState, search: string): string {
  const params = new URLSearchParams(search);
  for (const field of ['q', 'category', 'author', 'authors', 'genres', 'topics', 'fulltext', 'sort', 'view', 'page'] as const) params.delete(field);
  if (state.q) params.set('q', state.q);
  if (state.fulltext) params.set('fulltext', '1');
  for (const key of ['authors', 'genres', 'topics'] as const) for (const value of state[key]) params.append(key, value);
  if (state.view !== 'grid') params.set('view', state.view);
  if (state.page > 1) params.set('page', String(state.page));
  return `/${params.size ? `?${params}` : ''}`;
}
export function rememberExplore(path: string, scroll: number, snapshotId: string | null) {
  memory = { path, scroll, snapshotId };
  try { sessionStorage.setItem(KEY, JSON.stringify(memory)); } catch { /* Session memory still supports Back. */ }
}
export function readExploreReturn() {
  try {
    const value = JSON.parse(sessionStorage.getItem(KEY) ?? 'null');
    if (value && typeof value.path === 'string' && /^\/(?:\?|$)/.test(value.path) && Number.isFinite(value.scroll) && value.scroll >= 0
      && (value.snapshotId === null || typeof value.snapshotId === 'string')) memory = value;
  } catch { /* Storage can be unavailable. */ }
  return memory;
}
export function exploreReturnPath(snapshotId: string | null): string {
  const saved = readExploreReturn();
  return saved && saved.snapshotId === snapshotId ? saved.path : '/';
}
export function normalizeVietnamese(value: string): string {
  return value.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[đĐ]/g, 'd').toLocaleLowerCase('vi').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}
