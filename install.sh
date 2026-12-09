#!/bin/sh
# Install matrixctl, the command-line tool for the Matrix display, from the GitHub releases.
#
#   curl --proto '=https' --tlsv1.2 -fsSL https://github.com/a1ecbr0wn/matrix/releases/latest/download/install.sh | sh
#   curl --proto '=https' --tlsv1.2 -fsSL https://github.com/a1ecbr0wn/matrix/releases/latest/download/install.sh | sh -s -- v0.5.0
#
# It installs the latest release, or the one given (v0.5.0 or 0.5.0), for macOS or Linux on x86_64 or arm64. The
# archive's SHA-256 is checked against the release's .sha file before anything is extracted or installed.
# Nothing is run as root and no shell start-up file is edited.
#
# Settings, all optional, as environment variables:
#   MATRIXCTL_VERSION      the release to install, as an alternative to the argument
#   MATRIXCTL_INSTALL_DIR  where to put matrixctl (default: $HOME/.local/bin)
#   MATRIXCTL_REPO         the GitHub repository (default: a1ecbr0wn/matrix)
#   MATRIXCTL_BASE_URL     the site that serves the releases (default: https://github.com), for tests

set -eu

# Print the message in $1 on stderr, prefixed with the script name, and exit the script with status 1.
fail() {
    printf 'install.sh: %s\n' "$1" >&2
    exit 1
}

# Print the usage text on stdout and return 0. Takes no arguments; main calls it for -h and --help.
usage() {
    cat <<'EOF'
Usage: install.sh [VERSION]

Install matrixctl from the GitHub releases: the latest release, or VERSION (v0.5.0 or 0.5.0).

Environment: MATRIXCTL_VERSION, MATRIXCTL_INSTALL_DIR (default $HOME/.local/bin), MATRIXCTL_REPO.
Only glibc Linux and macOS, on x86_64 and arm64, have a release.
EOF
}

# Check that the command named in $1 is on the PATH. Prints nothing; exits through fail if it is not.
need() {
    command -v "$1" >/dev/null 2>&1 || fail "$1 is needed and was not found"
}

# Print the target triple of this machine as the releases name it, such as aarch64-apple-darwin or
# x86_64-unknown-linux-gnu. It reads the output of uname -s and uname -m, and $repo for the releases page in
# the error. Exits through fail for any other system or machine, since there is no release for it.
detect_target() {
    os=$(uname -s)
    machine=$(uname -m)
    case "$os" in
        Darwin) vendor=apple-darwin ;;
        Linux) vendor=unknown-linux-gnu ;;
        *) fail "there is no release for $os; see https://github.com/$repo/releases" ;;
    esac
    # Only glibc builds are published, so a musl system (such as Alpine) has no release that would run.
    if [ "$os" = Linux ] && ls /lib/ld-musl-* >/dev/null 2>&1; then
        fail "there is no release for musl-based Linux; only glibc builds are published; see https://github.com/$repo/releases"
    fi
    case "$machine" in
        x86_64 | amd64) arch=x86_64 ;;
        arm64 | aarch64) arch=aarch64 ;;
        *) fail "there is no release for $machine; see https://github.com/$repo/releases" ;;
    esac
    printf '%s-%s\n' "$arch" "$vendor"
}

# Print the SHA-256 of the file named in $1 as lower-case hex, using sha256sum or else shasum. Exits through fail
# if neither is found.
sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
    else
        fail "sha256sum or shasum is needed to check the download, and neither was found"
    fi
}

# Print the release tag to install, such as v0.5.0. A non-empty $1 is used, adding a v if it lacks one.
# Otherwise the latest release is found from the redirect of $base/$repo/releases/latest, which names its tag
# (no API request, so no rate limit). Reads $base, $repo and $protocols. Exits through fail if no latest release
# is found or the tag is not vMAJOR.MINOR.PATCH.
choose_tag() {
    if [ -n "$1" ]; then
        tag=$1
        case "$tag" in v*) ;; *) tag="v$tag" ;; esac
    else
        url=$(curl --proto "$protocols" --tlsv1.2 -fsSIL -o /dev/null -w '%{url_effective}' "$base/$repo/releases/latest") ||
            fail "could not find the latest release of $repo"
        tag=${url##*/}
    fi
    # Only digits, dots and the v may appear, which also rules out a newline that grep would match line by line.
    case "$tag" in
        *[!0-9.v]*) fail "that is not a release such as v0.5.0" ;;
    esac
    printf '%s\n' "$tag" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$' ||
        fail "'$tag' is not a release such as v0.5.0"
    printf '%s\n' "$tag"
}

