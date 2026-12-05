# syntax=docker/dockerfile:1
# MultimediaToolKit frontend: Next.js standalone server.
# Stage 1 installs exact dependencies, stage 2 builds, stage 3 runs only the standalone output as non-root.

FROM node:20-alpine AS base

# ---------------------------------------------------------------- deps
FROM base AS deps
RUN apk add --no-cache libc6-compat
WORKDIR /app
COPY package.json package-lock.json ./
# npm ci installs exactly what package-lock.json pins (reproducible builds).
RUN npm ci

# ---------------------------------------------------------------- builder
FROM base AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .

# NEXT_PUBLIC_* values are inlined into the browser bundle and the /api proxy target into the route
# manifest at BUILD time, so both must be build arguments (runtime environment variables are ignored).
#   API_PROXY_TARGET     API address seen from this server (/api/* is proxied there: same-origin cookies)
#   NEXT_PUBLIC_API_URL  API address seen from the browser (direct large uploads/downloads); may be empty
ARG API_PROXY_TARGET=http://localhost:8000
ARG NEXT_PUBLIC_API_URL=
ENV API_PROXY_TARGET=${API_PROXY_TARGET} \
    NEXT_PUBLIC_API_URL=${NEXT_PUBLIC_API_URL} \
    NEXT_TELEMETRY_DISABLED=1

RUN npm run build

# ---------------------------------------------------------------- runtime
FROM base AS runner
WORKDIR /app

ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME=0.0.0.0

RUN addgroup --system --gid 1001 nodejs \
    && adduser --system --uid 1001 nextjs

COPY --from=builder /app/public ./public
COPY --from=builder --chown=nextjs:nodejs /app/.next/standalone ./
COPY --from=builder --chown=nextjs:nodejs /app/.next/static ./.next/static

USER nextjs
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD wget -q -O /dev/null http://127.0.0.1:3000/ || exit 1

CMD ["node", "server.js"]
