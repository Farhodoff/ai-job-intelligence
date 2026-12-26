# Reverse proxy deployment

Terminate TLS at nginx or a managed load balancer and proxy only to the private
API port. PostgreSQL and admin routes remain private.

```nginx
server {
  listen 443 ssl http2;
  server_name jobs.example.com;
  ssl_certificate /etc/letsencrypt/live/jobs.example.com/fullchain.pem;
  ssl_certificate_key /etc/letsencrypt/live/jobs.example.com/privkey.pem;
  location / { proxy_pass http://127.0.0.1:8000; proxy_set_header X-Forwarded-Proto https; proxy_set_header Host $host; }
}
```

This repository has no authorized host, DNS, or certificates, so this is a
deployment template rather than a claim of a live service.
