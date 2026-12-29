set -e
mkdir -p /tmp/w /tmp/out
git clone -q --depth 2 -b claude/keychart-faster-qfczci https://github.com/Shogun-CB/shogun-cb.github.io /tmp/w/after
cp -r /tmp/w/after /tmp/w/before; (cd /tmp/w/before; git checkout -q HEAD~1; git clean -fdq)          # 같은 자료로 만든 고치기 전 화면
if [ -d /tmp/seed/px ]; then rm -rf /tmp/w/after/keychart-samurai/px; cp -r /tmp/seed/px /tmp/w/after/keychart-samurai/px; (cd /tmp/w/after/keychart-samurai; python3 build.py page); fi
wc -c /tmp/w/*/keychart-samurai/index.html; du -sb /tmp/w/*/keychart-samurai/co
