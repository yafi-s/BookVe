import React, { useState, useRef, useEffect } from 'react';
import { animated, useSpring } from '@react-spring/web';
import { debounce } from 'lodash';
import './SearchBar.css';

import { apiService } from '../services/apiService';

const SearchBar = ({ onSearch, onBookSelect }) => {
  const [query, setQuery] = useState('');
  const [searchType, setSearchType] = useState('all');
  const [suggestions, setSuggestions] = useState([]);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [loading, setLoading] = useState(false);
  const [isFocused, setIsFocused] = useState(false);
  const searchRef = useRef(null);

  // Animation for search bar
  const searchBarAnimation = useSpring({
    scale: isFocused ? 1.035 : showSuggestions ? 1.01 : 1,
    opacity: isFocused ? 1 : 0.98,
    config: { tension: 90, friction: 32, mass: 1.1 }
  });

  // Detect search type from query (fallback to 'all' so Google results appear)
  useEffect(() => {
    if (query.match(/^\d{10,13}$/)) {
      setSearchType('isbn');
    } else if (query.toLowerCase().includes('by ')) {
      setSearchType('author');
    } else {
      setSearchType('all');
    }
  }, [query]);

  // Fast predictive search for dropdown (limit 10)
  const debouncedPredictiveSearch = useRef(
    debounce(async (searchQuery) => {
      if (searchQuery.length < 2) {
        setSuggestions([]);
        return;
      }

      try {
        setLoading(true);
        const results = await apiService.predictiveSearch(searchQuery,10);
        setSuggestions(results);
      } catch (error) {
        console.error('Predictive search error:', error);
        setSuggestions([]);
      } finally {
        setLoading(false);
      }
    }, 200)
  ).current;

  const handleInputChange = (e) => {
    const value = e.target.value;
    setQuery(value);
    setShowSuggestions(true);
    debouncedPredictiveSearch(value);
  };

  const handleInputFocus = () => {
    setIsFocused(true);
    if (query.length >= 2) {
      setShowSuggestions(true);
    }
  };

  const handleInputBlur = () => {
    setTimeout(() => {
      if (!isFocused) {
        setShowSuggestions(false);
      }
    }, 200);
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    if (query.trim()) {
      onSearch(query, searchType);
      setShowSuggestions(false);
    }
  };

  const handleSuggestionClick = (book) => {
    console.log('Suggestion clicked:', book);
    setQuery('');
    setShowSuggestions(false);
    setIsFocused(false);
    if (onBookSelect) {
      console.log('Calling onBookSelect with book:', book);
      onBookSelect(book);
    } else {
      console.log('onBookSelect is not provided');
    }
  };

  useEffect(() => {
    const handleClickOutside = (event) => {
      if (searchRef.current && !searchRef.current.contains(event.target)) {
        setShowSuggestions(false);
        setIsFocused(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  useEffect(() => {
    document.body.classList.toggle('search-focused', isFocused);
    return () => document.body.classList.remove('search-focused');
  }, [isFocused]);

  const getSourceBadge = (book) => {
    if (book.source === 'anilist') {
      return <span className="webnovel-badge anilist-badge">Light Novel</span>;
    }
    if (book.source === 'novgo_scrape') {
      return <span className="webnovel-badge novgo-badge">WebNovel</span>;
    }
    return null;
  };

  const shouldShowSuggestions = showSuggestions && query.length >= 2 && (isFocused || loading);

  return (
    <animated.div 
      ref={searchRef}
      style={{
        opacity: searchBarAnimation.opacity,
        transform: searchBarAnimation.scale.to(s =>
          isFocused ? `translate3d(-50%, -50%, 0) scale(${s})` : `translate3d(0, 0, 0) scale(${s})`
        )
      }}
      className={`search-bar-container${isFocused ? ' search-bar-container--focused' : ''}`}
    >
      <form onSubmit={handleSubmit} className="search-form">
        <input
          type="text"
          value={query}
          onChange={handleInputChange}
          onFocus={handleInputFocus}
          onBlur={handleInputBlur}
          placeholder="Search books, light novels, webnovels..."
          className="search-input"
        />
        <button type="submit" className="search-button">
          <svg width="20" height="20" viewBox="0 0 20 20" fill="none">
            <path 
              d="M9 17A8 8 0 1 0 9 1a8 8 0 0 0 0 16zM19 19l-4.35-4.35" 
              stroke="currentColor" 
              strokeWidth="2" 
              strokeLinecap="round" 
              strokeLinejoin="round"
            />
          </svg>
        </button>
      </form>

      {shouldShowSuggestions && (
        <div className="suggestions-dropdown">
          {loading ? (
            <div className="suggestion-item loading">
              <div className="suggestion-loading-skeleton" />
            </div>
          ) : suggestions.length > 0 ? (
            suggestions.map((book, index) => (
              <div
                key={book.isbn}
                className="suggestion-item"
                onClick={() => handleSuggestionClick(book)}
                style={{ animationDelay: `${index * 50}ms` }}
              >
                {book.cover_image_url && (
                  <img 
                    src={book.cover_image_url} 
                    alt={book.title}
                    className="suggestion-cover"
                  />
                )}
                <div className="suggestion-info">
                  <h4>{book.title}</h4>
                  <p>{book.author}</p>
                  {getSourceBadge(book)}
                  {book.rating && (
                    <span className="rating-badge">Rating: {book.rating}</span>
                  )}
                </div>
              </div>
            ))
          ) : query.length >= 2 ? (
            <div className="suggestion-item no-results">
              No books found
            </div>
          ) : null}
        </div>
      )}
    </animated.div>
  );
};

export default SearchBar; 
