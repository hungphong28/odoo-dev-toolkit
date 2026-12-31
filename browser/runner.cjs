'use strict';
const fs=require('node:fs');
const http=require('node:http');
const assert=require('node:assert/strict');
const {allowed,verifySession,omittedDecoration}=require('./policy.cjs');
const {chromium}=require('/opt/max-browser-qa/node_modules/playwright');
const {once}=require('node:events');
const cfg=JSON.parse(fs.readFileSync(0,'utf8'));
async function fakeServer(){
 const server=http.createServer((req,res)=>{
  const u=new URL(req.url,'http://localhost');
  if(u.pathname==='/web/login'){
   if(req.method==='POST'){res.writeHead(303,{'Location':'/odoo','Set-Cookie':'session=synthetic; Path=/; HttpOnly; SameSite=Strict'});return res.end();}
   res.setHeader('Content-Type','text/html');return res.end('<form class="d-none" style="display:none" method="post"><input name="login"><input name="password" type="password"><button type="submit">Login</button></form>');
  }
  if(u.pathname==='/web/session/authenticate' && req.method==='POST'){
   let data='';req.on('data',chunk=>data+=chunk);req.on('end',()=>{
    let params;try{params=JSON.parse(data).params;}catch{params={};}
    res.setHeader('Content-Type','application/json');if(params.db==='qa_demo'&&params.login==='demo'&&params.password==='synthetic'){
     res.setHeader('Set-Cookie','session=synthetic; Path=/; HttpOnly; SameSite=Strict');res.end(JSON.stringify({jsonrpc:'2.0',result:{uid:7}}));
    } else res.end(JSON.stringify({jsonrpc:'2.0',error:{code:100}}));
   });return;
  }
  if(u.pathname==='/odoo'){if(!req.headers.cookie?.includes('session=synthetic')){res.writeHead(303,{'Location':'/web/login'});return res.end();}res.setHeader('Content-Type','text/html');return res.end('<main class="o_web_client"><h1>QA demo</h1><button onclick="document.querySelector(\'h1\').textContent=\'Updated\'">Test</button></main><div id="rpc-status"></div><script>if(navigator.serviceWorker){console.error("Unexpected Service Worker capability");}fetch("/web/dataset/call_kw/qa.demo/get_status",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({jsonrpc:"2.0",method:"call",params:{model:"qa.demo",method:"get_status",args:[],kwargs:{context:{}}},id:4})}).then(r=>r.json()).then(x=>document.querySelector("#rpc-status").textContent=x.result)</script>');}
  if(u.pathname==='/web/dataset/call_kw/qa.demo/get_status'&&req.method==='POST'&&req.headers.cookie?.includes('session=synthetic')){
   res.setHeader('Content-Type','application/json');return res.end(JSON.stringify({jsonrpc:'2.0',result:'Ready'}));
  }
  if(u.pathname==='/web/session/get_session_info') {res.setHeader('Content-Type','application/json');return res.end(JSON.stringify({jsonrpc:'2.0',result:{uid:req.headers.cookie?7:false,db:'qa_demo',server_version_info:[18,0]}}));}
  res.writeHead(404);res.end();
 }); server.listen(0,'127.0.0.1'); await once(server,'listening');return server;
}
async function execute(){
 let server,browser,ctx; let stage='start'; const counters={console_errors:0,page_errors:0,http_errors:0,network_failures:0,rpc_errors:0,blocked_requests:0}; const jobs=[]; const blocked=[]; let loginAllowed=false,sessionVerified=false; const omitted={stylesheet:0,map:0,image:0};
 try {
 if(cfg.synthetic){server=await fakeServer();Object.assign(cfg,{url:`http://127.0.0.1:${server.address().port}`,database:'qa_demo',odoo_version:18,login:'demo',password:'synthetic',read_rpc_methods:[{model:'qa.demo',method:'get_status'}],checks:[{selector:'h1',text:'QA demo'},{selector:'#rpc-status',text:'Ready'}]});}
 const origin=new URL(cfg.url).origin;
 stage='launch'; browser=await chromium.launch({headless:true,chromiumSandbox:true,timeout:30000});
 ctx=await browser.newContext({ignoreHTTPSErrors:false,serviceWorkers:'block',acceptDownloads:false});
 // Keep browser-level Service Worker blocking enabled.
 // Advertise the unavailable capability before application scripts run.
 // No console errors are ignored and no network policy is relaxed.
 await ctx.addInitScript(()=>{
  const proto=Object.getPrototypeOf(navigator);
  if('serviceWorker' in proto){
   if(!Reflect.deleteProperty(proto,'serviceWorker')){
    Object.defineProperty(navigator,'serviceWorker',{
     value:undefined,configurable:false,writable:false
    });
   }
  }
 });
 if(cfg.synthetic) await ctx.tracing.start({screenshots:true,snapshots:true,sources:false});
 await ctx.routeWebSocket('**/*',ws=>ws.close());
 await ctx.route('**/*',r=>{
  const q=r.request(); if(allowed(origin,{url:q.url(),method:q.method(),body:q.postData(),loginAllowed,sessionVerified,readRpcMethods:cfg.read_rpc_methods||[]}))return r.continue();
  // Explicit optional resources are fulfilled locally, not passed to external hosts.
  const optional=omittedDecoration({url:q.url(),method:q.method(),resourceType:q.resourceType(),origin,imageOmissions:cfg.imageOmissions||[]});
  if(optional==='image'){omitted.image++;return r.fulfill({status:200,contentType:'image/svg+xml',body:'<svg xmlns="http://www.w3.org/2000/svg" width="1" height="1"/>'});}
  if(optional==='stylesheet'){omitted.stylesheet++;return r.fulfill({status:200,contentType:'text/css',body:'/* Outside QA scope */'});}
  if(optional==='map'&&q.frame().parentFrame()){omitted.map++;return r.fulfill({status:200,contentType:'text/html',body:'<!doctype html><title>External map excluded from QA</title>'});}
  counters.blocked_requests++;
  if(blocked.length<20){const u=new URL(q.url());let category=u.origin===origin?'same_origin':'cross_origin';let rpcMethod=null;if(u.origin===origin){const path=u.pathname;const m=path.match(/^\/(?:web\/(?:dataset\/call_kw|session|action|webclient)(?:\/[a-z_.]+)?|mail\/[a-z_]+(?:\/[a-z_]+)?|bus\/[a-z_]+|website\/[a-z_]+|[a-z_]+\/static)/);if(m)category=m[0];if(path.startsWith('/web/dataset/call_kw'))try{const v=JSON.parse(q.postData()).params.method;if(/^[a-z_][a-z0-9_]{0,60}$/i.test(v))rpcMethod=v;}catch{}}blocked.push({method:q.method(),category,rpc_method:rpcMethod});}
  return r.abort('blockedbyclient');
 });
 const page=await ctx.newPage();page.setDefaultTimeout(15000);page.setDefaultNavigationTimeout(20000);
 page.on('pageerror',()=>counters.page_errors++);page.on('console',m=>{if(m.type()==='error')counters.console_errors++});
 page.on('requestfailed',r=>{if(!/ERR_BLOCKED_BY_CLIENT|ERR_ABORTED/.test(r.failure()?.errorText||''))counters.network_failures++});
 page.on('response',r=>{if(r.status()>=400)counters.http_errors++;if(r.request().method()==='POST'&&(/\/web\/(dataset|session|action)\//.test(new URL(r.url()).pathname)||['/mail/data','/mail/inbox/messages'].includes(new URL(r.url()).pathname))){jobs.push(r.json().then(x=>{if(x.error)counters.rpc_errors++}).catch(()=>counters.rpc_errors++));}});
 const open=async(path)=>{const response=await page.goto(new URL(path,origin).href,{waitUntil:'domcontentloaded'});assert.ok(response&&response.ok(),'navigation_http');assert.equal(new URL(page.url()).origin,origin,'redirect_origin');};
 // A login page availability test is not an interactive frontend login UAT.
 if(!cfg.login||cfg.synthetic){
  stage='login_page';await open('/web/login?db='+encodeURIComponent(cfg.database));
  await page.locator('form input[name=login]').waitFor({state:'attached'});
  await page.locator('form input[name=password]').waitFor({state:'attached'});
 }
 if(cfg.login){
  // Official Odoo session authentication, using BrowserContext.request (shared cookies).
  // Auth uses no UI form injection, no password logging, no redirects and no external services.
  stage='authenticate_rpc';
  const auth=await ctx.request.post(new URL('/web/session/authenticate',origin).href,{data:{jsonrpc:'2.0',method:'call',params:{db:cfg.database,login:cfg.login,password:cfg.password},id:1},maxRedirects:0,timeout:20000});
  delete cfg.password;delete cfg.login;
  assert.ok(auth.ok(),'authentication_http');const authData=await auth.json();assert.ok(!authData.error&&Number.isInteger(authData.result?.uid)&&authData.result.uid>0,'authentication_denied_or_mfa_required');
  stage='session_before_ui';
  const session=await ctx.request.post(new URL('/web/session/get_session_info',origin).href,{data:{jsonrpc:'2.0',method:'call',params:{},id:2},maxRedirects:0,timeout:15000});
  assert.ok(session.ok(),'session_http');verifySession((await session.json()).result,cfg);sessionVerified=true;
  stage='backend_ui';
   const backendPath=cfg.backend_path??'/odoo';
   assert.ok(typeof backendPath==='string'&&/^\/odoo(?:\/action-[1-9][0-9]{0,9})?$/.test(backendPath),'invalid_backend_path');
   await open(backendPath);
   assert.equal(await page.evaluate(()=>typeof navigator.serviceWorker),'undefined','service_worker_capability');
await page.locator('.o_web_client').waitFor({state:'visible'});
  stage='read_only_checks';for(const check of cfg.checks||[]){if(check.path)await open(check.path);const el=page.locator(check.selector);await el.waitFor({state:'visible'});if(check.text!==undefined){await el.filter({hasText:check.text}).waitFor({state:'visible'});assert.ok((await el.innerText()).includes(check.text),'expected_text');}}
  stage='session_after_ui';const after=await page.evaluate(async()=>{const r=await fetch('/web/session/get_session_info',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',method:'call',params:{},id:3})});return (await r.json()).result;});verifySession(after,cfg);
 }
 if(cfg.synthetic){stage='synthetic_interaction';await page.getByText('Test',{exact:true}).click();assert.equal(await page.locator('h1').innerText(),'Updated');}
 stage='cdp';const cdp=await ctx.newCDPSession(page);await cdp.send('Performance.enable');const metrics=(await cdp.send('Performance.getMetrics')).metrics.filter(x=>['Timestamp','Documents','Nodes','JSHeapUsedSize','JSHeapTotalSize','TaskDuration','LayoutDuration','ScriptDuration','LayoutCount','RecalcStyleCount'].includes(x.name));const heap=await cdp.send('Runtime.getHeapUsage');await cdp.detach();
 await page.waitForTimeout(500);await Promise.all(jobs);
 stage='error_gate';assert.equal(Object.values(counters).reduce((a,b)=>a+b,0),0,'browser_errors');
 if(cfg.synthetic){await page.screenshot({path:'smoke.png'});await ctx.tracing.stop({path:'trace.zip'});}
 if(cfg.screenshot&&!cfg.synthetic)await page.screenshot({path:'screen.png'});
 const result={status:'PASS',scope:cfg.synthetic?'synthetic':cfg.authenticated?'authenticated_readonly':'login_page_only',database_verified:sessionVerified,odoo_major_verified:sessionVerified,auth_method:sessionVerified?'odoo_session_rpc':'none',login_form_ui_verified:false,external_resources_omitted:omitted,approved_rpc_pairs:(cfg.read_rpc_methods||[]).length,assertions:(cfg.synthetic||cfg.authenticated?1:0)+(cfg.checks||[]).length,counters,blocked,metrics,heap};
 stage='cleanup';await ctx.close();ctx=null;await browser.close();browser=null;
 return result;
 }catch(e){return {status:'FAIL',stage,counters,blocked,external_resources_omitted:omitted,error_type:e?.name||'Error'};}finally{if(ctx)await ctx.close().catch(()=>{});if(browser)await browser.close().catch(()=>{});if(server){server.closeAllConnections();server.close();}}
}
execute().then(result=>{process.stdout.write(JSON.stringify(result)+'\n');if(result.status!=='PASS')process.exitCode=1;}).catch(()=>{process.stdout.write('{"status":"FAIL","stage":"internal"}\n');process.exitCode=1;});
