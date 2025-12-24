import React from 'react';
import { animated, useSpring } from '@react-spring/web';
import AnimatedBookIcon from './AnimatedBookIcon';
import './EmptyState.css';

const EmptyState = () => {
  const fadeInAnimation = useSpring({
    from: { opacity: 0, transform: 'translateY(20px)' },
    to: { opacity: 1, transform: 'translateY(0px)' },
    config: { tension: 220, friction: 30 }
  });

  const floatAnimation = useSpring({
    from: { transform: 'translateY(0px)' },
    to: { transform: 'translateY(-10px)' },
    loop: { reverse: true },
    config: { duration: 2600 }
  });

  return (
    <animated.div style={fadeInAnimation} className="empty-state">
      <animated.div style={floatAnimation}>
        <AnimatedBookIcon size={100} autoPlay />
      </animated.div>
      <h2>Your bookshelf is empty</h2>
      <p>Start by searching for a book using the search bar above</p>
      <div className="empty-state-tips">
        <div className="tip">
          <span className="tip-icon">01</span>
          <span>Search by ISBN for exact matches</span>
        </div>
        <div className="tip">
          <span className="tip-icon">02</span>
          <span>Search by author name</span>
        </div>
        <div className="tip">
          <span className="tip-icon">03</span>
          <span>Search by book title</span>
        </div>
      </div>
    </animated.div>
  );
};

export default EmptyState;
