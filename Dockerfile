# Reproducible CellProfiler 4.2.7 + harness image.
#
#   docker build -t cpsharpen .
#   docker run --rm -v "$PWD/images:/images" -v "$PWD/out:/out" cpsharpen \
#       verify --images /images --pipeline /images/spheroid.cppipe --out /out
#
# Note: the ImageJ half of the comparison needs a Fiji install reachable at the
# path recorded in your pipeline's RunImageJMacro module. Mount it in, or run
# `verify` on the host where Fiji already lives. `selftest` and `patch` need
# neither Fiji nor CellProfiler.
FROM python:3.8-slim-bullseye

RUN apt-get update && apt-get install -y --no-install-recommends \
        openjdk-11-jre-headless \
        libgtk-3-0 libsm6 libxext6 libxrender1 libnotify4 libsdl2-2.0-0 \
        default-libmysqlclient-dev build-essential pkg-config \
    && rm -rf /var/lib/apt/lists/*

ENV JAVA_HOME=/usr/lib/jvm/java-11-openjdk-amd64

WORKDIR /opt/cpsharpen
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir cellprofiler==4.2.7

COPY . .
RUN pip install --no-cache-dir -e .

ENTRYPOINT ["cpsharpen"]
CMD ["selftest"]
