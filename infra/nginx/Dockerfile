FROM nginx:1.27-alpine

RUN apk add --no-cache openssl wget

COPY nginx.conf /etc/nginx/nginx.conf
COPY entrypoint-tls.sh /usr/local/bin/entrypoint-tls.sh

RUN chmod +x /usr/local/bin/entrypoint-tls.sh

EXPOSE 80 443

ENTRYPOINT ["/usr/local/bin/entrypoint-tls.sh"]
