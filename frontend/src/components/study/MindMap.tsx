"use client";

import { useCallback, useLayoutEffect, useRef, useState } from "react";
import { Brain } from "lucide-react";
import type { LectureTopic, MindMap as MindMapData } from "@/services/apiClient";

// One colour per branch: card classes (plain strings so Tailwind keeps them) and the line colour.
const COLOURS = [
  {
    card: "bg-rose-50 border-rose-300 text-rose-950",
    head: "bg-rose-200",
    dot: "bg-rose-400",
    line: "#fb7185",
  },
  {
    card: "bg-orange-50 border-orange-300 text-orange-950",
    head: "bg-orange-200",
    dot: "bg-orange-400",
    line: "#fb923c",
  },
  {
    card: "bg-amber-50 border-amber-300 text-amber-950",
    head: "bg-amber-200",
    dot: "bg-amber-400",
    line: "#f59e0b",
  },
  {
    card: "bg-emerald-50 border-emerald-300 text-emerald-950",
    head: "bg-emerald-200",
    dot: "bg-emerald-400",
    line: "#34d399",
  },
  {
    card: "bg-violet-50 border-violet-300 text-violet-950",
    head: "bg-violet-200",
    dot: "bg-violet-400",
    line: "#a78bfa",
  },
  {
    card: "bg-pink-50 border-pink-300 text-pink-950",
    head: "bg-pink-200",
    dot: "bg-pink-400",
    line: "#f472b6",
  },
  {
    card: "bg-lime-50 border-lime-300 text-lime-950",
    head: "bg-lime-200",
    dot: "bg-lime-500",
    line: "#84cc16",
  },
];

/** Notes saved before mind maps existed get one built from their topics. */
export function mindMapFor(
  map: MindMapData | null | undefined,
  title: string,
  topics: LectureTopic[],
): MindMapData | null {
  if (map && map.branches.length >= 2) return map;
  const branches = topics
    .filter((t) => t.title)
    .slice(0, 7)
    .map((t) => ({ label: t.title, t: t.t, children: t.points.slice(0, 3) }));
  return branches.length >= 2 ? { center: title || "Lecture", branches } : null;
}

const RADIAL_MIN_WIDTH = 600;

type Branch = MindMapData["branches"][number];
type Stamp = (t: number | null | undefined) => React.ReactNode;

