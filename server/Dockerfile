# One image for both services: the server (`plugway serve`) and the tray that runs stdio apps (`python -m plugway.tray serve`).
FROM node:lts-slim AS node

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PLUGWAY_DATA=/data
# Node and uv are for apps that start with npx or uvx. Newer Node needs libatomic1; the tests need ps.
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 procps && rm -rf /var/lib/apt/lists/* \
 && ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
 && pip install uv \
 && node --version && npx --version && uvx --version \
 && useradd --uid 1000 --create-home plugway \
 && mkdir -p /data /tray /power /cache && chown plugway:plugway /data /tray /power /cache
# A new volume takes over the owner of the folder it is mounted on, so /data, /tray and /cache end up writable for uid 1000.
WORKDIR /src
# What it depends on, in a layer of its own: changing the code doesn't download it all again.
COPY pyproject.toml ./
RUN python -c "import tomllib;p=tomllib.load(open('pyproject.toml','rb'))['project'];print('\n'.join(p['dependencies']+p['optional-dependencies']['test']))" > /tmp/needs.txt \
 && pip install -r /tmp/needs.txt && rm /tmp/needs.txt
COPY LICENSE README.md ./
COPY plugway ./plugway
COPY tests ./tests
COPY server ./server
RUN pip install --no-deps -e .
USER plugway
EXPOSE 8640
HEALTHCHECK --interval=30s --timeout=8s --start-period=20s CMD ["plugway", "health"]
CMD ["plugway", "serve"]
