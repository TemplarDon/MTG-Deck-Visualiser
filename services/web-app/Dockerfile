# Next.js web app, standalone output. API_URL is fixed at build time (rewrites in next.config.ts).
FROM node:24-alpine AS deps
WORKDIR /app
RUN corepack enable
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile

FROM node:24-alpine AS build
WORKDIR /app
RUN corepack enable
ARG API_URL=http://hub-api-server:8000
ENV API_URL=${API_URL} NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN pnpm build

FROM node:24-alpine
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
# Copies of card pictures; a volume in docker-compose.yml.
RUN mkdir -p /data/card-images && chown node:node /data/card-images
ENV CARD_IMAGE_DIR=/data/card-images
USER node
EXPOSE 3000
CMD ["node", "server.js"]
