FROM grafana/grafana:11.6.2
USER root
COPY entrypoint.sh /usr/local/bin/stock-grafana-entrypoint
RUN chmod 0755 /usr/local/bin/stock-grafana-entrypoint
ENTRYPOINT ["stock-grafana-entrypoint"]
