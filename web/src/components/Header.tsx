import React from 'react';
import { BookOpen, Library } from 'lucide-react';

import { withSnapshot } from '../services/navigation';

interface HeaderProps {
  onNavigate: (path: string) => void;
  bookshelf?: boolean;
  explore?: boolean;
}

export const Header: React.FC<HeaderProps> = ({ onNavigate, bookshelf = false, explore = false }) => {
  const editorial = bookshelf || explore;
  return (
    <header className={`app-header${editorial ? ' bookshelf-header' : ''}${explore ? ' explore-header' : ''}`}>
      <div className="app-container header-inner">
        <a
          href={withSnapshot('/')}
          className="brand-title"
          onClick={(e) => {
            if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
            e.preventDefault();
            onNavigate('/');
          }}
        >
          {!editorial && <span className="brand-mark" aria-hidden="true">
            <BookOpen size={20} strokeWidth={2} />
          </span>}
          <span>SmartLibAI</span>
        </a>
        {editorial ? <nav className="bookshelf-main-nav" aria-label="Điều hướng chính">
          <a href={withSnapshot('/')} aria-current={explore ? 'page' : undefined} onClick={event => {
            if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault(); onNavigate('/');
          }}>Khám phá</a>
          <a href={withSnapshot('/library')} aria-current={bookshelf ? 'page' : undefined} onClick={event => {
            if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
            event.preventDefault(); onNavigate('/library');
          }}>Tủ sách</a>
        </nav> : <a href={withSnapshot('/library')} className="btn btn-outline header-library-link" onClick={event => {
          if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
          event.preventDefault();
          onNavigate('/library');
        }}>
          <Library size={18} aria-hidden="true" /> Tủ sách
        </a>}
        {explore && <div id="explore-header-search" className="explore-header-search" />}
      </div>
    </header>
  );
};
