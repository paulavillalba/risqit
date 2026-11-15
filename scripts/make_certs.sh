#!/usr/bin/env sh
# Self-signed TLS certificate for https://localhost (development / local deployment only).
set -eu
dir="$(dirname "$0")/../infra/certs"
mkdir -p "$dir"
openssl req -x509 -newkey rsa:2048 -nodes -sha256 -days 825 \
  -subj "/CN=localhost/O=RisQit" \
  -addext "subjectAltName=DNS:localhost,IP:127.0.0.1" \
  -keyout "$dir/server.key" -out "$dir/server.crt" 2>/dev/null
# nginx runs as a non-root user inside the container and must be able to read the key.
chmod 644 "$dir/server.key" "$dir/server.crt"
echo "Certificado autofirmado generado en infra/certs/ (válido 825 días)."
