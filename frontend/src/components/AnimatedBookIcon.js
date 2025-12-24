import React, { useState, useEffect } from 'react';
import { animated, useSpring } from '@react-spring/web';
import './AnimatedBookIcon.css';

const AnimatedBookIcon = ({ autoPlay = false, size = 40, trigger = false }) => {
  const [isAnimating, setIsAnimating] = useState(false);

  useEffect(() => {
    if (autoPlay || trigger) {
      setIsAnimating(true);
      const timer = setTimeout(() => {
        setIsAnimating(false);
      }, 2200);
      return () => clearTimeout(timer);
    }
  }, [autoPlay, trigger]);

  const bookAnimation = useSpring({
    transform: isAnimating ? 'rotateY(-30deg)' : 'rotateY(0deg)',
    config: { tension: 180, friction: 28 }
  });

  const pagesAnimation = useSpring({
    opacity: isAnimating ? 1 : 0,
    transform: isAnimating ? 'translateX(5px)' : 'translateX(0px)',
    config: { tension: 160, friction: 24 }
  });

  return (
    <div 
      className="animated-book-container"
      style={{ width: size, height: size }}
    >
      <animated.div className="book" style={bookAnimation}>
        <div className="book-cover book-cover-left">
          <div className="book-spine"></div>
        </div>
        {/* Animated pages */}
        <animated.div className="book-pages" style={pagesAnimation}>
          {[...Array(5)].map((_, i) => (
            <div 
              key={i} 
              className="page" 
              style={{ 
                animationDelay: `${i * 0.1}s`,
                transform: `translateZ(${i * 2}px)`
              }}
            >
              {/* Text lines */}
              <div className="text-line" style={{ width: '80%' }}></div>
              <div className="text-line" style={{ width: '70%' }}></div>
              <div className="text-line" style={{ width: '85%' }}></div>
              <div className="text-line" style={{ width: '65%' }}></div>
            </div>
          ))}
        </animated.div>
        <div className="book-cover book-cover-right"></div>
      </animated.div>
    </div>
  );
};

export default AnimatedBookIcon; 
