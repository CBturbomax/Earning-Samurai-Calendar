// GitHub Pages 흉내: http2, gzip, max-age=600, ETag.  node server.mjs <폴더> <포트>
import http2 from 'http2';import fs from 'fs';import path from 'path';import zlib from 'zlib';import crypto from 'crypto';
const [,,root,port]=process.argv,cache=new Map();
const T={'.html':'text/html; charset=utf-8','.js':'application/javascript; charset=utf-8','.mjs':'application/javascript','.css':'text/css; charset=utf-8','.json':'application/json; charset=utf-8','.png':'image/png','.jpg':'image/jpeg','.svg':'image/svg+xml','.woff2':'font/woff2','.txt':'text/plain; charset=utf-8'};
function get(p){let f=path.join(root,p);if(cache.has(f))return cache.get(f);if(!fs.existsSync(f))return null;if(fs.statSync(f).isDirectory())f=path.join(f,'index.html');if(!fs.existsSync(f))return null;
 const b=fs.readFileSync(f),ext=path.extname(f),z=/html|javascript|css|json|svg|text/.test(T[ext]||'');const r={type:T[ext]||'application/octet-stream',body:z?zlib.gzipSync(b,{level:6}):b,gz:z,etag:'"'+crypto.createHash('md5').update(b).digest('hex')+'"'};cache.set(f,r);cache.set(path.join(root,p),r);return r;}
http2.createSecureServer({key:fs.readFileSync('/tmp/k.pem'),cert:fs.readFileSync('/tmp/c.pem'),allowHTTP1:true},(q,s)=>{
 const u=new URL(q.url,'https://x');const r=get(decodeURIComponent(u.pathname));if(!r){s.writeHead(404);return s.end('no');}
 const h={'content-type':r.type,etag:r.etag,'cache-control':'max-age='+(process.env.MAXAGE||'600'),'access-control-allow-origin':'*'};
 if(q.headers['if-none-match']===r.etag){s.writeHead(304,h);return s.end();}
 if(r.gz)h['content-encoding']='gzip';h['content-length']=r.body.length;s.writeHead(200,h);s.end(r.body);}).listen(+port,()=>console.log('서버',port));
