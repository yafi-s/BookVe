// BookShelf.js - Advanced version with position tracking
import React, { useState, useMemo, useRef, useLayoutEffect } from 'react';
import { animated, useSpring } from '@react-spring/web';
import './BookShelf.css';
import BookCard from './BookCard';

const BookShelf = ({ books, onUpdateBook, onDeleteBook }) => {
  const [filter, setFilter] = useState('all');
  const [sortBy, setSortBy] = useState('recent');
  const gridRef = useRef(null);
  const bookRefs = useRef({});

  // Track previous positions
  const prevPositions = useRef({});

  const displayedBooks = useMemo(() => {
    if (!books) return [];
    
    let filtered = [...books];
    
    if (filter !== 'all') {
      filtered = filtered.filter(book => 
        book.status.toLowerCase() === filter.toLowerCase()
      );
    }

    // Sort books
    switch (sortBy) {
      case 'recent':
        filtered.sort((a, b) => new Date(b.added_at) - new Date(a.added_at));
        break;
      case 'title':
        filtered.sort((a, b) => a.book_metadata.title.localeCompare(b.book_metadata.title));
        break;
      case 'author':
        filtered.sort((a, b) => a.book_metadata.author.localeCompare(b.book_metadata.author));
        break;
      case 'progress':
        filtered.sort((a, b) => {
          const progressA = (a.pages_read / a.book_metadata.total_pages) * 100;
          const progressB = (b.pages_read / b.book_metadata.total_pages) * 100;
          return progressB - progressA;
        });
        break;
      default:
        break;
    }

    return filtered;
  }, [books, filter, sortBy]);

  // Count books by status for filter labels
  const bookCounts = useMemo(() => {
    if (!books) return {};
    return {
      all: books.length,
      reading: books.filter(b => b.status.toLowerCase() === 'reading').length,
      completed: books.filter(b => b.status.toLowerCase() === 'completed').length,
      'to read': books.filter(b => b.status.toLowerCase() === 'to read').length
    };
  }, [books]);

  // Animate position changes using FLIP technique
  useLayoutEffect(() => {
    const grid = gridRef.current;
    if (!grid) return;

    // First: record current positions
    const firstPositions = {};
    displayedBooks.forEach(book => {
      const el = bookRefs.current[book.id];
      if (el) {
        const rect = el.getBoundingClientRect();
        firstPositions[book.id] = { x: rect.left, y: rect.top };
      }
    });

    // Force layout recalculation
    grid.style.display = 'none';
    grid.offsetHeight; // Trigger reflow
    grid.style.display = '';

    // Last: record new positions and animate
    displayedBooks.forEach(book => {
      const el = bookRefs.current[book.id];
      if (!el) return;

      const firstPos = firstPositions[book.id];
      const lastRect = el.getBoundingClientRect();
      
      if (firstPos) {
        const deltaX = firstPos.x - lastRect.left;
        const deltaY = firstPos.y - lastRect.top;

        if (deltaX || deltaY) {
          el.style.transform = `translate(${deltaX}px, ${deltaY}px)`;
          el.style.transition = 'none';

          requestAnimationFrame(() => {
            el.style.transition = 'transform 0.4s cubic-bezier(0.4, 0, 0.2, 1)';
            el.style.transform = '';
          });
        }
      }
    });
  }, [displayedBooks]);

  return (
    <div className="bookshelf-container">
      <div className="bookshelf-controls">
        <div className="filter-buttons">
          <button
            className={`filter-btn ${filter === 'all' ? 'active' : ''}`}
            onClick={() => setFilter('all')}
          >
            All ({bookCounts.all || 0})
          </button>
          <button
            className={`filter-btn ${filter === 'reading' ? 'active' : ''}`}
            onClick={() => setFilter('reading')}
          >
            Reading ({bookCounts.reading || 0})
          </button>
          <button
            className={`filter-btn ${filter === 'completed' ? 'active' : ''}`}
            onClick={() => setFilter('completed')}
          >
            Completed ({bookCounts.completed || 0})
          </button>
          <button
            className={`filter-btn ${filter === 'to read' ? 'active' : ''}`}
            onClick={() => setFilter('to read')}
          >
            To Read ({bookCounts['to read'] || 0})
          </button>
        </div>

        <select 
          value={sortBy} 
          onChange={(e) => setSortBy(e.target.value)}
          className="sort-select"
        >
          <option value="recent">Recently Added</option>
          <option value="title">Title</option>
          <option value="author">Author</option>
          <option value="progress">Progress</option>
        </select>
      </div>

      <div className="bookshelf-grid" ref={gridRef}>
        {displayedBooks.map(book => (
          <AnimatedBookCard
            key={book.id}
            book={book}
            ref={el => bookRefs.current[book.id] = el}
            onUpdateBook={onUpdateBook}
            onDeleteBook={onDeleteBook}
          />
        ))}
      </div>
    </div>
  );
};

// Animated wrapper for BookCard
const AnimatedBookCard = React.forwardRef(({ book, onUpdateBook, onDeleteBook }, ref) => {
  const [isNew, setIsNew] = useState(true);

  const fadeIn = useSpring({
    from: { opacity: 0, scale: 0.9 },
    to: { opacity: 1, scale: 1 },
    config: { tension: 180, friction: 26 },
    onRest: () => setIsNew(false)
  });

  return (
    <animated.div
      ref={ref}
      className="book-card-wrapper"
      style={isNew ? fadeIn : {}}
    >
      <BookCard
        book={book}
        onUpdate={onUpdateBook}
        onDelete={onDeleteBook}
      />
    </animated.div>
  );
});

export default BookShelf;
