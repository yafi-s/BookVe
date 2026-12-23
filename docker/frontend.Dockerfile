FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build && if [ -d dist ]; then mv dist /site; else mv build /site; fi

FROM nginx:1.27-alpine
COPY --from=build /site /usr/share/nginx/html
# Client-side routes have no file on disk.
RUN printf 'server {\n  listen 3000;\n  root /usr/share/nginx/html;\n  location / { try_files $uri $uri/ /index.html; }\n}\n' \
  > /etc/nginx/conf.d/default.conf
EXPOSE 3000
