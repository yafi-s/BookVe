import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { animated, useSpring } from '@react-spring/web';
import './RecommendationsPage.css';

import { apiService } from '../services/apiService';
import cardBackImage from '../assets/behind.png';

const DEFAULT_DESCRIPTION = 'A new constellation of stories is on its way.';

const normalizeText = (text) => {
  if (!text) {
    return '';
  }
  return text.replace(/\s+/g, ' ').trim();
};

const getSummaryAndWhy = (book) => {
  const summary = normalizeText(book?.summary);
  const why = normalizeText(book?.why);
  const description = normalizeText(book?.description);
  let parsedSummary = '';
  let parsedWhy = '';

  if (description) {
    const lower = description.toLowerCase();
    const markerIndex = lower.indexOf('why:');
    if (markerIndex >= 0) {
      parsedSummary = description.slice(0, markerIndex).trim();
      parsedWhy = description.slice(markerIndex + 4).trim();
    } else {
      parsedSummary = description;
    }
  }

  if (summary || why) {
    return {
      summary: summary || parsedSummary,
      why: why || parsedWhy
    };
  }

  return { summary: parsedSummary, why: parsedWhy };
};

const getShortDescription = (text, maxLength = 180) => {
  const cleaned = normalizeText(text);
  if (!cleaned) {
    return DEFAULT_DESCRIPTION;
  }
  if (cleaned.length <= maxLength) {
    return cleaned;
  }
  return `${cleaned.slice(0, maxLength - 3)}...`;
};

