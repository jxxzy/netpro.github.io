FROM node:22-alpine AS academy
ARG RELEASE_SHA=local
WORKDIR /build
COPY . .
RUN GITHUB_SHA=$RELEASE_SHA npm run build
FROM python:3.12-slim
ARG RELEASE_SHA=local
WORKDIR /app
COPY messenger/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY messenger /app/messenger
COPY --from=academy /build/dist /app/dist
COPY content/lessons /app/content/lessons
ENV DATA_DIR=/data LMS_DIR=/app/dist NETPRO_RELEASE_SHA=$RELEASE_SHA
CMD ["python","-m","messenger.server"]
