FROM node:22-bookworm@sha256:7c400d78797d8cbe3f6bb21d2227b86af4cd24b0014cc9f62ff989cc16de988e
RUN apt-get update && apt-get install -y --no-install-recommends golang-go python3-pytest && rm -rf /var/lib/apt/lists/*
WORKDIR /tools
COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund && ln -s /tools/node_modules /node_modules
COPY grade.py /tools/grade.py
ENTRYPOINT ["python3", "-I", "/tools/grade.py"]
