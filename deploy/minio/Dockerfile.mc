FROM alpine:3.21

# Official MinIO client release asset, pinned to the SHA256 published by minio/mc.
ADD --checksum=sha256:01f866e9c5f9b87c2b09116fa5d7c06695b106242d829a8bb32990c00312e891 \
    https://github.com/minio/mc/releases/download/RELEASE.2025-08-13T08-35-41Z/mc.linux-amd64.RELEASE.2025-08-13T08-35-41Z \
    /usr/local/bin/mc

RUN chmod +x /usr/local/bin/mc
ENTRYPOINT ["/usr/local/bin/mc"]
