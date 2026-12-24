MAXAGE=0 node bench/server.mjs /tmp/w 8443 & sleep 1
node bench/${TOOL:-run}.mjs https://localhost:8443 /tmp/out/$NAME.json $JOBS
