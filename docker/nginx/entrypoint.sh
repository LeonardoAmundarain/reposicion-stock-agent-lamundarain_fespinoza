#!/bin/sh
set -eu
mkdir -p /etc/nginx/tls
if [ ! -s /etc/nginx/tls/localhost.crt ] || [ ! -s /etc/nginx/tls/localhost.key ]; then
  openssl req -x509 -nodes -newkey rsa:2048 -days 365 \
    -keyout /etc/nginx/tls/localhost.key -out /etc/nginx/tls/localhost.crt \
    -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" >/dev/null 2>&1
fi
htpasswd -bc /etc/nginx/.htpasswd stockagent "$(cat /run/secrets/nginx_password)" >/dev/null
chown root:nginx /etc/nginx/.htpasswd
chmod 640 /etc/nginx/.htpasswd
chmod 600 /etc/nginx/tls/localhost.key
