"use client";

import { useEffect, useId, useState } from "react";

/**
 * Draws a diagram the server built (D61). Mermaid is loaded only on this page. If Mermaid can't parse it
 * (it shouldn't: the server writes the syntax), the steps are shown as a list instead, never a broken diagram.
 */
export function MermaidDiagram({ code, points }: { code: string | null; points: string[] }) {
  const [svg, setSvg] = useState<string | null>(null);
  const [failed, setFailed] = useState(!code);
  const id = "d" + useId().replace(/[^a-zA-Z0-9]/g, "");

  useEffect(() => {
    if (!code) return;
    let cancelled = false;
    (async () => {
      try {
        const mermaid = (await import("mermaid")).default;
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: "strict",
          theme: "base",
          themeVariables: {
            fontFamily: "ui-sans-serif, system-ui, sans-serif",
            fontSize: "15px",
            primaryColor: "#ffe4e6",
            primaryBorderColor: "#e11d48",
            primaryTextColor: "#1f2937",
            lineColor: "#9f1239",
            edgeLabelBackground: "#fff7ed",
          },
          flowchart: { htmlLabels: false, curve: "basis", padding: 14, nodeSpacing: 36, rankSpacing: 44 },
        });
        await mermaid.parse(code);
        const out = await mermaid.render(id, code);
        if (!cancelled) setSvg(out.svg);
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [code, id]);

  if (failed || !code) {
    return (
      <ul className="list-disc pl-5 space-y-1 text-sm text-slate-300">
        {points.map((p, i) => (
          <li key={i}>{p}</li>
        ))}
      </ul>
    );
  }
  if (!svg) return <p className="text-xs text-slate-500">Drawing the diagram…</p>;
  return (
    <div
      className="p-4 rounded-2xl bg-gradient-to-br from-rose-50 via-orange-50 to-amber-50 border border-rose-200/60 overflow-x-auto [&_svg]:max-w-full [&_svg]:h-auto"
      dangerouslySetInnerHTML={{ __html: svg }}
    />
  );
}
