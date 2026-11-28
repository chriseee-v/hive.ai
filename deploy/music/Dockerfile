# Music on the portal: snapserver (synced audio to every device) + player.py (YouTube / audio URL queue).
FROM alpine:edge
RUN apk add --no-cache snapcast-server ffmpeg yt-dlp yt-dlp-ejs deno python3 tini \
 && wget -q -O /tmp/snapweb.zip https://github.com/snapcast/snapweb/releases/download/v0.9.3/snapweb.zip \
 && echo "cc258df98b8c474ea19048bc84c0c2e2c5fbc3b0856aef03a838f3a4489fa4c7  /tmp/snapweb.zip" | sha256sum -c - \
 && rm -rf /usr/share/snapserver/snapweb && mkdir -p /usr/share/snapserver/snapweb \
 && unzip -q /tmp/snapweb.zip -d /usr/share/snapserver/snapweb && rm /tmp/snapweb.zip
COPY snapserver.conf /etc/snapserver.conf
COPY player.py /app/player.py
ENV XDG_CACHE_HOME=/tmp HOME=/tmp PYTHONDONTWRITEBYTECODE=1
USER 65534:65534
ENTRYPOINT ["/sbin/tini", "--"]
CMD ["python3", "-u", "/app/player.py"]
