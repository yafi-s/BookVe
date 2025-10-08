import React, { useState } from 'react';
import { animated, useSpring } from '@react-spring/web';
import './BookCard.css';

import ProgressBar from './ProgressBar';
import BookModal from './BookModal';

const BookCard = ({ book, onUpdate, onDelete }) => {
  const [showModal, setShowModal] = useState(false);
  const [isHovered, setIsHovered] = useState(false);

  const progress = book.book_metadata.total_pages > 0
    ? (book.pages_read / book.book_metadata.total_pages) * 100
    : 0;

  // Card hover animation
  const cardAnimation = useSpring({
    transform: isHovered ? 'translateY(-8px)' : 'translateY(0px)',
    boxShadow: isHovered
      ? '0 12px 24px rgba(229, 56, 59, 0.3)'
      : '0 4px 12px rgba(0, 0, 0, 0.2)',
    immediate: (name) => name === 'transform' && isHovered,
    config: { mass: 0.3, tension: 1500, friction: 18, clamp: true }
  });

  const handleProgressUpdate = (newProgress) => {
    const newPagesRead = Math.round((newProgress / 100) * book.book_metadata.total_pages);
    onUpdate(book.id, { pages_read: newPagesRead });
  };

  return (
    <>
      <animated.div
        className="book-card"
        style={cardAnimation}
        onMouseEnter={() => setIsHovered(true)}
        onMouseLeave={() => setIsHovered(false)}
        onClick={() => setShowModal(true)}
      >
        <div className="book-cover-container">
          {book.book_metadata.cover_image_url ? (
            <img
              src={book.book_metadata.cover_image_url}
              alt={book.book_metadata.title}
              className={`book-cover-image${book.is_webnovel ? ' webnovel' : ''}`}
            />
          ) : (
            <div className="book-cover-placeholder">
              <span>{book.book_metadata.title.charAt(0)}</span>
            </div>
          )}
          
          <div className="book-status-badge" data-status={book.status.toLowerCase()}>
            {book.status}
          </div>
        </div>

        <div className="book-info">
          <h3 className="book-title" title={book.book_metadata.title}>
            {book.book_metadata.title}
          </h3>
          <p className="book-author">{book.book_metadata.author}</p>
          
          <div className="book-progress">
            <ProgressBar 
              progress={progress} 
              onProgressChange={handleProgressUpdate}
            />
            <span className="progress-text">
              {book.pages_read} / {book.book_metadata.total_pages} 
              {book.is_webnovel ? ' chapters' : ' pages'}
            </span>
          </div>
        </div>
      </animated.div>

      {showModal && (
        <BookModal
          book={book}
          onClose={() => setShowModal(false)}
          onUpdate={onUpdate}
          onDelete={onDelete}
        />
      )}
    </>
  );
};

export default BookCard;