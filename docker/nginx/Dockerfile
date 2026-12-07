FROM nginx:1.27-alpine
RUN apk add --no-cache apache2-utils openssl
COPY nginx.conf /etc/nginx/nginx.conf
COPY entrypoint.sh /docker-entrypoint.d/05-stock-agent.sh
RUN chmod 0755 /docker-entrypoint.d/05-stock-agent.sh
