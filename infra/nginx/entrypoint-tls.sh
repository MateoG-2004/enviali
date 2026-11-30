#!/bin/sh
set -eu

CERT_DIR="/etc/nginx/certs"
PUBLIC_DIR="/certs-public"

mkdir -p "$CERT_DIR" "$PUBLIC_DIR"
chmod 700 "$CERT_DIR"

CA_KEY="$CERT_DIR/enviali-ca.key"
CA_CRT="$CERT_DIR/enviali-ca.crt"
SRV_KEY="$CERT_DIR/gateway.key"
SRV_CSR="$CERT_DIR/gateway.csr"
SRV_CRT="$CERT_DIR/gateway.crt"
CA_CNF="$CERT_DIR/ca.cnf"
SRV_REQ_CNF="$CERT_DIR/srv-req.cnf"
SRV_EXT_CNF="$CERT_DIR/srv-ext.cnf"

if [ ! -s "$CA_KEY" ] || [ ! -s "$CA_CRT" ]; then
  cat > "$CA_CNF" <<'EOF'
[req]
distinguished_name = req_dn
x509_extensions = v3_ca
prompt = no

[req_dn]
CN = Enviali Local Root CA
O = Enviali
C = AR

[v3_ca]
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always,issuer
basicConstraints = critical,CA:true
keyUsage = critical,digitalSignature,cRLSign,keyCertSign
EOF

  openssl genrsa -out "$CA_KEY" 2048
  chmod 600 "$CA_KEY"

  openssl req -x509 -new -nodes \
    -key "$CA_KEY" \
    -sha256 \
    -days 365 \
    -config "$CA_CNF" \
    -extensions v3_ca \
    -out "$CA_CRT"
  chmod 644 "$CA_CRT"
fi

if [ ! -s "$SRV_KEY" ] || [ ! -s "$SRV_CRT" ]; then
  cat > "$SRV_REQ_CNF" <<'EOF'
[req]
distinguished_name = req_dn
prompt = no

[req_dn]
CN = gateway
O = Enviali
C = AR
EOF

  cat > "$SRV_EXT_CNF" <<'EOF'
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid,issuer
basicConstraints = critical,CA:false
keyUsage = critical,digitalSignature,keyEncipherment
extendedKeyUsage = serverAuth
subjectAltName = DNS:gateway,DNS:localhost,IP:127.0.0.1
EOF

  openssl genrsa -out "$SRV_KEY" 2048
  chmod 600 "$SRV_KEY"

  openssl req -new \
    -key "$SRV_KEY" \
    -config "$SRV_REQ_CNF" \
    -out "$SRV_CSR"

  openssl x509 -req \
    -in "$SRV_CSR" \
    -CA "$CA_CRT" \
    -CAkey "$CA_KEY" \
    -CAcreateserial \
    -out "$SRV_CRT" \
    -days 365 \
    -sha256 \
    -extfile "$SRV_EXT_CNF"
  chmod 644 "$SRV_CRT"
  rm -f "$SRV_CSR"
fi

cp "$CA_CRT" "$PUBLIC_DIR/enviali-ca.crt.tmp"
chmod 644 "$PUBLIC_DIR/enviali-ca.crt.tmp"
mv "$PUBLIC_DIR/enviali-ca.crt.tmp" "$PUBLIC_DIR/enviali-ca.crt"

nginx -t
exec nginx -g "daemon off;"