# Install matrixctl. $1 is an optional VERSION; the MATRIXCTL_* settings and HOME come from the environment.
# -h or --help prints the usage and returns 0. Otherwise the archive and its .sha are downloaded and the
# SHA-256 is checked, then matrixctl is unpacked into the install directory and its location is printed.
# A PATH hint is printed if that directory is not on PATH; a warning if the tool does not run with --version.
# Exits through fail (status 1) on any error, including a checksum mismatch. Sets the globals repo, base and
# protocols that the helpers above read. A terminal running under Rosetta reports x86_64, so it gets the x86_64
# build, which runs there.
main() {
    case "${1:-}" in
        -h | --help)
            usage
            return 0
            ;;
    esac
    case "${1:-}" in
        -*) fail "unknown option; see --help" ;;
    esac
    [ "$#" -le 1 ] || fail "too many arguments; see --help"

    repo=${MATRIXCTL_REPO:-a1ecbr0wn/matrix}
    case "$repo" in
        *[!A-Za-z0-9._/-]* | */*/* | /* | */ | *..* | "") fail "MATRIXCTL_REPO must be a GitHub repository as owner/name" ;;
        */*) ;;
        *) fail "MATRIXCTL_REPO must be a GitHub repository as owner/name" ;;
    esac
    base=${MATRIXCTL_BASE_URL:-https://github.com}
    # Plain http is for tests against a local server, and only for an address on this machine.
    case "$base" in
        https://*) protocols='=https' ;;
        http://127.0.0.1:* | http://127.0.0.1/* | http://localhost:* | http://localhost/*) protocols='=http,https' ;;
        *) fail "MATRIXCTL_BASE_URL must be an https:// address, or http:// for this machine" ;;
    esac
    [ -n "${HOME:-}" ] || [ -n "${MATRIXCTL_INSTALL_DIR:-}" ] || fail "HOME is not set; set MATRIXCTL_INSTALL_DIR"
    dir=${MATRIXCTL_INSTALL_DIR:-$HOME/.local/bin}

    for tool in curl tar uname mktemp mv cp chmod awk grep; do
        need "$tool"
    done

    target=$(detect_target)
    tag=$(choose_tag "${1:-${MATRIXCTL_VERSION:-}}")
    name="matrixctl-$target"
    release_url="$base/$repo/releases/download/$tag"

    tmp=$(mktemp -d) || fail "could not make a temporary directory"
    staged=
    trap 'rm -rf "$tmp"; [ -z "$staged" ] || rm -f "$staged"' EXIT HUP INT TERM

    printf 'Downloading matrixctl %s for %s\n' "$tag" "$target"
    for file in "$name.tar.gz" "$name.sha"; do
        curl --proto "$protocols" --tlsv1.2 -fsSL -o "$tmp/$file" "$release_url/$file" ||
            fail "could not download $release_url/$file"
    done

    want=$(awk 'NR == 1 {print $1}' "$tmp/$name.sha")
    have=$(sha256_of "$tmp/$name.tar.gz")
    printf '%s\n' "$want" | grep -Eq '^[0-9a-fA-F]{64}$' || fail "$name.sha does not hold a SHA-256"
    [ "$have" = "$want" ] || fail "the download does not match its checksum; nothing was installed"

    tar -xzf "$tmp/$name.tar.gz" -C "$tmp" matrixctl || fail "could not unpack $name.tar.gz"
    [ -f "$tmp/matrixctl" ] && [ ! -L "$tmp/matrixctl" ] || fail "$name.tar.gz does not hold matrixctl"

    mkdir -p "$dir" || fail "could not create $dir"
    # mv would move the new file inside a directory of that name, and report success.
    [ ! -d "$dir/matrixctl" ] || fail "$dir/matrixctl is a directory, not a file; remove it first"
    # Copied to a new file beside the target and then moved over it, so an existing matrixctl is replaced in one step
    # and a failure leaves nothing behind (the trap removes the new file).
    staged=$(mktemp "$dir/.matrixctl.XXXXXX") || fail "could not write to $dir"
    cp "$tmp/matrixctl" "$staged" || fail "could not write to $dir"
    chmod 755 "$staged" || fail "could not make $staged executable"
    mv -f "$staged" "$dir/matrixctl" || fail "could not replace $dir/matrixctl"

    printf 'matrixctl %s installed to %s/matrixctl\n' "$tag" "$dir"
    if ! "$dir/matrixctl" --version >/dev/null 2>&1; then
        printf 'install.sh: warning: the installed matrixctl did not run; check that it suits this machine\n' >&2
    fi
    # shellcheck disable=SC2016 # the $PATH in the hint is for the user's shell to expand, not this one
    case ":${PATH:-}:" in
        *":$dir:"*) ;;
        *) printf '%s is not on your PATH; add it, for example:\n  export PATH="%s:$PATH"\n' "$dir" "$dir" ;;
    esac
}

# The whole script is in functions and runs from this last line, so a download cut short runs nothing.
main "$@"
