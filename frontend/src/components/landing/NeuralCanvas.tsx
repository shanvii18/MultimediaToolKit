"use client";

import React, { useEffect, useRef } from "react";

type Particle = { x: number; y: number; vx: number; vy: number };

/**
 * Drifting points joined by lines when close, pushed away from the cursor; lines near the cursor glow.
 * Pure canvas, about 1 ms per frame for ~140 points. Stops when off screen or when the user prefers
 * reduced motion (then it draws one still frame).
 */
export function NeuralCanvas({ color = "#FF1F3D", className = "" }: { color?: string; className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = ref.current;
    const ctx = canvas?.getContext("2d");
    if (!canvas || !ctx) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let width = 0;
    let height = 0;
    let points: Particle[] = [];
    const mouse = { x: -9999, y: -9999 };
    let frame = 0;
    let visible = true;

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      width = canvas.width = Math.round(rect.width * dpr);
      height = canvas.height = Math.round(rect.height * dpr);
      const count = Math.min(140, Math.round(rect.width / 9));
      points = Array.from({ length: count }, () => ({
        x: Math.random() * width,
        y: Math.random() * height,
        vx: (Math.random() - 0.5) * 0.35 * dpr,
        vy: (Math.random() - 0.5) * 0.35 * dpr,
      }));
    };

    const alpha = (a: number) => Math.round(Math.max(0, Math.min(1, a)) * 255).toString(16).padStart(2, "0");

    const draw = () => {
      ctx.clearRect(0, 0, width, height);
      const reach = 130 * dpr;
      for (const p of points) {
        if (!still) {
          p.x += p.vx;
          p.y += p.vy;
          if (p.x < 0 || p.x > width) p.vx *= -1;
          if (p.y < 0 || p.y > height) p.vy *= -1;
          const dx = p.x - mouse.x;
          const dy = p.y - mouse.y;
          const d = Math.hypot(dx, dy);
          if (d > 0 && d < 160 * dpr) {
            p.x += (dx / d) * 1.2;
            p.y += (dy / d) * 1.2;
          }
        }
      }
      for (let i = 0; i < points.length; i++) {
        for (let j = i + 1; j < points.length; j++) {
          const a = points[i];
          const b = points[j];
          const d = Math.hypot(a.x - b.x, a.y - b.y);
          if (d >= reach) continue;
          const near = Math.hypot((a.x + b.x) / 2 - mouse.x, (a.y + b.y) / 2 - mouse.y) < 220 * dpr;
          ctx.strokeStyle = color + alpha((1 - d / reach) * (near ? 0.8 : 0.24));
          ctx.lineWidth = near ? 1.4 : 0.7;
          ctx.beginPath();
          ctx.moveTo(a.x, a.y);
          ctx.lineTo(b.x, b.y);
          ctx.stroke();
        }
      }
      ctx.fillStyle = color + "cc";
      for (const p of points) ctx.fillRect(p.x - 1.2 * dpr, p.y - 1.2 * dpr, 2.4 * dpr, 2.4 * dpr);
      if (!still && visible) frame = requestAnimationFrame(draw);
    };

    const onMove = (e: MouseEvent) => {
      const rect = canvas.getBoundingClientRect();
      mouse.x = (e.clientX - rect.left) * dpr;
      mouse.y = (e.clientY - rect.top) * dpr;
    };
    const observer = new IntersectionObserver(([entry]) => {
      const was = visible;
      visible = entry.isIntersecting;
      if (visible && !was && !still) frame = requestAnimationFrame(draw);
    });

    resize();
    draw();
    observer.observe(canvas);
    window.addEventListener("resize", resize);
    window.addEventListener("mousemove", onMove);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      window.removeEventListener("resize", resize);
      window.removeEventListener("mousemove", onMove);
    };
  }, [color]);

  return <canvas ref={ref} className={className} aria-hidden />;
}
