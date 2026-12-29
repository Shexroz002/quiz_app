FROM cloudflare/cloudflared:latest AS cloudflared

FROM alpine:3.22
COPY --from=cloudflared /usr/local/bin/cloudflared /usr/local/bin/cloudflared
COPY docker/dev/run-cloudflared.sh /usr/local/bin/run-cloudflared
RUN chmod +x /usr/local/bin/run-cloudflared

ENTRYPOINT ["/bin/sh", "-c"]