const RecommendationsPage = () => {
  const navigate = useNavigate();
  const [recommendations, setRecommendations] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [flippedCards, setFlippedCards] = useState([false, false, false]);
  const [activeModalIndex, setActiveModalIndex] = useState(null);
  const [addingIds, setAddingIds] = useState(new Set());
  const [addedIds, setAddedIds] = useState(new Set());

  const pageAnimation = useSpring({
    from: { opacity: 0, transform: 'translateY(24px)' },
    to: { opacity: 1, transform: 'translateY(0px)' },
    config: { tension: 220, friction: 28 }
  });

  useEffect(() => {
    let isMounted = true;
    const loadRecommendations = async () => {
      try {
        setIsLoading(true);
        const data = await apiService.getRecommendations();
        if (!isMounted) {
          return;
        }
        setRecommendations(data?.recommendations ?? []);
      } catch (error) {
        console.error('Failed to load recommendations', error);
        if (isMounted) {
          setRecommendations([]);
        }
      } finally {
        if (isMounted) {
          setIsLoading(false);
        }
      }
    };

    loadRecommendations();

    return () => {
      isMounted = false;
    };
  }, []);

  const cards = useMemo(
    () => Array.from({ length: 3 }, (_, index) => recommendations[index] ?? null),
    [recommendations]
  );

  const getBookId = (book) => book?.id || book?.isbn || null;

  const handleCardClick = (index) => {
    const isFlipped = flippedCards[index];
    if (!isFlipped) {
      setFlippedCards(prev => prev.map((value, idx) => (
        idx === index ? true : value
      )));
      return;
    }
    if (cards[index]) {
      setActiveModalIndex(index);
    }
  };

  const handleCloseModal = () => {
    setActiveModalIndex(null);
  };

  const handleAddToLibrary = async (book, event) => {
    if (event) {
      event.stopPropagation();
    }
    const bookId = getBookId(book);
    if (!bookId) {
      return;
    }

    if (addingIds.has(bookId) || addedIds.has(bookId)) {
      return;
    }

    setAddingIds(prev => {
      const next = new Set(prev);
      next.add(bookId);
      return next;
    });

    try {
      await apiService.addBook({
        isbn: bookId,
        title: book?.title,
        author: book?.author
      });
      setAddedIds(prev => {
        const next = new Set(prev);
        next.add(bookId);
        return next;
      });
    } catch (error) {
      if (error?.response?.status === 400) {
        setAddedIds(prev => {
          const next = new Set(prev);
          next.add(bookId);
          return next;
        });
      } else {
        console.error('Failed to add recommendation to library', error);
      }
    } finally {
      setAddingIds(prev => {
        const next = new Set(prev);
        next.delete(bookId);
        return next;
      });
    }
  };

  useEffect(() => {
    if (activeModalIndex === null) {
      return undefined;
    }
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        setActiveModalIndex(null);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [activeModalIndex]);

  return (
    <animated.div style={pageAnimation} className="recommendations-page">
      <div className="container">
        <header className="recommendations-hero">
          <button className="recommendations-back" onClick={() => navigate('/')}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
              <path d="M19 12H5M5 12l7 7m-7-7l7-7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
            </svg>
            Back to Library
          </button>
          <div className="recommendations-hero__text">
            <p className="recommendations-hero__eyebrow">Atlas picks</p>
            <h1>Tonight&#39;s BookVe Recommendations</h1>
            <p className="recommendations-hero__subtitle">
              Tap each card to reveal the story that matches your current orbit.
            </p>
          </div>
        </header>

        <section className="recommendations-stage">
          <div className="recommendations-grid">
            {cards.map((book, index) => {
              const title = book?.title || 'Untitled Journey';
              const author = book?.author || 'Unknown Author';
              const categories = Array.isArray(book?.categories) ? book.categories : [];
              const genreText = categories.length > 0 ? categories.slice(0, 5).join(', ') : '';
              const { summary } = getSummaryAndWhy(book);
              const fullDescription = summary || normalizeText(book?.description) || DEFAULT_DESCRIPTION;
              const coverUrl = book?.cover_image_url;
              const isFlipped = flippedCards[index];
              const bookId = getBookId(book);
              const description = getShortDescription(fullDescription);

              return (
                <div
                  key={book?.id ?? `recommendation-${index}`}
                  className={`reveal-card${isFlipped ? ' is-flipped' : ''}`}
                  onClick={() => handleCardClick(index)}
                  onKeyDown={(event) => {
                    if (event.key === 'Enter' || event.key === ' ') {
                      event.preventDefault();
                      handleCardClick(index);
                    }
                  }}
                  role="button"
                  tabIndex={0}
                  aria-pressed={isFlipped}
                  aria-label={`Reveal recommendation ${index + 1}`}
                >
                  <div className="reveal-card__inner">
                    <div className="reveal-card__face reveal-card__back">
                      <img src={cardBackImage} alt="" className="reveal-card__back-image" aria-hidden="true" />
                    </div>
                    <div className="reveal-card__face reveal-card__front">
                      <div className="reveal-card__cover">
                        {coverUrl ? (
                          <img src={coverUrl} alt={title} className="reveal-card__cover-image" />
                        ) : (
                          <div className="reveal-card__cover-placeholder">
                            <span>{title.charAt(0)}</span>
                          </div>
                        )}
                      </div>
                      <div className="reveal-card__details">
                        <h3>{title}</h3>
                        <p className="reveal-card__author">{author}</p>
                        {genreText && <p className="reveal-card__genres">Genre: {genreText}</p>}
                        <p className="reveal-card__description">{description}</p>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {!isLoading && recommendations.length > 0 && (
            <div className="recommendations-quick-add">
              {cards.map((book, index) => {
                const bookId = getBookId(book);
                const isAdding = bookId ? addingIds.has(bookId) : false;
                const isAdded = bookId ? addedIds.has(bookId) : false;
                return (
                  <div key={bookId ?? `quick-add-${index}`} className="quick-add-card">
                    <button
                      type="button"
                      className="quick-add-btn"
                      onClick={(event) => handleAddToLibrary(book, event)}
                      disabled={!bookId || isAdding || isAdded}
                    >
                      {isAdded ? 'Added' : (isAdding ? 'Adding...' : 'Quick Add')}
                    </button>
                  </div>
                );
              })}
            </div>
          )}

          <div className="recommendations-status">
            {isLoading && <p>Summoning your next three stars...</p>}
            {!isLoading && recommendations.length === 0 && (
              <p>Add a few books to your library to unlock recommendations.</p>
            )}
          </div>
        </section>

        {activeModalIndex !== null && cards[activeModalIndex] && (
          <div className="recommendation-modal-backdrop" onClick={handleCloseModal}>
            <div className="recommendation-modal" onClick={(event) => event.stopPropagation()}>
              <div className="recommendation-modal__header">
                <div className="recommendation-modal__cover">
                  {cards[activeModalIndex].cover_image_url ? (
                    <img
                      src={cards[activeModalIndex].cover_image_url}
                      alt={cards[activeModalIndex].title || 'Book cover'}
                    />
                  ) : (
                    <div className="recommendation-modal__cover-placeholder">
                      <span>{(cards[activeModalIndex].title || 'U').charAt(0)}</span>
                    </div>
                  )}
                </div>
                <div className="recommendation-modal__title">
                  <h2>{cards[activeModalIndex].title || 'Untitled Journey'}</h2>
                  <p>{cards[activeModalIndex].author || 'Unknown Author'}</p>
                  {Array.isArray(cards[activeModalIndex].categories) && cards[activeModalIndex].categories.length > 0 && (
                    <p className="recommendation-modal__genres">
                      Genre: {cards[activeModalIndex].categories.slice(0, 5).join(', ')}
                    </p>
                  )}
                </div>
              </div>
              <div className="recommendation-modal__body">
                {(() => {
                  const { summary, why } = getSummaryAndWhy(cards[activeModalIndex]);
                  const summaryText = summary || DEFAULT_DESCRIPTION;
                  return (
                    <>
                      <p className="recommendation-modal__summary">{summaryText}</p>
                      {why && (
                        <div className="recommendation-modal__why">
                          <p><span>Why:</span> {why}</p>
                        </div>
                      )}
                    </>
                  );
                })()}
              </div>
              <div className="recommendation-modal__footer">
                <button
                  type="button"
                  className="recommendation-modal__add"
                  onClick={(event) => handleAddToLibrary(cards[activeModalIndex], event)}
                  disabled={!getBookId(cards[activeModalIndex]) || addingIds.has(getBookId(cards[activeModalIndex])) || addedIds.has(getBookId(cards[activeModalIndex]))}
                >
                  {(() => {
                    const bookId = getBookId(cards[activeModalIndex]);
                    if (!bookId) {
                      return 'Unavailable';
                    }
                    if (addedIds.has(bookId)) {
                      return 'Added';
                    }
                    if (addingIds.has(bookId)) {
                      return 'Adding...';
                    }
                    return 'Add to Library';
                  })()}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </animated.div>
  );
};

export default RecommendationsPage;
