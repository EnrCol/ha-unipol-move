import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
const registry = new Map();
const window = {location:{origin:'https://ha.example.test'}};
const sandbox={HTMLElement:class{},customElements:{get:key=>registry.get(key),define:(key,cls)=>registry.set(key,cls)},window,URL,setTimeout,clearTimeout,console};
vm.runInNewContext(readFileSync(new URL('../custom_components/unipol_move/www/unipol-move-card.js',import.meta.url),'utf8'),sandbox);
const Card=registry.get('unipol-move-card');
function card() { const c=new Card(); c._config={entity:'sensor.unipol_move_storico_fatture'}; c.isConnected=true; return c; }
test('original invoices without tolls retain open and download actions',()=>{
 const html=card()._invoice({numero:'123',pdf_disponibile:true,transiti:0,scadenza:'2026-12-22'});
 assert.match(html,/Apri PDF/);assert.match(html,/Scarica PDF/);assert.match(html,/Scadenza: 22\/12\/2026/);assert.doesNotMatch(html,/Apri rendiconto/);
});
test('original invoice and toll report remain distinct',()=>{
 const html=card()._invoice({numero:'123',pdf_disponibile:true,transiti:1,targhe:[]});
 assert.equal((html.match(/class="action-pair"/g)||[]).length,2);assert.match(html,/data-doc="fattura">Apri PDF/);assert.match(html,/data-doc="fattura">Scarica PDF/);assert.match(html,/Apri rendiconto/);assert.match(html,/Scarica rendiconto/);
});
test('signed download preserves path and rejects cross-origin signatures',async()=>{
 const c=card();let clicked=null;const path='/api/unipol_move/fattura/sensor.unipol_move_storico_fatture/123';
 c._clickDownload=(url,name)=>{clicked={url,name};};c._hass={callWS:async req=>{assert.equal(req.expires,120);assert.equal(req.path,path+'?download=1');return {path:req.path+'&authSig=example'};}};
 await c._downloadSigned(path,'fattura.pdf',c._config.entity);assert.equal(clicked.url,path+'?download=1&authSig=example');
 c._hass.callWS=async()=>({path:'//evil.example'+path+'?download=1&authSig=example'});await assert.rejects(c._downloadSigned(path,'fattura.pdf',c._config.entity));
 c._hass.callWS=async()=>({path:'/other?download=1&authSig=example'});await assert.rejects(c._downloadSigned(path,'fattura.pdf',c._config.entity));
});

test('document selection keeps invoice and report actions separate',()=>{
 const c=card();const f={numero:'123',pdf_disponibile:true,transiti:1,targhe:[]};
 c._config.documenti='fatture';let html=c._invoice(f);assert.match(html,/Apri PDF/);assert.match(html,/Scarica PDF/);assert.doesNotMatch(html,/rendiconto/);
 c._config.documenti='rendiconti';html=c._invoice(f);assert.match(html,/Apri rendiconto/);assert.match(html,/Scarica rendiconto/);assert.doesNotMatch(html,/data-doc="fattura"/);
});

test('report list excludes invoices without transits and keeps pending reports',()=>{
 const c=card();c._open=null;c.shadowRoot={innerHTML:'',querySelectorAll:()=>[]};c._hass={states:{[c._config.entity]:{attributes:{fatture:[{numero:'REPORT123',anno:2026,pdf_disponibile:true,transiti:1},{numero:'INVOICE456',anno:2026,pdf_disponibile:true,transiti:0}],da_addebitare:{transiti:1,importo:2}}}}};
 c._config.documenti='rendiconti';c._renderInvoices();assert.match(c.shadowRoot.innerHTML,/REPORT123/);assert.doesNotMatch(c.shadowRoot.innerHTML,/INVOICE456|data-doc="fattura"/);assert.match(c.shadowRoot.innerHTML,/data-num="da_addebitare"/);assert.match(c.shadowRoot.innerHTML,/2026 · 1 rendiconto/);
 c._config.documenti='fatture';c._renderInvoices();assert.match(c.shadowRoot.innerHTML,/INVOICE456/);assert.doesNotMatch(c.shadowRoot.innerHTML,/data-num="da_addebitare"|Apri rendiconto|Scarica rendiconto/);
});

 test('parking-only invoices keep their report and original PDF actions',()=>{
 const c=card(); c._config.documenti='rendiconti'; const f={numero:'PARK',anno:2026,pdf_disponibile:true,transiti:0,movimenti:1,soste:1,pedaggi:0,parcheggi:2,costi_fissi:1};
 assert.match(c._invoice(f),/Apri rendiconto/);assert.match(c._invoice(f),/parcheggi/);assert.doesNotMatch(c._invoice(f),/data-doc="fattura"/);
 c._open=null;c.shadowRoot={innerHTML:'',querySelectorAll:()=>[]};c._hass={states:{[c._config.entity]:{attributes:{fatture:[f]}}}};c._renderInvoices();assert.match(c.shadowRoot.innerHTML,/PARK/);
 });
