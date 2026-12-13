// Refresh src/data/conversions.snapshot.json from a running API (default: the live one).
// Usage: npm run snapshot:conversions [-- https://api.example.com]
import { writeFileSync } from "node:fs";

const base = (process.argv[2] || process.env.API_URL || "https://mtk-backend.onrender.com").replace(/\/$/, "");
const res = await fetch(`${base}/api/v1/conversions`);
if (!res.ok) throw new Error(`${base}/api/v1/conversions -> HTTP ${res.status}`);
const list = await res.json();
writeFileSync(new URL("../src/data/conversions.snapshot.json", import.meta.url), JSON.stringify(list, null, 1) + "\n");
console.log(`saved ${list.length} conversions from ${base}`);
