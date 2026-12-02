import { useEffect, useMemo, useRef, useState, type RefObject } from 'react';
import { Check, Search, SlidersHorizontal, X } from 'lucide-react';
import type { ExploreFilterKey, ExploreState } from '../services/exploreNavigation';
import { normalizeVietnamese } from '../services/exploreNavigation';

export interface ExploreFilterSection {
  key: ExploreFilterKey;
  label: string;
  options: { value: string; label: string }[];
}

export function ExploreSearchControls({ state, sections, inputRef, loading, onQuery, onToggle, onSuggest, onFulltext }: {
  state: ExploreState;
  sections: ExploreFilterSection[];
  inputRef: RefObject<HTMLInputElement>;
  loading: boolean;
  onQuery: (query: string, immediate?: boolean) => void;
  onToggle: (key: ExploreFilterKey, value: string) => void;
  onSuggest: (key: ExploreFilterKey, value: string) => void;
  onFulltext: () => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const filterButton = useRef<HTMLButtonElement>(null);
  const [suggestionsOpen, setSuggestionsOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [filterQuery, setFilterQuery] = useState('');
  const selectedCount = state.authors.length + state.genres.length + state.topics.length + Number(state.fulltext);
  const suggestions = useMemo(() => {
    const tokens = normalizeVietnamese(state.q).split(' ').filter(Boolean);
    return sections.map(section => ({ ...section, options: section.options.filter(option =>
      tokens.every(token => normalizeVietnamese(option.label).includes(token))).slice(0, 8) }));
  }, [sections, state.q]);
  const filterSections = useMemo(() => {
    const tokens = normalizeVietnamese(filterQuery).split(' ').filter(Boolean);
    return sections.map(section => ({ ...section, options: section.options.filter(option =>
      tokens.every(token => normalizeVietnamese(option.label).includes(token))) }));
  }, [sections, filterQuery]);

  useEffect(() => {
    const close = (event: PointerEvent) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) {
        setSuggestionsOpen(false); setFiltersOpen(false);
      }
    };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, []);

  function openSuggestions() { setSuggestionsOpen(true); setFiltersOpen(false); }
  function closeFilters() { setFiltersOpen(false); filterButton.current?.focus(); }

  return <div ref={root} className="explore-search-controls"
    onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
        setSuggestionsOpen(false); setFiltersOpen(false);
      }
    }}
    onKeyDown={event => {
      if (event.key === 'Escape') {
        event.preventDefault();
        if (filtersOpen) closeFilters();
        else { inputRef.current?.focus(); setSuggestionsOpen(false); }
        return;
      }
      if (!suggestionsOpen || !['ArrowDown', 'ArrowUp'].includes(event.key)) return;
      const buttons = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('.explore-search-suggestions button'));
      if (!buttons.length) return;
      event.preventDefault();
      const current = buttons.indexOf(document.activeElement as HTMLButtonElement);
      const next = current < 0 ? (event.key === 'ArrowDown' ? 0 : buttons.length - 1)
        : event.key === 'ArrowDown' ? (current + 1) % buttons.length : (current - 1 + buttons.length) % buttons.length;
      buttons[next].focus();
    }}>
    <form className="explore-search" role="search" onSubmit={event => {
      event.preventDefault(); onQuery(state.q, true); setSuggestionsOpen(false);
    }}>
      <Search size={19} strokeWidth={1.5} aria-hidden="true" />
      <label htmlFor="explore-query" className="sr-only">Tìm sách, tác giả, thể loại hoặc danh mục</label>
      <input id="explore-query" ref={inputRef} type="search" autoComplete="off" placeholder="Tìm sách, tác giả, thể loại…"
        value={state.q} aria-controls={suggestionsOpen ? 'explore-search-suggestions' : undefined}
        onFocus={openSuggestions} onClick={openSuggestions}
        onChange={event => { onQuery(event.target.value); openSuggestions(); }} />
      {state.q ? <button type="button" className="explore-icon-button" aria-label="Xóa từ khóa" onClick={() => {
        onQuery('', true); inputRef.current?.focus(); openSuggestions();
      }}><X size={17} aria-hidden="true" /></button> : <span className="explore-shortcut" aria-hidden="true"><kbd>/</kbd></span>}
    </form>
    <button type="button" ref={filterButton} className={`explore-filter-trigger${selectedCount ? ' has-filters' : ''}`}
      aria-label={selectedCount ? `Bộ lọc, ${selectedCount} mục đã chọn` : 'Bộ lọc'} aria-expanded={filtersOpen}
      aria-controls={filtersOpen ? 'explore-filter-panel' : undefined}
      onClick={() => { setFiltersOpen(value => !value); setSuggestionsOpen(false); }}>
      <SlidersHorizontal size={18} aria-hidden="true" /><span>Lọc</span>
      {selectedCount > 0 && <span className="explore-filter-badge" aria-hidden="true">{selectedCount}</span>}
    </button>

    {suggestionsOpen && (loading || suggestions.some(section => section.options.length)) &&
      <div id="explore-search-suggestions" className="explore-search-suggestions" role="region" aria-label="Đề xuất tìm kiếm">
        {loading ? <p role="status">Đang tải đề xuất…</p> : suggestions.map(section => section.options.length > 0 &&
          <section key={section.key} className="explore-suggestion-group" aria-label={section.label}>
            <h2>{section.label}</h2>
            <div>{section.options.map(option => <button key={option.value} type="button" aria-pressed={state[section.key].includes(option.value)}
              onClick={() => {
                onSuggest(section.key, option.value); inputRef.current?.focus(); setSuggestionsOpen(false);
              }}>{state[section.key].includes(option.value) && <Check size={13} aria-hidden="true" />}{option.label}</button>)}</div>
          </section>)}
      </div>}

    {filtersOpen && <div id="explore-filter-panel" className="explore-filter-panel" role="region" aria-label="Tùy chọn lọc">
      <div className="explore-filter-heading"><h2>Bộ lọc{selectedCount > 0 && <span>{selectedCount} đã chọn</span>}</h2>
        <button type="button" className="explore-icon-button" aria-label="Đóng bộ lọc" onClick={closeFilters}><X size={18} aria-hidden="true" /></button>
      </div>
      <label className="explore-filter-option explore-filter-fulltext">
        <input type="checkbox" checked={state.fulltext} onChange={onFulltext} /><span>Chỉ sách có toàn văn</span>
      </label>
      <label className="sr-only" htmlFor="explore-filter-query">Tìm trong tùy chọn lọc</label>
      <input id="explore-filter-query" className="explore-filter-query" type="search" placeholder="Tìm tác giả, thể loại, danh mục…"
        autoComplete="off" value={filterQuery} onChange={event => setFilterQuery(event.target.value)} />
      {loading ? <p role="status" className="explore-filter-message">Đang tải bộ lọc…</p> : filterSections.map(section =>
        <details className="explore-filter-group" key={section.key} open>
          <summary>{section.label}{state[section.key].length > 0 && <span className="explore-filter-badge">{state[section.key].length}</span>}</summary>
          <div className="explore-filter-options">{section.options.length ? section.options.map(option =>
            <label className="explore-filter-option" key={option.value}>
              <input type="checkbox" checked={state[section.key].includes(option.value)} onChange={() => onToggle(section.key, option.value)} />
              <span>{option.label}</span>
            </label>) : <p className="explore-filter-message">Không có mục phù hợp.</p>}</div>
        </details>)}
    </div>}
  </div>;
}
