// ==============================================================================
// Quản lý trạng thái Tab theo Mục 13.5 (sessionStorage: ai_library_v1)
// ==============================================================================

import { Filters } from '../types/api';
import { isDemo } from './demo';
import { isBookHidden } from './bookVisibility';

const STORAGE_KEY = isDemo ? 'ai_library_demo_c02_v1' : 'ai_library_v1';
const FAVORITES_KEY = isDemo ? 'smartlib_demo_favorites_v1' : 'smartlib_favorites_v1';
const SCHEMA_VERSION = 1;

export interface TabSessionState {
  schema_version: number;
  snapshot_id: string | null;
  seed_book_ids: string[];
  favorite_book_ids?: string[];
  exclude_book_ids: string[];
  filters: Filters;
  search_filters?: Filters;
  recommendation_filters?: Filters;
  recommendation_k?: number;
  preference_books?: Record<string, { book_id: string; work_id: string; title: string }>;
  preference_conflicts?: Record<string, string>;
  query: string;
  list_state: {
    mode: 'catalog' | 'search';
    offset: number;
    limit: number;
    scroll_y: number;
    opened_book_id?: string;
  };
}

const defaultState: TabSessionState = {
  schema_version: SCHEMA_VERSION,
  snapshot_id: null,
  seed_book_ids: [],
  exclude_book_ids: [],
  filters: {},
  query: '',
  list_state: {
    mode: 'catalog',
    offset: 0,
    limit: 20,
    scroll_y: 0,
  },
};

let memoryState: TabSessionState = structuredClone(defaultState);
let storageNotice: string | null = null;
let storageUnavailable = false;
let favoritesStorageUnavailable = false;
export function getStorageNotice() { return storageNotice; }

export function favoriteBookIds(state: TabSessionState): string[] {
  return (state.favorite_book_ids ?? state.seed_book_ids).filter(id =>
    !isBookHidden(state.preference_books?.[id] ?? { book_id: id }));
}

function newestSeeds(ids: string[]): string[] {
  return ids.slice(-3).reverse();
}

export function hasRecommendationConflicts(state: TabSessionState): boolean {
  return [...state.seed_book_ids, ...state.exclude_book_ids].some(id => !!state.preference_conflicts?.[id]);
}

export function recommendationExcludes(state: TabSessionState): string[] {
  const seedWorks = new Set(state.seed_book_ids.map(id => state.preference_books?.[id]?.work_id).filter(Boolean));
  return state.exclude_book_ids.filter(id => !state.seed_book_ids.includes(id)
    && !seedWorks.has(state.preference_books?.[id]?.work_id));
}

function validState(value: unknown): value is TabSessionState {
  if (!value || typeof value !== 'object') return false;
  const s = value as TabSessionState;
  const strings = (v: unknown) => Array.isArray(v) && v.every(item => typeof item === 'string');
  const idList = (ids: string[]) => strings(ids) && new Set(ids).size === ids.length
    && ids.every(id => /^[A-Za-z0-9_-]{1,128}$/.test(id));
  const validFilters = (filters: Filters) =>
    !!filters && typeof filters === 'object' && !Array.isArray(filters)
    && (filters.authors === undefined || strings(filters.authors))
    && (filters.genres === undefined || strings(filters.genres))
    && (filters.has_fulltext == null || typeof filters.has_fulltext === 'boolean');
  return s.schema_version === SCHEMA_VERSION && (s.snapshot_id === null || typeof s.snapshot_id === 'string')
    && strings(s.seed_book_ids) && strings(s.exclude_book_ids) && typeof s.query === 'string'
    && s.seed_book_ids.length <= 3 && new Set(s.seed_book_ids).size === s.seed_book_ids.length
    && (s.favorite_book_ids === undefined || (idList(s.favorite_book_ids)
      && JSON.stringify(s.seed_book_ids) === JSON.stringify(newestSeeds(s.favorite_book_ids))))
    && [...s.seed_book_ids, ...s.exclude_book_ids].every(id => /^[A-Za-z0-9_-]{1,128}$/.test(id))
    && new Set(s.exclude_book_ids).size <= 300
    && validFilters(s.filters)
    && (s.search_filters === undefined || validFilters(s.search_filters))
    && (s.recommendation_filters === undefined || validFilters(s.recommendation_filters))
    && (s.recommendation_k === undefined || Number.isInteger(s.recommendation_k) && s.recommendation_k >= 1 && s.recommendation_k <= 10)
    && (s.preference_books === undefined || !!s.preference_books && typeof s.preference_books === 'object'
      && !Array.isArray(s.preference_books) && Object.entries(s.preference_books).every(([id, book]) =>
        !!book && book.book_id === id && typeof book.work_id === 'string' && typeof book.title === 'string'))
    && (s.preference_conflicts === undefined || !!s.preference_conflicts && typeof s.preference_conflicts === 'object'
      && !Array.isArray(s.preference_conflicts) && Object.values(s.preference_conflicts).every(v => typeof v === 'string'))
    && !!s.list_state && ['catalog', 'search'].includes(s.list_state.mode)
    && Number.isInteger(s.list_state.offset) && s.list_state.offset >= 0
    && Number.isInteger(s.list_state.limit) && s.list_state.limit >= 1 && s.list_state.limit <= 20
    && Number.isFinite(s.list_state.scroll_y) && s.list_state.scroll_y >= 0;
}

