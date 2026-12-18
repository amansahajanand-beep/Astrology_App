"""Gunicorn settings for the API. Run from /srv/vedic/backend:  gunicorn -c ../deploy/gunicorn.conf.py app.main:app"""
import multiprocessing

bind = "127.0.0.1:8000"               # only nginx talks to it
worker_class = "uvicorn_worker.UvicornWorker"
workers = int(__import__("os").environ.get("WEB_CONCURRENCY", min(4, multiprocessing.cpu_count() * 2 + 1)))
timeout = 120                          # a Gemini answer can take a while; WebSockets are not bound by this
graceful_timeout = 30
keepalive = 5
max_requests = 2000                    # recycle workers to bound memory growth
max_requests_jitter = 200
forwarded_allow_ips = "127.0.0.1"      # trust X-Forwarded-For only from the local nginx
accesslog = None                       # the app writes its own access log line (with request id)
errorlog = "-"
