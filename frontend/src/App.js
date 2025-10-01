import React, { useEffect, useState } from 'react';
import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import { Toaster } from 'react-hot-toast';
import './styles/globals.css';
import './styles/App.css';

// Components
import HomePage from './pages/HomePage';
import BookSearch from './pages/BookSearch';
import LoadingSpinner from './components/LoadingSpinner';

// Services
import { sessionService } from './services/sessionService';

function App() {
  const [isLoading, setIsLoading] = useState(true);
  const [sessionId, setSessionId] = useState(null);

  useEffect(() => {
    const initializeSession = async () => {
      try {
        const session = await sessionService.getOrCreateSession();
        setSessionId(session);
      } catch (error) {
        console.error('Failed to initialize session:', error);
      } finally {
        setIsLoading(false);
      }
    };

    initializeSession();
  }, []);

  if (isLoading) {
    return <LoadingSpinner fullScreen />;
  }

  return (
    <Router>
      <div className="App">
        <Toaster
          position="top-center"
          toastOptions={{
            duration: 4000,
            style: {
              background: 'var(--color-dark-gray)',
              color: 'var(--color-off-white)',
              border: '1px solid var(--color-red)',
            },
          }}
        />
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/search" element={<BookSearch />} />
        </Routes>
      </div>
    </Router>
  );
}

export default App; 