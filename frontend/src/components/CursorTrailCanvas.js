import React, { useEffect, useRef } from 'react';
import './CursorTrailCanvas.css';

const CursorTrailCanvas = () => {
  const canvasRef = useRef(null);
  const rafRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;

    const prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
    if (prefersReduced && prefersReduced.matches) {
      return undefined;
    }

    const ctx = canvas.getContext('2d', { alpha: true });
    if (!ctx) return undefined;

    const DPR = () => Math.max(1, Math.min(2, window.devicePixelRatio || 1));
    let width = window.innerWidth;
    let height = window.innerHeight;

    const resize = () => {
      width = window.innerWidth;
      height = window.innerHeight;
      const dpr = DPR();
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    const pointer = { x: width * 0.5, y: height * 0.5, vx: 0, vy: 0 };
    const target = { x: pointer.x, y: pointer.y };

    const stars = [];
    const MAX_STARS = 260;

    const rand = (min, max) => Math.random() * (max - min) + min;
    const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

    const spawnStar = (x, y, intensity = 1) => {
      if (stars.length > MAX_STARS) {
        stars.splice(0, stars.length - MAX_STARS);
      }

      const speed = rand(0.4, 2.0) * intensity;
      const angle = rand(0, Math.PI * 2);
      const size = rand(2.2, 5.6) * (0.7 + intensity * 0.25);

      stars.push({
        x,
        y,
        vx: Math.cos(angle) * speed + rand(-0.25, 0.25),
        vy: Math.sin(angle) * speed + rand(-0.25, 0.25),
        r: size,
        rot: rand(0, Math.PI * 2),
        rotSpd: rand(-0.12, 0.12),
        life: rand(28, 54),
        age: 0,
        tw: rand(0.6, 1.25),
        drag: rand(0.88, 0.94)
      });
    };

    const drawStar = (cx, cy, outerR, innerR, points, rotation) => {
      ctx.beginPath();
      const step = Math.PI / points;
      for (let i = 0; i < points * 2; i += 1) {
        const r = i % 2 === 0 ? outerR : innerR;
        const a = i * step + rotation;
        ctx.lineTo(cx + Math.cos(a) * r, cy + Math.sin(a) * r);
      }
      ctx.closePath();
    };

    const spring = {
      stiffness: 0.12,
      damping: 0.72,
      maxStep: 36
    };

    let lastEmitX = pointer.x;
    let lastEmitY = pointer.y;

    const handlePointerMove = (event) => {
      if (event.pointerType === 'touch') return;
      target.x = event.clientX;
      target.y = event.clientY;
    };

    const handlePointerDown = (event) => {
      if (event.pointerType === 'touch') return;
      for (let i = 0; i < 18; i += 1) {
        spawnStar(pointer.x, pointer.y, 1.5);
      }
    };

    const tick = () => {
      ctx.clearRect(0, 0, width, height);

      const dx = target.x - pointer.x;
      const dy = target.y - pointer.y;

      pointer.vx += dx * spring.stiffness;
      pointer.vy += dy * spring.stiffness;

      pointer.vx *= spring.damping;
      pointer.vy *= spring.damping;

      const stepX = clamp(pointer.vx, -spring.maxStep, spring.maxStep);
      const stepY = clamp(pointer.vy, -spring.maxStep, spring.maxStep);

      pointer.x += stepX;
      pointer.y += stepY;

      const mdx = pointer.x - lastEmitX;
      const mdy = pointer.y - lastEmitY;
      const dist = Math.hypot(mdx, mdy);

      if (dist > 0.1) {
        const count = Math.floor(dist / 5);
        const intensity = clamp(dist / 18, 0.8, 2.2);

        for (let i = 0; i < count; i += 1) {
          const t = (i + 1) / (count + 1);
          spawnStar(lastEmitX + mdx * t, lastEmitY + mdy * t, intensity);
        }
        lastEmitX = pointer.x;
        lastEmitY = pointer.y;
      }

      ctx.save();
      ctx.globalCompositeOperation = 'lighter';

      const coreGlow = ctx.createRadialGradient(pointer.x, pointer.y, 0, pointer.x, pointer.y, 26);
      coreGlow.addColorStop(0, 'rgba(140, 210, 255, 0.32)');
      coreGlow.addColorStop(0.45, 'rgba(120, 200, 255, 0.12)');
      coreGlow.addColorStop(1, 'rgba(120, 200, 255, 0)');
      ctx.fillStyle = coreGlow;
      ctx.fillRect(pointer.x - 26, pointer.y - 26, 52, 52);

      ctx.fillStyle = 'rgba(170, 235, 255, 0.72)';
      ctx.beginPath();
      ctx.arc(pointer.x, pointer.y, 5.2, 0, Math.PI * 2);
      ctx.closePath();
      ctx.fill();
      ctx.restore();

      ctx.save();
      ctx.globalCompositeOperation = 'lighter';

      for (let i = stars.length - 1; i >= 0; i -= 1) {
        const star = stars[i];
        star.age += 1;

        star.vx *= star.drag;
        star.vy *= star.drag;
        star.x += star.vx;
        star.y += star.vy;
        star.rot += star.rotSpd;

        const t = star.age / star.life;
        const fade = 1 - t;
        const twinkle = 0.65 + 0.35 * Math.sin(star.age * 0.25 * star.tw);
        const alpha = fade * twinkle;

        const g = ctx.createRadialGradient(star.x, star.y, 0, star.x, star.y, star.r * 3.2);
        g.addColorStop(0, `rgba(140, 210, 255, ${0.18 * alpha})`);
        g.addColorStop(0.5, `rgba(120, 200, 255, ${0.08 * alpha})`);
        g.addColorStop(1, 'rgba(120, 200, 255, 0)');
        ctx.fillStyle = g;
        ctx.fillRect(star.x - star.r * 3.2, star.y - star.r * 3.2, star.r * 6.4, star.r * 6.4);

        ctx.fillStyle = `rgba(170, 235, 255, ${0.75 * alpha})`;
        drawStar(star.x, star.y, star.r, star.r * 0.45, 5, star.rot);
        ctx.fill();

        if (star.age >= star.life) stars.splice(i, 1);
      }
      ctx.restore();

      rafRef.current = requestAnimationFrame(tick);
    };

    resize();
    for (let i = 0; i < 20; i += 1) {
      spawnStar(pointer.x + rand(-30, 30), pointer.y + rand(-30, 30), 1.2);
    }

    rafRef.current = requestAnimationFrame(tick);

    window.addEventListener('resize', resize, { passive: true });
    window.addEventListener('pointermove', handlePointerMove, { passive: true });
    window.addEventListener('pointerdown', handlePointerDown, { passive: true });

    return () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      window.removeEventListener('resize', resize);
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerdown', handlePointerDown);
    };
  }, []);

  return <canvas ref={canvasRef} className="cursor-trail" aria-hidden="true" />;
};

export default CursorTrailCanvas;
