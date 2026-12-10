FROM node:22-alpine AS academy
WORKDIR /build
COPY . .
RUN npm run build
FROM python:3.12-slim
WORKDIR /app
COPY messenger/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY messenger /app/messenger
COPY --from=academy /build/dist /app/dist
COPY content/lessons /app/content/lessons
ENV DATA_DIR=/data LMS_DIR=/app/dist
CMD ["python","-m","messenger.server"]
