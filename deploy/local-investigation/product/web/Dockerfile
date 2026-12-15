ARG NGINX_BASE
FROM ${NGINX_BASE}

# Bypass the base image's site, startup hooks and upstream definitions.
COPY --chown=101:101 nginx.conf /etc/nginx/nginx.conf
COPY --chown=101:101 dist/ /srv/product-web/
USER 101:101
RUN nginx -t && command -v wget
ENTRYPOINT ["nginx"]
CMD ["-g", "daemon off;"]
