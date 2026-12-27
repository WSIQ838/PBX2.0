FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends asterisk \
    && rm -rf /var/lib/apt/lists/* \
    && groupmod -g 10001 asterisk && usermod -u 10001 -g 10001 asterisk \
    && mkdir -p /generated /run/asterisk \
    && chown -R asterisk:asterisk /etc/asterisk /var/lib/asterisk /var/spool/asterisk /var/log/asterisk /run/asterisk /generated
COPY docker/asterisk-start.sh /usr/local/bin/pbx-start
RUN chmod 755 /usr/local/bin/pbx-start
USER 10001:10001
ENTRYPOINT ["/usr/local/bin/pbx-start"]
