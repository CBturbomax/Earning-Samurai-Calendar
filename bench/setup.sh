set -e
mkdir -p /tmp/w /tmp/out
git clone -q --depth 2 -b claude/keychart-faster-qfczci https://github.com/Shogun-CB/shogun-cb.github.io /tmp/w/after
cp -r /tmp/w/after /tmp/w/before; cd /tmp/w/before; rm -rf keychart-samurai/co keychart-samurai/img/s; git show HEAD~1:keychart-samurai/index.html > keychart-samurai/index.html   # 같은 자료로 만든 고치기 전 화면
wc -c /tmp/w/*/keychart-samurai/index.html
