import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { animated, useSpring } from '@react-spring/web';
import './HomePage.css';

// Components
import SearchBar from '../components/SearchBar';
import BookShelf from '../components/BookShelf';
import AnimatedBookIcon from '../components/AnimatedBookIcon';
import LoadingSpinner from '../components/LoadingSpinner';
import RecommendButton from '../components/RecommendButton';
import BookModal from '../components/BookModal';

// Services
import { apiService } from '../services/apiService';

const HomePage = () => {
  const navigate = useNavigate();
  const [books, setBooks] = useState([]);
  const [loading, setLoading] = useState(true);
  const [stats, setStats] = useState({ total: 0, reading: 0, completed: 0 });
  const [showRecommendations, setShowRecommendations] = useState(false);
  const [showAddBookModal, setShowAddBookModal] = useState(false);
  const [selectedBook, setSelectedBook] = useState(null);
  const [bookAddedTrigger, setBookAddedTrigger] = useState(0);

  // Animation for page load
  const pageAnimation = useSpring({
    from: { opacity: 0, transform: 'translateY(30px)' },
    to: { opacity: 1, transform: 'translateY(0px)' },
    config: { tension: 280, friction: 60 }
  });

  useEffect(() => {
    loadDashboard();
  }, []);

  const loadDashboard = async () => {
    try {
      setLoading(true);
      const data = await apiService.getDashboard();
      setBooks(data.books);
      setStats({
        total: data.total_books,
        reading: data.reading_count,
        completed: data.completed_count
      });
    } catch (error) {
      console.error('Failed to load your books', error);
    } finally {
      setLoading(false);
    }
  };

  const handleSearch = (query, searchType) => {
    navigate('/search', { state: { query, searchType } });
  };

  const handleBookUpdate = async (bookId, updateData) => {
    try {
      const updatedBook = await apiService.updateBookProgress(bookId, updateData);
      setBooks(books.map(book => book.id === bookId ? updatedBook : book));
    } catch (error) {
      console.error('Failed to update progress', error);
      loadDashboard();
    }
  };

  const handleBookDelete = async (bookId) => {
    try {
      await apiService.deleteBook(bookId);
      // Optimistically update local state + stats
      const bookToDelete = books.find(b => b.id === bookId);
      const nextBooks = books.filter(book => book.id !== bookId);
      setBooks(nextBooks);
      setStats(prev => ({
        total: Math.max(0, prev.total - 1),
        reading: Math.max(0, prev.reading - (bookToDelete?.status.toLowerCase() === 'reading' ? 1 : 0)),
        completed: Math.max(0, prev.completed - (bookToDelete?.status.toLowerCase() === 'completed' ? 1 : 0))
      }));
    } catch (error) {
      console.error('Failed to remove book', error);
      loadDashboard();
    }
  };

  const handleRecommendClick = () => {
    if (books.length >= 3) {
      setShowRecommendations(true);
    }
  };

  const handleBookSelect = async (book) => {
    try {
      // Add book to library
      const response = await apiService.addBook({
        isbn: book.isbn,
        title: book.title,
        author: book.author
      });
      // Immediately show the modal for the newly added book
      setSelectedBook(response);
      setShowAddBookModal(true);
      // Reload dashboard to include new book
      loadDashboard();
      // Show book icon animation
      setBookAddedTrigger(prev => prev + 1);
    } catch (error) {
      if (error.response?.status === 400) {
        console.error('Book already in your library');
      } else {
        console.error('Failed to add book');
      }
    }
  };

  const handleModalUpdate = async (bookId, updateData) => {
    await handleBookUpdate(bookId, updateData);
    // Update the selected book if it's being shown
    if (selectedBook && selectedBook.id === bookId) {
      const updatedBook = books.find(b => b.id === bookId);
      setSelectedBook(updatedBook);
    }
  };

  return (
    <animated.div style={pageAnimation} className="home-page">
      <div className="container">
        <header className="home-header">
          <h1 className="app-title">
            <AnimatedBookIcon size={50} autoPlay trigger={bookAddedTrigger} />
            <span className="text-gradient">BookVe</span>
          </h1>
          <p className="app-subtitle">Track your reading journey</p>
        </header>

        <div className="search-section">
          <SearchBar 
            onSearch={handleSearch} 
            onBookSelect={handleBookSelect}
          />
          <div className="recommend-button-container">
            <RecommendButton onClick={handleRecommendClick} />
          </div>
        </div>

        <div className="stats-row">
          <div className="stat-card">
            <h3>{stats.total}</h3>
            <p>Total Books</p>
          </div>
          <div className="stat-card">
            <h3>{stats.reading}</h3>
            <p>Currently Reading</p>
          </div>
          <div className="stat-card">
            <h3>{stats.completed}</h3>
            <p>Completed</p>
          </div>
        </div>

        {loading ? (
          <LoadingSpinner />
        ) : (
          <BookShelf
            books={books}
            onUpdateBook={handleBookUpdate}
            onDeleteBook={handleBookDelete}
          />
        )}

        {showAddBookModal && selectedBook && (
          <BookModal
            book={selectedBook}
            onClose={() => {
              setShowAddBookModal(false);
              setSelectedBook(null);
            }}
            onUpdate={handleModalUpdate}
            onDelete={handleBookDelete}
          />
        )}
      </div>
    </animated.div>
  );
};

export default HomePage; 