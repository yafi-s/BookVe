import React, { useState, useEffect } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { animated, useSpring, useTransition } from '@react-spring/web';
import './BookSearch.css';

import LoadingSpinner from '../components/LoadingSpinner';
import SearchBar from '../components/SearchBar';
import BookModal from '../components/BookModal';
import { apiService } from '../services/apiService';

const BookSearch = () => {
  const location = useLocation();
  const navigate = useNavigate();
  const [searchResults, setSearchResults] = useState([]);
  const [loading, setLoading] = useState(false);
  const [addingBookId, setAddingBookId] = useState(null);
  const [selectedBook, setSelectedBook] = useState(null);
  const [showModal, setShowModal] = useState(false);

  // Get initial search query from navigation state
  const initialQuery = location.state?.query || '';
  const initialSearchType = location.state?.searchType || 'all';

  // Page animation
  const pageAnimation = useSpring({
    from: { opacity: 0, transform: 'translateY(30px)' },
    to: { opacity: 1, transform: 'translateY(0px)' },
    config: { tension: 220, friction: 30 }
  });

  // Results animation
  const resultsTransition = useTransition(searchResults, {
    keys: result => result.isbn,
    from: { opacity: 0, transform: 'translateY(20px)' },
    enter: { opacity: 1, transform: 'translateY(0px)' },
    leave: { opacity: 0, transform: 'translateY(-20px)' },
    trail: 60,
    config: { tension: 200, friction: 26 }
  });

  useEffect(() => {
    if (initialQuery) {
      performSearch(initialQuery, initialSearchType);
    }
  }, []);

  const performSearch = async (query, searchType) => {
    try {
      setLoading(true);
      const results = await apiService.searchBooks(query, searchType, true); // Include webnovels for consistency
      setSearchResults(results);
      
      // silent on empty results
    } catch (error) {
      console.error('Search failed. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const handleSearch = (query, searchType) => {
    performSearch(query, searchType);
  };

  const handleAddBook = async (book) => {
    try {
      setAddingBookId(book.isbn);
      // Add the book first
      const addedBook = await apiService.addBook({
        isbn: book.isbn,
        title: book.title,
        author: book.author
      });
      
      // no toast
      
      // Navigate to homepage and open modal there
      navigate('/', { state: { showBookModal: true, selectedBook: addedBook } });
    } catch (error) {
      console.error('Failed to add book:', error);
      if (error.response?.status === 401) {
        console.error('Session expired. Please refresh the page.');
      } else if (error.response?.status === 400) {
        console.error('Book already in your library');
      } else {
        console.error('Failed to add book. Please try again.');
      }
    } finally {
      setAddingBookId(null);
    }
  };

  const handleBookClick = async (book) => {
    try {
      // Add the book to library first
      const addedBook = await apiService.addBook({
        isbn: book.isbn,
        title: book.title,
        author: book.author
      });
      
      // Navigate to homepage and open modal for the added book
      navigate('/', { state: { showBookModal: true, selectedBook: addedBook } });
    } catch (error) {
      if (error.response?.status === 400) {
        // Book already exists, just open modal
        setSelectedBook(book);
        setShowModal(true);
      }
    }
  };

  const showProgressPrompt = (book) => {
    return new Promise((resolve) => {
      const modal = document.createElement('div');
      modal.className = 'progress-prompt-modal';
      modal.innerHTML = `
        <div class="progress-prompt">
          <h3>What page/chapter are you on?</h3>
          <p class="book-title">${book.title}</p>
          <input 
            type="range" 
            min="0" 
            max="${book.total_pages || 1000}" 
            value="0" 
            class="progress-slider"
            id="progress-input"
          />
          <div class="progress-display">
            <span id="current-progress">0</span> / ${book.total_pages || 1000} ${book.is_webnovel ? 'chapters' : 'pages'}
          </div>
          <div class="progress-prompt-buttons">
            <button onclick="window.resolveProgress(null)" class="cancel-btn">Cancel</button>
            <button onclick="window.resolveProgress(document.getElementById('progress-input').value)" class="confirm-btn">Add Book</button>
          </div>
        </div>
      `;
      
      document.body.appendChild(modal);
      
      // Add event listener for slider
      const slider = modal.querySelector('#progress-input');
      const display = modal.querySelector('#current-progress');
      slider.addEventListener('input', (e) => {
        display.textContent = e.target.value;
      });
      
      // Set up resolution function
      window.resolveProgress = (value) => {
        document.body.removeChild(modal);
        resolve(value ? parseInt(value) : 0);
        delete window.resolveProgress;
      };
      
      // Animate modal entrance
      requestAnimationFrame(() => {
        modal.classList.add('show');
      });
    });
  };

  return (
    <animated.div style={pageAnimation} className="search-page">
      <div className="container">
        <header className="search-hero">
          <button onClick={() => navigate('/')} className="back-button">
            <svg width="24" height="24" viewBox="0 0 24 24" fill="none">
              <path d="M19 12H5M5 12l7 7m-7-7l7-7" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"/>
            </svg>
            Back to Library
          </button>
          <div className="search-hero__text">
            <p className="search-hero__eyebrow">Explore the cosmos</p>
            <h1>Find your next chapter</h1>
            <p className="search-hero__subtitle">
              Search titles, authors, or genres and let BookVe map the stars.
            </p>
          </div>
        </header>

        <div className="search-panel">
          <SearchBar onSearch={handleSearch} onBookSelect={handleBookClick} />
        </div>

        {loading && (
          <div className="loading-container">
            <LoadingSpinner />
          </div>
        )}

        {!loading && searchResults.length > 0 && (
          <div className="search-results">
            <h2 className="results-count">{searchResults.length} books found</h2>
            <div className="results-grid">
              {resultsTransition((style, book) => (
                <animated.div 
                  style={style} 
                  className="search-result-card"
                  onClick={() => handleBookClick(book)}
                >
                  <div className="result-cover-container">
                    {book.cover_image_url ? (
                      <img
                        src={book.cover_image_url}
                        alt={book.title}
                        className={`result-cover${book.is_webnovel ? ' webnovel' : ''}`}
                      />
                    ) : (
                      <div className="result-cover-placeholder">
                        <span>{book.title.charAt(0)}</span>
                      </div>
                    )}
                    {book.is_webnovel && (
                      <span className="webnovel-indicator">WebNovel</span>
                    )}
                  </div>
                  
                  <div className="result-info">
                    <h3 title={book.title}>{book.title}</h3>
                    <p className="result-author">{book.author}</p>
                    {book.total_pages > 0 && (
                      <p className="result-pages">
                        {book.total_pages} {book.is_webnovel ? 'chapters' : 'pages'}
                      </p>
                    )}
                    {book.rating && (
                      <p className="result-rating">Rating: {book.rating}</p>
                    )}
                  </div>
                  
                  <button
                    className="add-book-button"
                    onClick={(e) => {
                      e.stopPropagation(); // Prevent card click
                      handleAddBook(book);
                    }}
                    disabled={addingBookId === book.isbn}
                  >
                    {addingBookId === book.isbn ? (
                      <LoadingSpinner size="small" />
                    ) : (
                      <>
                        <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
                          <path d="M10 5v10m-5-5h10" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/>
                        </svg>
                        Add to Library
                      </>
                    )}
                  </button>
                </animated.div>
              ))}
            </div>
          </div>
        )}

        {showModal && selectedBook && (
          <BookModal
            book={selectedBook}
            onClose={() => {
              setShowModal(false);
              setSelectedBook(null);
            }}
            onUpdate={(bookId, updateData) => {
              // Handle updates if needed
              console.log('Book updated:', bookId, updateData);
            }}
            onDelete={(bookId) => {
              // Handle deletion if needed
              console.log('Book deleted:', bookId);
            }}
          />
        )}
      </div>
    </animated.div>
  );
};

export default BookSearch; 
