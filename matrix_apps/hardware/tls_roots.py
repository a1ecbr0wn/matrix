"""Root certificates the board must be given for hosts its built-in bundle cannot verify.

On the board a root loaded into an SSL context replaces the built-in bundle for that context, so each host listed
here is called through its own session (see core.http.HostSessions) and every other host keeps the bundle.
"""

# api.tfl.gov.uk and www.thesportsdb.com send a copy of this root cross-signed by GlobalSign Root CA, which the built-in bundle cannot
# chain to (MBEDTLS_ERR_X509_FATAL_ERROR). This is the self-signed GTS Root R4 (valid until 2036-06-22, SHA-256
# fingerprint 34:9D:FA:40:...:1B:3C:7D; the fingerprint is abbreviated here), which has the same key, from
# https://pki.goog/repo/certs/gtsr4.pem.
GTS_ROOT_R4 = """
-----BEGIN CERTIFICATE-----
MIICCTCCAY6gAwIBAgINAgPlwGjvYxqccpBQUjAKBggqhkjOPQQDAzBHMQswCQYD
VQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2VzIExMQzEUMBIG
A1UEAxMLR1RTIFJvb3QgUjQwHhcNMTYwNjIyMDAwMDAwWhcNMzYwNjIyMDAwMDAw
WjBHMQswCQYDVQQGEwJVUzEiMCAGA1UEChMZR29vZ2xlIFRydXN0IFNlcnZpY2Vz
IExMQzEUMBIGA1UEAxMLR1RTIFJvb3QgUjQwdjAQBgcqhkjOPQIBBgUrgQQAIgNi
AATzdHOnaItgrkO4NcWBMHtLSZ37wWHO5t5GvWvVYRg1rkDdc/eJkTBa6zzuhXyi
QHY7qca4R9gq55KRanPpsXI5nymfopjTX15YhmUPoYRlBtHci8nHc8iMai/lxKvR
HYqjQjBAMA4GA1UdDwEB/wQEAwIBhjAPBgNVHRMBAf8EBTADAQH/MB0GA1UdDgQW
BBSATNbrdP9JNqPV2Py1PsVq8JQdjDAKBggqhkjOPQQDAwNpADBmAjEA6ED/g94D
9J+uHXqnLrmvT/aDHQ4thQEd0dlq7A/Cr8deVl5c1RxYIigL9zC2L7F8AjEA8GE8
p/SgguMh1YQdc4acLa/KNJvxn7kjNuK8YAOdgLOaVsjh4rsUecrNIdSUtUlD
-----END CERTIFICATE-----
"""

# Exact lowercase host name (as matched by core.http._host) -> the PEM text of the only root its session trusts.
HOST_ROOTS = {"api.tfl.gov.uk": GTS_ROOT_R4, "www.thesportsdb.com": GTS_ROOT_R4}
