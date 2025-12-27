import React, { useState, useRef, useEffect } from 'react';
import { animated, useSpring } from '@react-spring/web';
import './ProgressBar.css';

const ProgressBar = ({ progress, onProgressChange, interactive = true, triggerShine = false }) => {
  const [isDragging, setIsDragging] = useState(false);
  const [showShine, setShowShine] = useState(false);
  const [localProgress, setLocalProgress] = useState(progress);
  const progressBarRef = useRef(null);

  useEffect(() => {
    if (!isDragging) {
      setLocalProgress(progress);
    }
  }, [progress, isDragging]);

  useEffect(() => {
    if (triggerShine) {
      setShowShine(true);
      const timer = setTimeout(() => {
        setShowShine(false);
      }, 1000);
      return () => clearTimeout(timer);
    }
  }, [triggerShine]);

  // Only animate when not dragging
  const progressAnimation = useSpring({
    width: `${localProgress}%`,
    immediate: isDragging, // This makes it update immediately when dragging
    config: { tension: 180, friction: 28 }
  });

  const handleAnimation = useSpring({
    left: `${localProgress}%`,
    immediate: isDragging,
    config: { tension: 180, friction: 28 }
  });

  const glowAnimation = useSpring({
    opacity: isDragging ? 1 : 0.7,
    boxShadow: isDragging
      ? '0 0 16px rgba(105, 147, 221, 0.24)'
      : '0 0 10px rgba(105, 147, 221, 0.14)',
    config: { tension: 240, friction: 26 }
  });

  const handleProgressUpdate = (event) => {
    if (!interactive || !onProgressChange) return;

    const rect = progressBarRef.current.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const percentage = Math.max(0, Math.min(100, (x / rect.width) * 100));
    
    setLocalProgress(percentage);
    onProgressChange(percentage);
  };

  const handleMouseDown = (event) => {
    if (!interactive) return;
    event.preventDefault();
    setIsDragging(true);
    handleProgressUpdate(event);
  };

  const handleMouseMove = (event) => {
    if (isDragging) {
      handleProgressUpdate(event);
    }
  };

  const handleMouseUp = () => {
    if (isDragging) {
      setIsDragging(false);
    }
  };

  useEffect(() => {
    if (isDragging) {
      document.addEventListener('mousemove', handleMouseMove);
      document.addEventListener('mouseup', handleMouseUp);
      document.body.style.userSelect = 'none'; // Prevent text selection while dragging
      
      return () => {
        document.removeEventListener('mousemove', handleMouseMove);
        document.removeEventListener('mouseup', handleMouseUp);
        document.body.style.userSelect = '';
      };
    }
  }, [isDragging]);

  return (
    <div className="progress-bar-container">
      <div
        ref={progressBarRef}
        className={`progress-bar ${interactive ? 'interactive' : ''} ${isDragging ? 'dragging' : ''}`}
        onMouseDown={handleMouseDown}
      >
        <animated.div
          className="progress-fill"
          style={{
            ...progressAnimation,
            ...glowAnimation
          }}
        />
        
        
        {showShine && (
          <div className="progress-shine" />
        )}
      </div>
    </div>
  );
};

export default ProgressBar;
