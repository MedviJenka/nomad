# syntax=docker/dockerfile:1

# Dependencies only, so they are cached until package*.json changes.
FROM node:24-bookworm-slim AS deps
WORKDIR /app
RUN chown node:node /app
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN --mount=type=cache,target=/home/node/.npm,uid=1000,gid=1000 \
    npm ci --no-audit --no-fund


# Dev server with hot reload. Compose bind-mounts the source over /app.
FROM deps AS dev
ENV NODE_ENV=development \
    BROWSER=none \
    PORT=3000
COPY --chown=node:node . .
EXPOSE 3000
CMD ["npm", "start"]
