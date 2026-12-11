# Multi-stage, hardened production Dockerfile
# Adjust the builder stage for your stack (Node.js, Python, Java, Go, .NET)
FROM alpine:3.20 AS base

# Create non-root user matching k8s/02-deployment.yaml (UID/GID 10001)
RUN addgroup -g 10001 -S appgroup \
  && adduser -u 10001 -S appuser -G appgroup

WORKDIR /app

# Example runtime setup; replace with your compiled binary / app artifacts
# COPY --from=builder --chown=10001:10001 /build/app /app/app

USER 10001:10001

ENV APP_PORT=8080 \
    APP_ENV=production

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD wget -qO- http://localhost:8080/healthz || exit 1

CMD ["sh", "-c", "echo 'Replace CMD with your application entrypoint' && sleep infinity"]
