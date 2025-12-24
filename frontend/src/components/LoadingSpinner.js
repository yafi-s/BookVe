import React from 'react';
import { animated, useSpring } from '@react-spring/web';
import './LoadingSpinner.css';

const LoadingSpinner = ({ fullScreen = false, size = 'medium' }) => {
  const spinAnimation = useSpring({
    from: { transform: 'rotate(0deg)' },
    to: { transform: 'rotate(360deg)' },
    loop: true,
    config: { duration: 1400 }
  });

  const pulseAnimation = useSpring({
    from: { scale: 0.8, opacity: 0.5 },
    to: { scale: 1.2, opacity: 1 },
    loop: { reverse: true },
    config: { duration: 1200 }
  });

  return (
    <div className={`loading-spinner-container ${fullScreen ? 'fullscreen' : ''} ${size}`}>
      <animated.div style={spinAnimation} className="spinner-outer">
        <animated.div style={pulseAnimation} className="spinner-inner" />
      </animated.div>
      <p className="loading-text">Loading...</p>
    </div>
  );
};

export default LoadingSpinner; 
