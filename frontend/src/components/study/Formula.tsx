"use client";

import katex from "katex";
import "katex/dist/katex.min.css";
import type { Formula as FormulaData } from "@/services/apiClient";

/** A formula rendered with KaTeX, with every symbol explained. Invalid LaTeX is shown as plain text. */
export function Formula({ f }: { f: FormulaData }) {
  let html: string | null = null;
  try {
    html = katex.renderToString(f.latex, { throwOnError: true, displayMode: true, output: "html", trust: false });
  } catch {
    html = null;
  }
  return (
    <div className="my-3 p-3 rounded-lg bg-slate-900/60 border border-slate-800 break-inside-avoid">
      {html ? (
        <div className="overflow-x-auto text-slate-200" dangerouslySetInnerHTML={{ __html: html }} />
      ) : (
        <code className="block font-mono text-sm text-slate-200 whitespace-pre-wrap">{f.latex}</code>
      )}
      {f.meaning && <p className="text-sm text-slate-300 mt-1">{f.meaning}</p>}
      {f.symbols.length > 0 && (
        <ul className="mt-2 grid gap-1 text-xs text-slate-400">
          {f.symbols.map((s, i) => (
            <li key={i}>
              <span className="font-mono text-crimson-300">{s.symbol}</span> = {s.meaning}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
