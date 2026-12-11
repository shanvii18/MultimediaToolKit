"use client";

import React from "react";
import Link from "next/link";
import { FORMATS, PAIR_LABELS, pairOf } from "./conversions";

const VIEW = 560;
const C = VIEW / 2;
const RING = 205;

const position = (i: number) => {
  const a = -Math.PI / 2 + (i * 2 * Math.PI) / FORMATS.length;
  return { x: C + RING * Math.cos(a), y: C + RING * Math.sin(a) };
};

/**
 * The "core": rotating rings around a pulsing centre, the five formats as hexagons on the outer ring,
 * and a beam from the active conversion's source to its target, through the core. Hexagons and the beam
 * are links to the conversions.
 */
export function CoreHero({ activeId }: { activeId: string }) {
  const [from, to] = pairOf(activeId);
  const p = position(FORMATS.indexOf(from));
  const q = position(FORMATS.indexOf(to));
  const beam = `M ${p.x.toFixed(1)} ${p.y.toFixed(1)} Q ${C} ${C} ${q.x.toFixed(1)} ${q.y.toFixed(1)}`;

  return (
    <div className="relative w-full max-w-[560px] aspect-square mx-auto select-none">
      <svg viewBox={`0 0 ${VIEW} ${VIEW}`} className="absolute inset-0 w-full h-full overflow-visible" aria-hidden>
        <g style={{ transformOrigin: "50% 50%", animation: "core-spin 40s linear infinite" }}>
          <circle cx={C} cy={C} r={270} fill="none" stroke="#FF1F3D" strokeOpacity={0.25} strokeDasharray="2 10" />
          <circle cx={C} cy={C} r={255} fill="none" stroke="#FF1F3D" strokeOpacity={0.5} strokeDasharray="60 400" />
        </g>
        <g style={{ transformOrigin: "50% 50%", animation: "core-spin 22s linear infinite reverse" }}>
          <circle cx={C} cy={C} r={RING} fill="none" stroke="#FF1F3D" strokeOpacity={0.18} />
          <circle
            cx={C}
            cy={C}
            r={RING}
            fill="none"
            stroke="#FF1F3D"
            strokeWidth={3}
            strokeDasharray="120 1170"
            style={{ filter: "drop-shadow(0 0 6px #FF1F3D)" }}
          />
        </g>
        <g style={{ transformOrigin: "50% 50%", animation: "core-spin 9s linear infinite" }}>
          <circle cx={C} cy={C} r={110} fill="none" stroke="#FF1F3D" strokeOpacity={0.45} strokeDasharray="1 6" />
          <path d="M280 165 L280 180 M395 280 L380 280 M280 395 L280 380 M165 280 L180 280" stroke="#FF1F3D" strokeWidth={2} />
        </g>

        <path
          key={activeId}
          id="core-beam"
          d={beam}
          fill="none"
          stroke="#FF1F3D"
          strokeWidth={2.5}
          strokeDasharray="6 6"
          style={{ filter: "drop-shadow(0 0 8px #FF1F3D)" }}
        >
          <animate attributeName="stroke-dashoffset" from="24" to="0" dur="0.5s" repeatCount="indefinite" />
        </path>
        {[0, 0.35, 0.7].map((delay) => (
          <circle key={`${activeId}-${delay}`} r={5} fill="#fff" style={{ filter: "drop-shadow(0 0 6px #FF1F3D)" }}>
            <animateMotion dur="1.05s" begin={`-${delay}s`} repeatCount="indefinite" path={beam} />
          </circle>
        ))}
      </svg>

      <div className="core-eye" aria-hidden />

      <Link
        href={`/convert/${activeId}`}
        className="absolute left-1/2 top-[66%] -translate-x-1/2 text-center font-mono text-[10px] uppercase tracking-[0.25em] text-crimson-300 hover:text-white"
      >
        {PAIR_LABELS[activeId]} →
      </Link>

      {FORMATS.map((f, i) => {
        const pos = position(i);
        const on = f === from || f === to;
        return (
          <Link
            key={f}
            href="/convert"
            title={`Convert from or to ${f}`}
            className={`group absolute -translate-x-1/2 -translate-y-1/2 text-center text-[10px] font-bold uppercase tracking-[0.25em] ${
              on ? "text-white" : "text-slate-400 hover:text-white"
            }`}
            style={{ left: `${(pos.x / VIEW) * 100}%`, top: `${(pos.y / VIEW) * 100}%` }}
          >
            <span
              className={`hex relative block mx-auto mb-2 h-14 w-14 transition-all duration-300 ${
                on
                  ? "bg-crimson-500 shadow-[0_0_30px_#FF1F3D]"
                  : "bg-crimson-950 group-hover:bg-crimson-800 [background-image:radial-gradient(circle,rgba(255,31,61,0.35),transparent_70%)]"
              }`}
            />
            {f}
          </Link>
        );
      })}
    </div>
  );
}
