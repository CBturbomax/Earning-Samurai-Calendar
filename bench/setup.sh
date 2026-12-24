set -e
mkdir -p /tmp/w/before /tmp/w/after /tmp/out
c(){ git clone -q --depth 1 ${3:+-b $3} https://github.com/$1 /tmp/r/$2; }
c cbturbomax/taiwan-samurai tw gh-pages; c cbturbomax/beauty-samurai beauty; c Shogun-CB/shogun-cb.github.io hub; c cbturbomax/export-samurai exp; c cbturbomax/screening-samurai screen
for v in before after; do cp -r /tmp/r/tw /tmp/w/$v/tw; cp -r /tmp/r/beauty/docs /tmp/w/$v/beauty; cp -r /tmp/r/hub /tmp/w/$v/hub; cp -r /tmp/r/exp /tmp/w/$v/exp; cp -r /tmp/r/screen /tmp/w/$v/screen; done
[ -f bench/data/sites.tgz ] && tar xzf bench/data/sites.tgz -C /tmp/w   # before/…·after/… 를 덮어쓴다
ls /tmp/w/*