function restoreFavoritesUnfiltered(state: TabSessionState): TabSessionState {
  if (favoritesStorageUnavailable) return state;
  try {
    const raw = localStorage.getItem(FAVORITES_KEY);
    if (!raw) return state;
    const saved = JSON.parse(raw) as Pick<TabSessionState,
      'snapshot_id' | 'favorite_book_ids' | 'preference_books' | 'preference_conflicts'>;
    if (!saved?.snapshot_id || !Array.isArray(saved.favorite_book_ids)
      || (state.snapshot_id && state.snapshot_id !== saved.snapshot_id)) return state;
    if (!saved.favorite_book_ids.length && !state.snapshot_id) return state;

    const tabConflicts = Object.fromEntries(state.exclude_book_ids.flatMap(id =>
      state.preference_conflicts?.[id] ? [[id, state.preference_conflicts[id]]] : []));
    const next = {
      ...state,
      snapshot_id: saved.snapshot_id,
      favorite_book_ids: saved.favorite_book_ids,
      seed_book_ids: newestSeeds(saved.favorite_book_ids),
      preference_books: { ...state.preference_books, ...saved.preference_books },
      preference_conflicts: { ...tabConflicts, ...saved.preference_conflicts },
    };
    return validState(next) ? next : state;
  } catch {
    return state;
  }
}

function restoreFavorites(state: TabSessionState): TabSessionState {
  const restored = restoreFavoritesUnfiltered(state);
  const visible = (id: string) => !isBookHidden(restored.preference_books?.[id] ?? { book_id: id });
  const favorites = restored.favorite_book_ids?.filter(visible);
  const listState = { ...restored.list_state };
  if (listState.opened_book_id && !visible(listState.opened_book_id)) delete listState.opened_book_id;
  // Filter the view without rewriting stored records merely on load.
  return {
    ...restored,
    ...(favorites ? { favorite_book_ids: favorites } : {}),
    seed_book_ids: favorites ? newestSeeds(favorites) : restored.seed_book_ids.filter(visible),
    exclude_book_ids: restored.exclude_book_ids.filter(visible),
    ...(restored.preference_books ? { preference_books: Object.fromEntries(Object.entries(restored.preference_books).filter(([id]) => visible(id))) } : {}),
    ...(restored.preference_conflicts ? { preference_conflicts: Object.fromEntries(Object.entries(restored.preference_conflicts).filter(([id]) => visible(id))) } : {}),
    list_state: listState,
  };
}

export function loadTabState(): TabSessionState {
  if (storageUnavailable) return restoreFavorites(structuredClone(memoryState));
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return restoreFavorites(structuredClone(memoryState));
    const parsed = JSON.parse(raw);
    if (!validState(parsed)) {
      memoryState = structuredClone(defaultState);
      storageNotice = 'Trạng thái lưu không hợp lệ đã được đặt lại.';
      sessionStorage.removeItem(STORAGE_KEY);
      return restoreFavorites(structuredClone(memoryState));
    }
    memoryState = parsed;
    return restoreFavorites(structuredClone(memoryState));
  } catch {
    storageUnavailable = true;
    storageNotice = 'Không đọc được trạng thái lưu. Lựa chọn được giữ trong bộ nhớ đến khi tải lại trang.';
    return restoreFavorites(structuredClone(memoryState));
  }
}

export function saveTabState(state: Partial<TabSessionState>): void {
  const current = loadTabState();
  const updated = { ...current, ...state, schema_version: SCHEMA_VERSION };
  if (!validState(updated)) throw new Error('Trạng thái tab không hợp lệ.');
  memoryState = structuredClone(updated);
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(updated));
  } catch (e) {
    storageUnavailable = true;
    storageNotice = 'Không lưu được trạng thái. Lựa chọn được giữ trong bộ nhớ đến khi tải lại trang.';
    console.warn('Không thể lưu trạng thái vào sessionStorage:', e);
  }
}

export function saveFavorites(ids: string[], patch: Partial<TabSessionState> = {}): void {
  const favoriteState = { ...patch, favorite_book_ids: ids, seed_book_ids: newestSeeds(ids) };
  const next = { ...loadTabState(), ...favoriteState };
  saveTabState(favoriteState);
  if (favoritesStorageUnavailable || !next.snapshot_id) return;
  const includeFavorites = <T,>(values: Record<string, T> | undefined) =>
    Object.fromEntries(Object.entries(values ?? {}).filter(([id]) => ids.includes(id)));
  try {
    localStorage.setItem(FAVORITES_KEY, JSON.stringify({
      snapshot_id: next.snapshot_id,
      favorite_book_ids: ids,
      preference_books: includeFavorites(next.preference_books),
      preference_conflicts: includeFavorites(next.preference_conflicts),
    }));
  } catch {
    favoritesStorageUnavailable = true;
    storageNotice = 'Không thể lưu sách yêu thích sau khi đóng trình duyệt.';
  }
}

