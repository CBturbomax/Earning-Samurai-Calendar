set -e
mkdir -p /tmp/w /tmp/out
c(){ git clone -q --depth 1 -b $1 https://github.com/Shogun-CB/shogun-cb.github.io /tmp/w/$2; }
c main before
if git ls-remote --exit-code https://github.com/Shogun-CB/shogun-cb.github.io refs/heads/claude/keychart-faster-qfczci >/dev/null; then c claude/keychart-faster-qfczci after; fi
ls /tmp/w