function BranchCard({ b, i, stamp }: { b: Branch; i: number; stamp: Stamp }) {
  const c = COLOURS[i % COLOURS.length];
  return (
    <div className={`rounded-2xl border-2 overflow-hidden shadow-sm break-inside-avoid ${c.card}`}>
      <div className={`flex flex-wrap items-start gap-x-2 gap-y-1 px-3 py-2 ${c.head}`}>
        <span className="mt-0.5 h-5 w-5 shrink-0 rounded-full bg-white/80 text-[11px] font-bold flex items-center justify-center">
          {i + 1}
        </span>
        <span className="font-bold flex-1 min-w-[6rem] leading-snug">{b.label}</span>
        {stamp(b.t)}
      </div>
      {b.children.length > 0 && (
        <ul className="px-3 py-2 space-y-1 text-sm leading-snug">
          {b.children.map((ch, j) => (
            <li key={j} className="flex gap-2">
              <span className={`mt-1.5 h-1.5 w-1.5 rounded-full shrink-0 ${c.dot}`} />
              <span>{ch}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Center({ text, innerRef }: { text: string; innerRef?: React.Ref<HTMLDivElement> }) {
  return (
    <div
      ref={innerRef}
      className="relative z-10 mx-auto w-36 xl:w-40 aspect-square rounded-full bg-gradient-to-br from-crimson-600 via-rose-500 to-orange-400 text-white flex flex-col items-center justify-center text-center p-4 shadow-[0_0_40px_rgba(225,29,72,0.45)] ring-4 ring-white/10 print:shadow-none"
      style={{ color: "#ffffff" }}
    >
      <Brain className="h-8 w-8 mb-1 opacity-90" />
      <span className="font-bold leading-tight text-sm sm:text-base">{text}</span>
    </div>
  );
}

/**
 * The lecture as a radial mind map, like the ones in revision guides: the main idea in a circle in
 * the middle, numbered sub-topic cards on both sides joined to it by curved coloured lines.
 * Cards are plain HTML (so text always wraps and prints); only the lines are SVG, measured from the
 * real card positions. Narrow boxes (phones, or beside the video) get one column with a coloured trunk instead.
 */
export function MindMap({ map, stamp }: { map: MindMapData; stamp: Stamp }) {
  const frame = useRef<HTMLElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const centre = useRef<HTMLDivElement>(null);
  const cards = useRef<(HTMLDivElement | null)[]>([]);
  const [lines, setLines] = useState<{ d: string; colour: string; x: number; y: number }[]>([]);
  const [size, setSize] = useState({ w: 0, h: 0 });
  // Radial only when the map's own box is wide enough (it sits in a narrow column beside the video).
  const [wide, setWide] = useState(false);

  cards.current.length = map.branches.length;
  const half = Math.ceil(map.branches.length / 2);
  const left = map.branches.slice(0, half).map((b, k) => ({ b, i: k }));
  const right = map.branches.slice(half).map((b, k) => ({ b, i: half + k }));

  const measure = useCallback(() => {
    const fw = frame.current?.getBoundingClientRect().width || 0;
    setWide(fw >= RADIAL_MIN_WIDTH);
    const root = box.current?.getBoundingClientRect();
    const mid = centre.current?.getBoundingClientRect();
    if (!root || !mid || root.width === 0) return;
    const cx = mid.left + mid.width / 2 - root.left;
    const cy = mid.top + mid.height / 2 - root.top;
    const r = mid.width / 2;
    const next = cards.current.flatMap((el, i) => {
      if (!el) return [];
      const rc = el.getBoundingClientRect();
      const onLeft = i < half;
      const x = (onLeft ? rc.right : rc.left) - root.left;
      const y = rc.top + Math.min(22, rc.height / 2) - root.top; // aim at the card's header
      const sx = cx + (onLeft ? -r : r) * 0.92;
      const sy = cy + (y - cy) * 0.3;
      const bend = (x - sx) * 0.55;
      return [
        {
          d: `M ${sx} ${sy} C ${sx + bend} ${sy}, ${x - bend} ${y}, ${x} ${y}`,
          colour: COLOURS[i % COLOURS.length].line,
          x,
          y,
        },
      ];
    });
    setSize({ w: root.width, h: root.height });
    setLines(next);
  }, [half]);

  useLayoutEffect(() => {
    measure();
    if (!frame.current || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measure());
    ro.observe(frame.current);
    if (box.current) ro.observe(box.current);
    window.addEventListener("beforeprint", measure);
    return () => {
      ro.disconnect();
      window.removeEventListener("beforeprint", measure);
    };
  }, [measure, map, wide]);

  return (
    <figure
      ref={frame}
      className="mind-map break-inside-avoid rounded-2xl p-4 sm:p-6 bg-gradient-to-br from-slate-900 via-slate-900 to-crimson-950/40 border border-slate-800 print:bg-white print:border-slate-300"
    >
      <figcaption className="text-[11px] uppercase tracking-[0.2em] text-slate-500 mb-4 print:text-slate-600">
        Mind map
      </figcaption>

      {/* Wide boxes and print: radial layout. */}
      <div
        ref={box}
        className={`relative grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] gap-x-8 items-center ${wide ? "grid" : "hidden"}`}
      >
        <svg className="absolute inset-0 pointer-events-none" width={size.w} height={size.h} aria-hidden="true">
          {lines.map((l, k) => (
            <g key={k}>
              <path d={l.d} fill="none" stroke={l.colour} strokeWidth={3} strokeLinecap="round" />
              <circle cx={l.x} cy={l.y} r={4} fill={l.colour} />
            </g>
          ))}
        </svg>
        <div className="relative space-y-4">
          {left.map(({ b, i }) => (
            <div
              key={i}
              ref={(el) => {
                cards.current[i] = el;
              }}
            >
              <BranchCard b={b} i={i} stamp={stamp} />
            </div>
          ))}
        </div>
        <Center text={map.center} innerRef={centre} />
        <div className="relative space-y-4">
          {right.map(({ b, i }) => (
            <div
              key={i}
              ref={(el) => {
                cards.current[i] = el;
              }}
            >
              <BranchCard b={b} i={i} stamp={stamp} />
            </div>
          ))}
        </div>
      </div>

      {/* Narrow boxes and phones: centre on top, cards hanging from one trunk. */}
      <div className={wide ? "hidden" : ""}>
        <Center text={map.center} />
        <div className="mt-4 ml-3 pl-4 border-l-4 border-crimson-400/60 space-y-3">
          {map.branches.map((b, i) => (
            <div key={i} className="relative">
              <span
                className="absolute -left-[22px] top-4 h-1 w-4 rounded-full"
                style={{ background: COLOURS[i % COLOURS.length].line }}
              />
              <BranchCard b={b} i={i} stamp={stamp} />
            </div>
          ))}
        </div>
      </div>
    </figure>
  );
}
