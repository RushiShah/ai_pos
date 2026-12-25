FROM node:24-slim AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
# the address of the API is fixed when the site is built
ARG API_URL=http://api:8000
ENV API_URL=$API_URL
RUN npm run build && npm prune --omit=dev

FROM node:24-slim
WORKDIR /web
ENV NODE_ENV=production
COPY --from=build /web ./
USER node
EXPOSE 3000
CMD ["npm", "start"]
