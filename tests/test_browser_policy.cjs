'use strict';
const {test}=require('node:test');const assert=require('node:assert/strict');const {allowed,verifySession,omittedDecoration}=require('../browser/policy.cjs');
const o='https://dev.example.invalid';const req=(path,method='GET',body,loginAllowed=false)=>({url:new URL(path,o).href,method,body,loginAllowed});
test('origin and protocol isolation',()=>{assert(allowed(o,req('/web/login?db=dev')));for(const u of ['https://prod.example.invalid/web/login','https://dev.example.invalid.evil.test/web','http://dev.example.invalid/web'])assert(!allowed(o,{url:u,method:'GET'}));});
test('blocked mutations and login only during explicit auth',()=>{for(const p of ['/web/database/drop','/web/session/logout','/web/dataset/call_button','/web/action/run','/payment','/web/%64atabase/drop','/web/%252fdatabase/drop'])assert(!allowed(o,req(p)));assert(!allowed(o,req('/web/login','POST')));assert(allowed(o,req('/web/login','POST','',true)));assert(!allowed(o,req('/web/session/destroy','POST')));});
test('RPC allowlist and matching path',()=>{for(const m of ['create','write','unlink','action_confirm','sudo'])assert(!allowed(o,req('/web/dataset/call_kw','POST',JSON.stringify({params:{model:'sale.order',method:m}}))));const b=JSON.stringify({params:{model:'sale.order',method:'web_read'}});assert(allowed(o,req('/web/dataset/call_kw/sale.order/web_read','POST',b)));assert(!allowed(o,req('/web/dataset/call_kw/sale.order/write','POST',b)));assert(!allowed(o,req('/web/dataset/call_kw','POST','broken')));});
test('session exact DB, uid and Odoo version',()=>{const expected={database:'demo_dev',odoo_version:18};const s={uid:7,db:'demo_dev',server_version_info:[18,0]};verifySession(s,expected);for(const x of [{db:'prod'},{uid:false},{server_version_info:[19,0]},{db:null}])assert.throws(()=>verifySession({...s,...x},expected));verifySession({...s,server_version_info:undefined,server_version:'18.0'},expected);});

test('Odoo localized login and static asset paths are read-only',()=>{for(const p of ['/en/web/login','/zh_CN/web/login','/kaida_website/static/src/fonts/mulish-bold.ttf','/base/static/img/country_flags/us.png','/website/translations/a5e8543affda14e9fe13de98891bbf0e3eb2d089','/bus/websocket_worker_bundle?v=18.0-3']){assert(allowed(o,req(p)));assert(!allowed(o,req(p,'POST')));}for(const p of ['/en/web/database/drop','/base/static/%2e%2e/foo','/website/translations/not-a-hash'])assert(!allowed(o,req(p)));});
test('auth RPC isolated from browser route, verified backend reads only',()=>{assert(!allowed(o,req('/web/session/authenticate','POST','{}')));for(const path of ['/mail/data','/mail/inbox/messages']){assert(!allowed(o,req(path,'POST','{}')));assert(allowed(o,{...req(path,'POST','{}'),sessionVerified:true}));}assert(!allowed(o,{...req('/mail/message/post','POST','{}'),sessionVerified:true}));});
test('optional decorations are local-only and specific',()=>{const font={url:'https://fonts.googleapis.com/css2?family=Mulish',method:'GET',resourceType:'stylesheet'};assert.equal(omittedDecoration(font),'stylesheet');assert(!allowed(o,font));const map={url:'https://www.google.com/maps/embed?pb=test',method:'GET',resourceType:'document'};assert.equal(omittedDecoration(map),'map');assert(!allowed(o,map));for(const q of [{...map,url:'https://www.google.com/recaptcha/api2/anchor'},{...map,method:'POST'},{...font,resourceType:'script'},{...font,url:'https://fonts.googleapis.com.evil.invalid/css2'}])assert.equal(omittedDecoration(q),null);});

