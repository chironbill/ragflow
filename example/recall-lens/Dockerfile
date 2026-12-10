FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python build.py
EXPOSE 8776
CMD ["python","mcp_server.py","--host","0.0.0.0"]
