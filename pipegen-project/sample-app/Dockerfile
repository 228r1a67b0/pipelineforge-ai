FROM node:24-alpine
# The app has no dependencies, so drop npm: fewer packages for the scanner to flag.
RUN apk upgrade --no-cache && rm -rf /usr/local/lib/node_modules/npm
WORKDIR /app
COPY package.json server.js ./
USER node
EXPOSE 3000
CMD ["node", "server.js"]
