// Minimal SMTP sink for the end-to-end tests (no Docker, no Mailpit needed).
//   SMTP on E2E_SMTP_PORT (default 2525): accepts every message, plain text, no TLS/auth.
//   HTTP on E2E_SMTP_HTTP_PORT (default 2526): GET /health, GET /messages?to=<address> -> JSON list of bodies.
// The API under test sends password-reset email here (SMTP_HOST=127.0.0.1, SMTP_PORT=2525, SMTP_STARTTLS=false).
import http from "node:http";
import net from "node:net";

const SMTP_PORT = Number(process.env.E2E_SMTP_PORT || 2525);
const HTTP_PORT = Number(process.env.E2E_SMTP_HTTP_PORT || 2526);
const messages = []; // { to: string[], data: string }

net
  .createServer((socket) => {
    let buffer = "";
    let inData = false;
    let current = { to: [], data: "" };
    const reply = (line) => socket.write(`${line}\r\n`);
    reply("220 mtk-e2e-sink ready");
    socket.on("data", (chunk) => {
      buffer += chunk.toString("utf8");
      let idx;
      while ((idx = buffer.indexOf("\r\n")) >= 0) {
        const line = buffer.slice(0, idx);
        buffer = buffer.slice(idx + 2);
        if (inData) {
          if (line === ".") {
            inData = false;
            messages.push(current);
            current = { to: [], data: "" };
            reply("250 OK: queued");
          } else {
            current.data += (line.startsWith("..") ? line.slice(1) : line) + "\n";
          }
          continue;
        }
        const cmd = line.slice(0, 4).toUpperCase();
        if (cmd === "EHLO" || cmd === "HELO") reply("250 mtk-e2e-sink");
        else if (cmd === "MAIL") reply("250 OK");
        else if (cmd === "RCPT") {
          const m = line.match(/<([^>]+)>/);
          if (m) current.to.push(m[1].toLowerCase());
          reply("250 OK");
        } else if (cmd === "DATA") {
          inData = true;
          reply("354 End data with <CR><LF>.<CR><LF>");
        } else if (cmd === "QUIT") {
          reply("221 Bye");
          socket.end();
        } else reply("250 OK"); // RSET, NOOP, ...
      }
    });
    socket.on("error", () => undefined);
  })
  .listen(SMTP_PORT, "127.0.0.1");

http
  .createServer((req, res) => {
    const url = new URL(req.url || "/", `http://127.0.0.1:${HTTP_PORT}`);
    res.setHeader("Content-Type", "application/json");
    if (url.pathname === "/health") return res.end('{"ok":true}');
    if (url.pathname === "/messages") {
      const to = (url.searchParams.get("to") || "").toLowerCase();
      return res.end(JSON.stringify(messages.filter((m) => !to || m.to.includes(to)).map((m) => m.data)));
    }
    res.statusCode = 404;
    res.end("{}");
  })
  .listen(HTTP_PORT, "127.0.0.1");

console.log(`SMTP sink on ${SMTP_PORT}, inbox API on http://127.0.0.1:${HTTP_PORT}/messages`);
