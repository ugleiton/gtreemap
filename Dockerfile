FROM rclone/rclone:latest

RUN apk add --no-cache python3 tzdata ca-certificates

ENV RCLONE_CONFIG=/config/rclone/rclone.conf \
    OUT_DIR=/data \
    HOST=0.0.0.0 \
    PORT=8080 \
    AUTH_PROXY_PORT=53683 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY app.py build_report.py template.html ui.html auth_done.html ./

EXPOSE 8080 53683
ENTRYPOINT ["python3", "/app/app.py"]
CMD ["serve"]
