"use client";

import type { LectureTopic, MindMap as MindMapData } from "@/services/apiClient";

// Soft card colours, one per branch (plain classes so Tailwind keeps them).
const COLOURS = [
  "bg-rose-50 border-rose-300 text-rose-900",
  "bg-orange-50 border-orange-300 text-orange-900",
  "bg-amber-50 border-amber-300 text-amber-900",
  "bg-emerald-50 border-emerald-300 text-emerald-900",
  "bg-violet-50 border-violet-300 text-violet-900",
  "bg-pink-50 border-pink-300 text-pink-900",
  "bg-lime-50 border-lime-300 text-lime-900",
];
const DOTS = ["bg-rose-400", "bg-orange-400", "bg-amber-400", "bg-emerald-400", "bg-violet-400", "bg-pink-400", "bg-lime-500"];

/** Notes saved before mind maps existed get one built from their topics. */
export function mindMapFor(map: MindMapData | null | undefined, title: string, topics: LectureTopic[]): MindMapData | null {
  if (map && map.branches.length >= 2) return map;
  const branches = topics
    .filter((t) => t.title)
    .slice(0, 7)
    .map((t) => ({ label: t.title, t: t.t, children: t.points.slice(0, 3) }));
  return branches.length >= 2 ? { center: title || "Lecture", branches } : null;
}

/**
 * The lecture as a mind map: the main idea in the middle, sub-topics around it, key facts as chips.
 * Plain HTML (no diagram library), so it can't fail to draw, wraps on phones and prints cleanly.
 */
export function MindMap({
  map,
  stamp,
}: {
  map: MindMapData;
  stamp: (t: number | null | undefined) => React.ReactNode;
}) {
  return (
    <figure className="mind-map break-inside-avoid rounded-2xl p-4 sm:p-6 bg-gradient-to-br from-slate-900 via-slate-900 to-crimson-950/40 border border-slate-800 print:bg-white print:border-slate-300">
      <figcaption className="text-[11px] uppercase tracking-[0.2em] text-slate-500 mb-4 print:text-slate-600">Mind map</figcaption>
      <div className="flex justify-center mb-5">
        <div className="relative px-6 py-3 rounded-full bg-gradient-to-r from-crimson-600 to-rose-500 text-white font-bold text-lg text-center shadow-[0_0_30px_rgba(225,29,72,0.35)] print:shadow-none">
          {map.center}
        </div>
      </div>
      <div className="relative grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3">
        {map.branches.map((b, i) => (
          <div key={i} className={`rounded-xl border-2 p-3 space-y-2 ${COLOURS[i % COLOURS.length]}`}>
            <div className="flex items-start gap-2">
              <span className={`mt-1.5 h-2.5 w-2.5 rounded-full shrink-0 ${DOTS[i % DOTS.length]}`} />
              <span className="font-bold flex-1 leading-snug">{b.label}</span>
              {stamp(b.t)}
            </div>
            {b.children.length > 0 && (
              <ul className="flex flex-wrap gap-1.5 pl-4">
                {b.children.map((c, j) => (
                  <li key={j} className="px-2 py-0.5 rounded-full bg-white/80 border border-current/20 text-xs leading-snug">
                    {c}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
      </div>
    </figure>
  );
}
