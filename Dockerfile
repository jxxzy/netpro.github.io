FROM python:3.12-slim
WORKDIR /app
COPY messenger/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY messenger /app/messenger
ENV DATA_DIR=/data
CMD ["python","-m","messenger.server"]
