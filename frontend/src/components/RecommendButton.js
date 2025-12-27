import React, { useState } from 'react';
import { animated, useSpring } from '@react-spring/web';
import AnimatedBookIcon from './AnimatedBookIcon';
import './RecommendButton.css';

const RecommendButton = ({ onClick }) => {
  const [isHovered, setIsHovered] = useState(false);

  const buttonAnimation = useSpring({
    scale: isHovered ? 1.03 : 1,
    rotate: isHovered ? 1.5 : 0,
    y: isHovered ? -2 : 0,
    config: { tension: 220, friction: 26 }
  });

  const textAnimation = useSpring({
    letterSpacing: isHovered ? '0.2em' : '0.16em',
    config: { tension: 220, friction: 26 }
  });

  return (
    <animated.button
      className="recommend-button"
      onClick={onClick}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      style={{
        transform: buttonAnimation.scale.to(s => `translateY(${buttonAnimation.y.get()}px) scale(${s}) rotate(${buttonAnimation.rotate.get()}deg)`)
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
