'use strict';
// Isolated delivery probe only. Only a disposable test fixture may change in memory.
const http = require('node:http');
const {createHmac, timingSafeEqual} = require('node:crypto');
const route = '/api/mp/webhook';

function verify(req, url, secret) {
  const ids = url.searchParams.getAll('data.id');
  const rid = req.headers['x-request-id'] || '';
  const pair = (req.headers['x-signature'] || '').split(',').map(v => v.trim());
  const ts = pair.find(v => /^ts=\d{10}(?:\d{3})?$/.test(v))?.slice(3);
  const mac = pair.find(v => /^v1=[0-9a-f]{64}$/i.test(v))?.slice(3);
  if (ids.length !== 1 || !/^[a-z0-9_-]{1,128}$/i.test(ids[0]) ||
      !/^[a-z0-9_-]{1,128}$/i.test(rid) || pair.length !== 2 || !ts || !mac ||
      Math.abs(Date.now()/1000 - Number(ts.slice(0,10))) > 300) return false;
  const text = 'id:'+ids[0].toLowerCase()+';request-id:'+rid+';ts:'+ts+';';
  return timingSafeEqual(createHmac('sha256',secret).update(text).digest(), Buffer.from(mac,'hex'));
}

function server(secret, demo=null) {
  return http.createServer({requestTimeout:15000,headersTimeout:10000}, async (req,res) => {
    function end(code, status) {
      res.writeHead(code, {'Content-Type':'application/json','Cache-Control':'no-store'});
      res.end(JSON.stringify({mode:'test', status}));
    }
    try {
      const url = new URL(req.url,'http://localhost');
      if (req.method==='GET' && url.pathname==='/healthz') return end(200,'ok');
      if(demo && req.method==='GET' && url.pathname===demo.path){
        res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store',
          'Referrer-Policy':'no-referrer','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self' https://www.mercadopago.com.br; frame-ancestors 'none'"});
        const state=demo.status();
        return res.end(`<!doctype html><html lang="pt-BR"><meta name="viewport" content="width=device-width,initial-scale=1"><title>IVEPLAY · Teste</title>
<style>body{margin:12vh auto;max-width:420px;background:#100f10;color:#fafafa;padding:24px;font:18px/1.5 system-ui}h1,b{color:#ffd374}button{background:#ffd374;color:#161411;border:none;padding:16px;width:100%;font:inherit;border-radius:12px}</style>
<b>IVEPLAY · AMBIENTE DE TESTE</b><h1>${state.licensed?'Licença simulada ativa':'Simular licença'}</h1>
<p>MAC fictício · ${state.mac}</p><p>3 meses · R$ 5,00 fictícios</p>
<p>Use somente cartão e dados de teste do Mercado Pago. Nenhum aparelho real será alterado.</p>
${state.licensed?'':'<form method="post"><button>Iniciar compra de teste</button></form><p>Após a simulação, volte aqui e atualize a página.</p>'}</html>`);
      }
      if(demo && req.method==='POST' && url.pathname===demo.path){
        if(req.headers.origin!=='https://iveplay-mp-webhook-teste.onrender.com'||demo.status().licensed)return end(403,'blocked');
        try{
          const location=await demo.open();
          res.writeHead(303,{Location:location,'Cache-Control':'no-store','Referrer-Policy':'no-referrer'});
          return res.end();
        }catch(e){return end(409,/^(expired|seller_unverified|order_unverified|provider_[0-9]{3})$/.test(e.message)?e.message:'unavailable');}
      }
      if (url.pathname !== route) return end(404,'unknown');
      if (req.method==='GET') return end(200,secret?.length>=16?'test_receiver':'awaiting_secret');
      if (req.method!=='POST') return end(405,'post_only');
      if (!req.headers['x-signature']) return end(401,'unsigned');
      if (!secret || secret.length < 16) return end(503,'awaiting_secret');
      if (!verify(req,url,secret)) return end(401,'invalid_signature');
      const chunks=[];
      let size=0;
      for await (const chunk of req) {
        size+=chunk.length;
        if (size>65536) return end(413,'oversize');
        chunks.push(chunk);
      }
      const body=JSON.parse(Buffer.concat(chunks).toString());
      if (body?.type!=='order' || body.live_mode!==false ||
          String(body.data?.id).toLowerCase()!==url.searchParams.get('data.id').toLowerCase())
        return end(422,'test_order_required');
      if(demo && String(body.user_id)===demo.seller && body.action==='order.processed'){
        try {await demo.confirm(body.data.id);} catch {return end(503,'retry');}
      }
      console.log('Signed test order notification received.');
      return end(200,'test_received');
    } catch {return end(400,'invalid');}
  });
}
module.exports=server;
if(require.main===module) server(process.env.IVEPLAY_MP_WEBHOOK_SECRET,require('./trial.cjs')(process.env))
  .listen(Number(process.env.PORT || 10000),'0.0.0.0',()=>console.log('IVEPLAY test receiver online'));
