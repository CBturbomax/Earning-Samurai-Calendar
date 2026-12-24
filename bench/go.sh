MAXAGE=0 node bench/server.mjs /tmp/w 8443 & sleep 1
J=""
for v in ${V:-before after}; do J="$J $v/earn:/$v/earn/ $v/tw:/$v/tw/ $v/beauty:/$v/beauty/ $v/tech:/$v/hub/tech-samurai/ $v/hub:/$v/hub/ $v/exps:/$v/exp/samyang/ $v/screen:/$v/screen/"; done
node bench/run.mjs https://localhost:8443 /tmp/out/r.json $J
