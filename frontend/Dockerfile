# Stage 1: Build
# Node 20 matches CI; current dependencies require >= 20.19.
FROM node:20-alpine AS builder

WORKDIR /app

# Same installer as CI (`npm i` with package-lock.json). package-lock is not
# fully in sync with package.json, so `npm ci` would fail; see README issues.
COPY package.json package-lock.json ./
# --ignore-scripts: native node-only deps of the wallet adapters (usb, etc.)
# need a C toolchain and are never used by the browser bundle.
RUN npm install --no-audit --no-fund --ignore-scripts

COPY . .

# Build for production
RUN npm run build

# Stage 2: Serve
FROM nginx:alpine

# Copy built assets from builder
COPY --from=builder /app/dist /usr/share/nginx/html

# Copy custom Nginx config
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
