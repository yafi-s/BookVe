import React, { useEffect, useState } from 'react';
import { BrowserRouter as Router, Routes, Route } from 'react-router-dom';
import './styles/globals.css';
import './styles/App.css';

// Components
import HomePage from './pages/HomePage';
import BookSearch from './pages/BookSearch';
import RecommendationsPage from './pages/RecommendationsPage';
import LoadingSpinner from './components/LoadingSpinner';
import CursorTrailCanvas from './components/CursorTrailCanvas';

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

  const candleLights = [
    { left: '6%', bottom: '24%', width: '90px', height: '120px', delay: '0.2s' },
    { left: '15%', bottom: '18%', width: '75px', height: '110px', delay: '1.1s' },
    { left: '24%', bottom: '14%', width: '70px', height: '100px', delay: '1.9s' },
    { left: 'calc(36% - 31px)', bottom: '10%', width: '62px', height: '92px', delay: '0.6s' },
    { left: '28%', top: '22%', width: '70px', height: '95px', delay: '1.5s' },
    { left: '14%', top: '12%', width: '66px', height: '90px', delay: '2.3s' },
    { left: '36%', top: '16%', width: '64px', height: '92px', delay: '3.1s' },
    { right: '12%', bottom: '20%', width: '85px', height: '118px', delay: '0.8s' },
    { right: '5%', bottom: '26%', width: '70px', height: '105px', delay: '1.7s' },
    { right: '18%', bottom: '12%', width: '68px', height: '96px', delay: '2.2s' },
    { right: '30%', top: '18%', width: '72px', height: '102px', delay: '1.3s' },
    { right: '22%', top: '10%', width: '60px', height: '88px', delay: '2.7s' },
    { left: 'calc(50% - 29px)', bottom: '8%', width: '58px', height: '88px', delay: '2.8s' },
    { right: '44%', top: '6%', width: '58px', height: '82px', delay: '3.4s' }
  ];

  return (
    <Router>
      <div className="App">
        <div className="App__background" aria-hidden="true">
          <div className="starfield starfield--base" />
          <div className="starfield starfield--dense" />
          <div className="starfield starfield--spark" />
          <div className="bokeh-layer" />
          <div className="celestial-moon" />
          <div className="orbit-lines orbit-lines--left" />
          <div className="orbit-lines orbit-lines--right" />
          <div className="geometry-glyph geometry-glyph--left" />
          <div className="geometry-glyph geometry-glyph--right" />
          <div className="constellation constellation--top" />
          <div className="constellation constellation--right" />
          {candleLights.map((config, index) => (
            <div
              key={`ambient-light-${index}`}
              className="candle-glow"
              style={{
                '--glow-left': config.left ?? 'auto',
                '--glow-right': config.right ?? 'auto',
                '--glow-top': config.top ?? 'auto',
                '--glow-bottom': config.bottom ?? 'auto',
                '--glow-width': config.width,
                '--glow-height': config.height,
                '--glow-delay': config.delay
              }}
            />
          ))}
        </div>
        <CursorTrailCanvas />
        <div className="App__content">
          {/** Notifications removed per request */}
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/search" element={<BookSearch />} />
            <Route path="/recommendations" element={<RecommendationsPage />} />
          </Routes>
        </div>
      </div>
    </Router>
  );
}

export default App; 
