import React, { useEffect, useRef } from "react";
import * as THREE from "three";

const FOG_CONFIG = {
  puffCount: 18,
  baseOpacity: 0.6,
  minScale: 0.55,
  maxScale: 1.7,
  minSpeed: 5,
  maxSpeed: 16,
  minHeight: 0.04,
  maxHeight: 0.42
};

const createFogTexture = () => {
  const size = 256;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");

  const drawPuff = (radius, opacity, offsetX = 0, offsetY = 0) => {
    const centerX = size / 2 + offsetX;
    const centerY = size / 2 + offsetY;
    const gradient = ctx.createRadialGradient(centerX, centerY, radius * 0.08, centerX, centerY, radius);
    gradient.addColorStop(0, `rgba(122, 150, 192, ${opacity})`);
    gradient.addColorStop(0.35, `rgba(78, 108, 156, ${opacity * 0.92})`);
    gradient.addColorStop(0.7, `rgba(32, 40, 62, ${opacity * 0.68})`);
    gradient.addColorStop(1, "rgba(8, 10, 20, 0)");

    ctx.globalCompositeOperation = "lighter";
    ctx.fillStyle = gradient;
    ctx.beginPath();
    ctx.arc(centerX, centerY, radius, 0, Math.PI * 2);
    ctx.fill();
  };

  ctx.clearRect(0, 0, size, size);
  drawPuff(size * 0.52, 0.64);
  drawPuff(size * 0.36, 0.48, size * -0.08, size * 0.06);
  drawPuff(size * 0.4, 0.4, size * 0.12, size * -0.05);
  drawPuff(size * 0.62, 0.28);

  const texture = new THREE.CanvasTexture(canvas);
  texture.minFilter = THREE.LinearFilter;
  texture.magFilter = THREE.LinearFilter;
  texture.wrapS = THREE.ClampToEdgeWrapping;
  texture.wrapT = THREE.ClampToEdgeWrapping;
  return texture;
};

