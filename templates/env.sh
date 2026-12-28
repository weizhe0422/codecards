export PATH="$rt/bin:$PATH"
export LD_LIBRARY_PATH="$rt/extra"
if [ -z "${SSL_CERT_FILE:-}" ]; then
    if [ -s /etc/ssl/certs/ca-certificates.crt ]; then
        SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt
    else
        SSL_CERT_FILE="$rt/git/ca-certificates.crt"
    fi
    export SSL_CERT_FILE
fi
export GIT_SSL_CAINFO="${GIT_SSL_CAINFO:-$SSL_CERT_FILE}"
