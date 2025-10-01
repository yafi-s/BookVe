import React, { useState } from 'react';
import { animated, useSpring } from '@react-spring/web';
import AnimatedBookIcon from './AnimatedBookIcon';
import './RecommendButton.css';

const RecommendButton = ({ onClick }) => {
  const [isHovered, setIsHovered] = useState(false);

  const buttonAnimation = useSpring({
    scale: isHovered ? 1.1 : 1,
    rotate: isHovered ? 5 : 0,
    config: { tension: 300, friction: 20 }
  });

  const textAnimation = useSpring({
    letterSpacing: isHovered ? '2px' : '1px',
    config: { tension: 300, friction: 20 }
  });

  return (
    <animated.button
      className="recommend-button"
      onClick={onClick}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      style={{
        transform: buttonAnimation.scale.to(s => `scale(${s}) rotate(${buttonAnimation.rotate.get()}deg)`)
      }}
    >
      <AnimatedBookIcon size={30} />
      <animated.span style={textAnimation}>
        Recommend Me
      </animated.span>
    </animated.button>
  );
};

export default RecommendButton; 