# A release for update_test.sh: the image under test with another version and,
# depending on KIND, something wrong with it.
ARG BASE
FROM ${BASE}
ARG VERSION
ARG KIND
USER 0
LABEL org.opencontainers.image.version="$VERSION"
RUN printf '__version__ = "%s"\n__build_date__ = "test"\n' "$VERSION" > version.py
COPY change.py /tmp/change.py
RUN python /tmp/change.py "$KIND"
USER 10001
