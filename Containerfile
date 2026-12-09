# Run ucli from this source checkout in a container.
#
#   podman build -t ucli .
#   podman run --rm -it ucli --help
#
# Only the locked runtime dependencies are installed; tests and development
# tools stay out. See docs/development.md#container.
#
# Users build the image by hand, and CI builds it to check that it still
# builds and starts; no image is published. The base is a tag, not a digest,
# so each build starts from Fedora 45's current security updates; nothing
# would keep a pinned digest up to date.
FROM registry.fedoraproject.org/fedora:45

# Fedora's Python 3.14 rather than its default python3 (3.15), the lowest
# version ucli supports, so the image runs what CI tests at the minimum. The
# fixed UID lets a mounted configuration directory be mapped with keep-id.
RUN dnf install -y --setopt=install_weak_deps=False ca-certificates python3.14 uv \
    && dnf clean all \
    && useradd --create-home --uid 1000 --shell /sbin/nologin ucli

# Use Fedora's Python, never a downloaded one, and keep the environment outside
# the source tree so a mounted checkout cannot shadow it.
ENV UV_PYTHON=/usr/bin/python3.14 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/ucli \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1

WORKDIR /src
# Dependencies first, so source edits rebuild only the last layer. Wheels
# only: a dependency without one for this Python fails the build instead of
# running its build code here.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-build
COPY README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

USER ucli
WORKDIR /home/ucli
ENV PATH=/opt/ucli/bin:$PATH \
    XDG_CONFIG_HOME=/home/ucli/.config
ENTRYPOINT ["ucli"]
CMD ["--help"]