test('reviewed RPC exact model+method, authenticated, empty args/context only',()=>{
 const methods=[{model:'custom.demo',method:'get_status'}];const body=(model='custom.demo',method='get_status',args=[],kwargs={context:{lang:'en_US'}})=>JSON.stringify({params:{model,method,args,kwargs}});
 const request={...req('/web/dataset/call_kw/custom.demo/get_status','POST',body()),sessionVerified:true,readRpcMethods:methods};
 assert(allowed(o,request));assert(allowed(o,{...request,url:o+'/web/dataset/call_kw'}));
 for(const q of [{...request,sessionVerified:false},{...request,readRpcMethods:[]},{...request,url:o+'/web/dataset/call_kw/other.demo/get_status',body:body('other.demo')},{...request,body:body('other.demo')},{...request,body:body('custom.demo','get_status',[7])},{...request,body:body('custom.demo','get_status',[],{force:true})},{...request,body:body('custom.demo','get_status',[],{context:[]})},{...request,url:o+'/web/dataset/call_kw/custom.demo/write',body:body('custom.demo','write'),readRpcMethods:[{model:'custom.demo',method:'write'}]},{...request,url:'https://prod.example.invalid/web/dataset/call_kw/custom.demo/get_status'}])assert(!allowed(o,q));
});

test('encoded Odoo image filenames are constrained to safe GET/HEAD routes',()=>{
 for(const path of ['/web/image/website/1/logo/Example%20Ltd%2C%20Co.','/web/image/42-1234abcd/logo%20%281%29.webp']){
  assert(allowed(o,req(path)));assert(allowed(o,req(path,'HEAD')));assert(!allowed(o,req(path,'POST')));
 }
 for(const path of ['/web/image/website/1/logo/a%2fb','/web/image/website/1/logo/a%5cb','/web/image/website/1/logo/a%252fb','/web/image/website/1/logo/%2e%2e%2fsecret','/web/database/manager%20x','/web/session/logout%20x','/web/image/other/a%20b'])assert(!allowed(o,req(path)));
});
test('project-specific external images are omitted locally only',()=>{
 const url='https://assets.example.invalid/icons/help.svg';
 const r={url:url+'?cache=123',method:'GET',resourceType:'image',origin:o,imageOmissions:[url]};
 assert(!allowed(o,r));assert.equal(omittedDecoration(r),'image');
 for(const q of [{...r,resourceType:'script'},{...r,method:'POST'},{...r,url:url+'/other'},{...r,imageOmissions:[]},{...r,url:'https://assets.example.invalid.evil.invalid/icons/help.svg'},{...r,origin:'https://assets.example.invalid'}])assert.equal(omittedDecoration(q),null);
});

test('Search Panel requires exact reviewed pair and verified session',()=>{
 const model='res.partner';
 const method='search_panel_select_range';
 const methods=[{model,method}];
 const body=(args=['country_id'],kwargs={context:{},search_domain:[],enable_counters:true,limit:200},m=model,f=method)=>
  JSON.stringify({params:{model:m,method:f,args,kwargs}});
 const r={...req(`/web/dataset/call_kw/${model}/${method}`,'POST',body()),sessionVerified:true,readRpcMethods:methods};
 assert(allowed(o,r));
 assert(allowed(o,{...r,url:o+'/web/dataset/call_kw'}));
 for(const q of [
  {...r,sessionVerified:false},
  {...r,readRpcMethods:[]},
  {...r,body:body([])},
  {...r,body:body(['country_id',7])},
  {...r,body:body(['country_id.name'])},
  {...r,body:body(['country_id'],{force:true})},
  {...r,body:body(['country_id'],{search_domain:'invalid'})},
  {...r,body:body(['country_id'],{enable_counters:'yes'})},
  {...r,body:body(['country_id'],{limit:-1})},
  {...r,body:body(['country_id'],{limit:10001})},
  {...r,body:body(['country_id'],{context:[]})},
  {...r,body:body(['country_id'],{},'sale.order')},
  {...r,url:o+'/web/dataset/call_kw/sale.order/'+method},
  {...r,url:'https://prod.example.invalid/web/dataset/call_kw'},
  {...r,body:body(['country_id'],{},model,'write')},
 ])assert(!allowed(o,q));
});

test('Search Panel multi-range is separately reviewed',()=>{
 const model='res.partner';
 const method='search_panel_select_multi_range';
 const r={
  ...req(`/web/dataset/call_kw/${model}/${method}`,'POST',
   JSON.stringify({params:{model,method,args:['category_id'],kwargs:{context:{},group_by:'parent_id',group_domain:{},limit:200}}})),
  sessionVerified:true,
  readRpcMethods:[{model,method}]
 };
 assert(allowed(o,r));
 assert(!allowed(o,{...r,readRpcMethods:[{model,method:'search_panel_select_range'}]}));
});
