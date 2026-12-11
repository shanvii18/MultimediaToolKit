"use client";

import React, { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { AudioLines, Clapperboard, FileText, Film, Image as ImageIcon, type LucideIcon } from "lucide-react";
import { MediaFormat } from "@/types";
import { FORMATS, PAIR_LABELS, pairId } from "./conversions";

const ICONS: Record<MediaFormat, LucideIcon> = {
  text: FileText,
  image: ImageIcon,
  audio: AudioLines,
  video: Film,
  animation: Clapperboard,
};

const SIZE = 520;
const CENTER = SIZE / 2;
const RADIUS = 185;
const NODE_R = 46;
const BEND = 26; // how far each directed edge bows to its right, so A→B and B→A are separate curves

type Point = { x: number; y: number };

const position = (i: number): Point => {
  const angle = -Math.PI / 2 + (i * 2 * Math.PI) / FORMATS.length;
  return { x: CENTER + RADIUS * Math.cos(angle), y: CENTER + RADIUS * Math.sin(angle) };
};

function edgePath(a: Point, b: Point): string {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const len = Math.hypot(dx, dy);
  const nx = -dy / len; // right-hand normal of the direction a → b
  const ny = dx / len;
  const ux = dx / len;
  const uy = dy / len;
  const start = { x: a.x + ux * NODE_R + nx * 8, y: a.y + uy * NODE_R + ny * 8 };
  const end = { x: b.x - ux * NODE_R + nx * 8, y: b.y - uy * NODE_R + ny * 8 };
  const c = { x: (a.x + b.x) / 2 + nx * BEND, y: (a.y + b.y) / 2 + ny * BEND };
  return `M ${start.x.toFixed(1)} ${start.y.toFixed(1)} Q ${c.x.toFixed(1)} ${c.y.toFixed(1)} ${end.x.toFixed(1)} ${end.y.toFixed(1)}`;
}

/**
 * The product in one picture: five formats, twenty directed conversions between them.
 * Every edge is a real conversion and links to it; dots travel along edges to show direction.
 */
export function FormatNetwork({ activeId }: { activeId?: string }) {
  const router = useRouter();
  const [hovered, setHovered] = useState<MediaFormat | null>(null);
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);

  const edges = useMemo(() => {
    const list: { id: string; from: MediaFormat; to: MediaFormat; d: string }[] = [];
    FORMATS.forEach((from, i) =>
      FORMATS.forEach((to, j) => {
        if (i !== j) list.push({ id: pairId(from, to), from, to, d: edgePath(position(i), position(j)) });
      }),
    );
    return list;
  }, []);

  const focusId = hoveredEdge ?? activeId;
  const isLit = (e: { id: string; from: MediaFormat }) => (hovered ? e.from === hovered : e.id === focusId);

  return (
    <div className="relative w-full max-w-[520px] aspect-square mx-auto select-none">
      <svg viewBox={`0 0 ${SIZE} ${SIZE}`} className="w-full h-full overflow-visible" role="img" aria-label="Five media formats with twenty conversions between them">
        <defs>
          <radialGradient id="net-glow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#3B82F6" stopOpacity="0.28" />
            <stop offset="60%" stopColor="#86EFAC" stopOpacity="0.06" />
            <stop offset="100%" stopColor="#86EFAC" stopOpacity="0" />
          </radialGradient>
          <filter id="net-blur" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="4" />
          </filter>
        </defs>
        <circle cx={CENTER} cy={CENTER} r={RADIUS + 70} fill="url(#net-glow)" />
        <g>
          <circle cx={CENTER} cy={CENTER} r={RADIUS + 34} fill="none" stroke="#3B82F6" strokeOpacity={0.25} strokeDasharray="1 9" />
          <animateTransform attributeName="transform" type="rotate" from={`0 ${CENTER} ${CENTER}`} to={`360 ${CENTER} ${CENTER}`} dur="90s" repeatCount="indefinite" />
        </g>
        <circle cx={CENTER} cy={CENTER} r={RADIUS} fill="none" className="stroke-slate-700/50" strokeDasharray="2 7" />

        {edges.map((e, k) => {
          const lit = isLit(e);
          return (
            <g key={e.id}>
              {lit && <path d={e.d} fill="none" stroke="#86EFAC" strokeWidth={6} strokeOpacity={0.5} filter="url(#net-blur)" />}
              <path
                d={e.d}
                fill="none"
                stroke={lit ? "#86EFAC" : "#3B82F6"}
                strokeOpacity={lit ? 0.95 : hovered || focusId ? 0.2 : 0.35}
                strokeWidth={lit ? 2.4 : 1.2}
                style={{ transition: "stroke-opacity 250ms, stroke-width 250ms" }}
              />
              {/* Packets: one slow dot on every edge, three bright ones on the highlighted edge. */}
              {(lit ? [0, 0.6, 1.2] : [((k * 7) % 20) / 4]).map((delay) => (
                <circle key={delay} r={lit ? 3.6 : 2} fill={lit ? "#86EFAC" : "#93C5FD"} opacity={lit ? 1 : 0.55}>
                  <animateMotion dur={lit ? "1.8s" : "5s"} begin={`-${delay + 0.01}s`} repeatCount="indefinite" path={e.d} />
                </circle>
              ))}
              {/* Wide invisible hit area so the thin curve is easy to click. */}
              <path
                d={e.d}
                fill="none"
                stroke="transparent"
                strokeWidth={14}
                className="cursor-pointer"
                onMouseEnter={() => setHoveredEdge(e.id)}
                onMouseLeave={() => setHoveredEdge(null)}
                onClick={() => router.push(`/convert/${e.id}`)}
              >
                <title>{`${e.from} → ${e.to}: ${PAIR_LABELS[e.id]}`}</title>
              </path>
            </g>
          );
        })}

        {FORMATS.map((f, i) => {
          const p = position(i);
          const Icon = ICONS[f];
          const active = hovered === f || (!hovered && focusId?.startsWith(f + "_"));
          const target = !hovered && focusId?.endsWith("_" + f);
          return (
            <g
              key={f}
              transform={`translate(${p.x} ${p.y})`}
              className="cursor-pointer"
              onMouseEnter={() => setHovered(f)}
              onMouseLeave={() => setHovered(null)}
              onClick={() => router.push("/convert")}
            >
              {(active || target) && (
                <circle r={NODE_R} fill="none" stroke={active ? "#3B82F6" : "#86EFAC"} strokeWidth={2}>
                  <animate attributeName="r" from={NODE_R} to={NODE_R + 22} dur="1.6s" repeatCount="indefinite" />
                  <animate attributeName="opacity" from="0.8" to="0" dur="1.6s" repeatCount="indefinite" />
                </circle>
              )}
              <circle
                r={NODE_R}
                className={active ? "fill-blue-600" : target ? "fill-emerald-300" : "fill-white dark:fill-slate-900"}
                stroke={active ? "#93C5FD" : target ? "#BBF7D0" : "#334155"}
                strokeWidth={1.5}
                style={{ transition: "fill 250ms" }}
              />
              <Icon
                x={-12}
                y={-20}
                width={24}
                height={24}
                color={active ? "#FFFFFF" : target ? "#0B1220" : "#94A3B8"}
              />
              <text
                y={20}
                textAnchor="middle"
                className="font-mono text-[10px] uppercase tracking-widest"
                fill={active ? "#FFFFFF" : target ? "#0B1220" : "#94A3B8"}
              >
                {f}
              </text>
            </g>
          );
        })}
      </svg>
      {focusId && PAIR_LABELS[focusId] && (
        <div className="absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 text-center pointer-events-none">
          <div className="font-mono text-[10px] uppercase tracking-[0.2em] text-slate-500">{focusId.replace("_to_", " → ")}</div>
          <div className="font-display font-bold text-lg text-white mt-1 max-w-[10rem] leading-tight">{PAIR_LABELS[focusId]}</div>
        </div>
      )}
    </div>
  );
}