const FogCanvas = () => {
  const mountRef = useRef(null);

  useEffect(() => {
    const mountElement = mountRef.current;
    if (!mountElement) {
      return undefined;
    }

    const renderer = new THREE.WebGLRenderer({
      alpha: true,
      antialias: true
    });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    mountElement.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.OrthographicCamera();

    const fogTexture = createFogTexture();
    const fogSprites = [];

    const createFogSprite = () => {
      const sprite = new THREE.Sprite(
        new THREE.SpriteMaterial({
          map: fogTexture,
          transparent: true,
          opacity: FOG_CONFIG.baseOpacity,
          depthWrite: false,
          depthTest: false,
          color: new THREE.Color(0.28, 0.42, 0.58)
        })
      );

      scene.add(sprite);
      return {
        sprite,
        speed: THREE.MathUtils.randFloat(FOG_CONFIG.minSpeed, FOG_CONFIG.maxSpeed),
        verticalSpeed: THREE.MathUtils.randFloat(0.35, 0.75),
        scale: THREE.MathUtils.randFloat(FOG_CONFIG.minScale, FOG_CONFIG.maxScale),
        horizontalOffset: Math.random(),
        verticalOffset: Math.random(),
        fadeOffset: Math.random(),
        loopLength: 0,
        baseX: 0,
        baseY: 0,
        sideBias: Math.random() < 0.4 ? (Math.random() < 0.5 ? -1 : 1) : 0
      };
    };

    for (let i = 0; i < FOG_CONFIG.puffCount; i += 1) {
      fogSprites.push(createFogSprite());
    }

    let animationFrameId = null;
    const clock = new THREE.Clock();
    clock.start();

    const renderFrame = () => {
      renderer.render(scene, camera);
    };

    const setSize = () => {
      const width = mountElement.clientWidth;
      const height = mountElement.clientHeight;

      renderer.setSize(width, height);

      camera.left = -width / 2;
      camera.right = width / 2;
      camera.top = height / 2;
      camera.bottom = -height / 2;
      camera.near = -10;
      camera.far = 10;
      camera.position.set(0, 0, 5);
      camera.updateProjectionMatrix();

      const bottomY = -height / 2;
      const layerHeight = height * 0.4;
      const xRange = width + width * 0.65;
      const baseX = -width / 2 - width * 0.325;

      fogSprites.forEach((entry) => {
        const {
          sprite, scale, verticalOffset, fadeOffset, sideBias
        } = entry;

        if (sideBias !== 0) {
          entry.loopLength = width * 0.22;
          const inset = width * 0.14;
          entry.baseX = sideBias < 0 ? -width / 2 + inset : width / 2 - inset;
          entry.baseY = bottomY + layerHeight * (0.42 + verticalOffset * 0.45);
          sprite.scale.set(width * 0.48 * scale, layerHeight * 1.9 * scale, 1);
        } else {
          entry.loopLength = xRange;
          entry.baseX = baseX;
          entry.baseY = bottomY + layerHeight * THREE.MathUtils.lerp(FOG_CONFIG.minHeight, FOG_CONFIG.maxHeight, verticalOffset);
          sprite.scale.set(width * 0.64 * scale, layerHeight * 1.6 * scale, 1);
        }

        sprite.position.set(entry.baseX + entry.loopLength * entry.horizontalOffset, entry.baseY, 0.5);
        sprite.material.opacity = FOG_CONFIG.baseOpacity * THREE.MathUtils.lerp(0.88, 1.12, fadeOffset);
        sprite.renderOrder = sideBias !== 0 ? 7 : 5;
      });

      renderFrame();
    };

    const resizeObserver = new ResizeObserver(setSize);
    resizeObserver.observe(mountElement);
    setSize();

    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    let shouldAnimate = !motionQuery.matches;
    let cachedWidth = mountElement.clientWidth;

    const animate = () => {
      if (!shouldAnimate) {
        animationFrameId = null;
        return;
      }

      const delta = clock.getDelta();
      const elapsed = clock.elapsedTime;
      const width = mountElement.clientWidth;

      if (width !== cachedWidth) {
        cachedWidth = width;
        setSize();
      }

      fogSprites.forEach((entry) => {
        const {
          sprite, speed, verticalSpeed, loopLength, baseX, baseY, fadeOffset, sideBias
        } = entry;

        let x = baseX;
        let y = baseY;

        if (sideBias !== 0) {
          const lateralDrift = Math.sin((elapsed * 0.28) + fadeOffset * Math.PI) * width * 0.05;
          x = baseX + lateralDrift;
          y =
            baseY +
            Math.sin((elapsed * (verticalSpeed + 0.15)) + fadeOffset * Math.PI * 2) * (sprite.scale.y * 0.12) +
            Math.cos((elapsed * 0.35) + fadeOffset * Math.PI) * (sprite.scale.y * 0.035);
        } else {
          entry.horizontalOffset = (entry.horizontalOffset + (speed * delta) / (Math.max(loopLength, 1))) % 1;
          x = baseX + loopLength * entry.horizontalOffset;
          y =
            baseY +
            Math.sin((elapsed * verticalSpeed) + fadeOffset * Math.PI * 2) * (sprite.scale.y * 0.08) +
            Math.cos((elapsed * 0.25) + fadeOffset * Math.PI) * (sprite.scale.y * 0.02);
        }

        sprite.position.set(x, y, 0.5);
      });

      renderFrame();
      animationFrameId = requestAnimationFrame(animate);
    };

    if (shouldAnimate) {
      animate();
    } else {
      clock.stop();
      renderFrame();
    }

    const handleMotionChange = (event) => {
      shouldAnimate = !event.matches;

      if (!shouldAnimate) {
        clock.stop();
        if (animationFrameId) {
          cancelAnimationFrame(animationFrameId);
          animationFrameId = null;
        }
        renderFrame();
      } else if (!animationFrameId) {
        clock.start();
        animate();
      }
    };

    motionQuery.addEventListener("change", handleMotionChange);

    return () => {
      if (animationFrameId) {
        cancelAnimationFrame(animationFrameId);
      }
      resizeObserver.disconnect();
      motionQuery.removeEventListener("change", handleMotionChange);
      fogSprites.forEach(({ sprite }) => {
        sprite.material.dispose();
        scene.remove(sprite);
      });
      fogTexture.dispose();
      renderer.dispose();
      if (renderer.domElement.parentNode) {
        renderer.domElement.parentNode.removeChild(renderer.domElement);
      }
    };
  }, []);

  return <div className="fog-canvas" ref={mountRef} />;
};

export default FogCanvas;
