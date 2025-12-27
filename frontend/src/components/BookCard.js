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
    transform: isHovered
      ? 'translateY(-16px) scale(1.04) rotateZ(-0.6deg)'
      : 'translateY(0px) scale(1) rotateZ(0deg)',
    boxShadow: isHovered
      ? '0 22px 44px rgba(6, 8, 18, 0.65), 0 0 26px rgba(255, 255, 255, 0.16)'
      : '0 12px 24px rgba(6, 8, 18, 0.4), 0 0 26px rgba(255, 255, 255, 0)',
    config: { tension: 220, friction: 26 }
  });

  const handleMouseMove = (event) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - rect.left) / rect.width;
    const y = (event.clientY - rect.top) / rect.height;
    const tiltX = (0.5 - y) * 4;
    const tiltY = (x - 0.5) * 4;

    event.currentTarget.style.setProperty('--tilt-x', `${tiltX}deg`);
    event.currentTarget.style.setProperty('--tilt-y', `${tiltY}deg`);
    event.currentTarget.style.setProperty('--glow-x', `${x * 100}%`);
    event.currentTarget.style.setProperty('--glow-y', `${y * 100}%`);
  };

  const resetTilt = (event) => {
    event.currentTarget.style.setProperty('--tilt-x', '0deg');
    event.currentTarget.style.setProperty('--tilt-y', '0deg');
    event.currentTarget.style.setProperty('--glow-x', '50%');
    event.currentTarget.style.setProperty('--glow-y', '20%');
  };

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
        onMouseMove={handleMouseMove}
        onMouseLeave={(event) => {
          setIsHovered(false);
          resetTilt(event);
        }}
        onClick={() => setShowModal(true)}
      >
        <div className="book-card__float">
          <div className="book-card__inner">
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
          </div>
        </div>
        <div className="book-status-badge" data-status={book.status.toLowerCase()}>
          {book.status}
        </div>
        <div className="book-card__border" aria-hidden="true" />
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
