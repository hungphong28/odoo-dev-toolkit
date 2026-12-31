'use strict';
const assert = require('node:assert/strict');
const READ = new Set(['get_views','get_view','fields_get','read','search','search_read','search_count','web_read','web_search_read','read_group','web_read_group','name_search','get_context','context_get','get_user_menu_items','get_systray_mail','get_session_info','get_action','load','get_list_view_action','get_formview_action','get_favorite','get_filters','get_default','default_get','get_company_currency','get_currencies','has_group','has_groups','check_access_rights','systray_get_activities','get_activity_data']);
function allowed(origin, req) {
 let u; try { u=new URL(req.url); } catch {return false;}
 if(u.origin!==origin || u.username || u.password) return false;
 const p=u.pathname; const method=req.method;
 if(/%[0-9a-f]{2}/i.test(p)) {
  // Known Odoo image routes; encoded display filename characters only.
  return (method==='GET'||method==='HEAD')
    && /^\/web\/image\/(?:website\/[1-9]\d*\/logo|[1-9]\d*-[a-f0-9]{6,64})\/(?:[a-z0-9_.-]|%20|%2c|%28|%29)+$/i.test(p);
 }
 // Block known state-changing public routes, including via GET.
 if(/^\/(?:web\/database|web\/session\/(?:logout|destroy)|web\/dataset\/call_button|web\/action\/run|web\/export|report\/download|payment|shop|mail\/unsubscribe|auth_signup)(?:\/|$)/.test(p)) return false;
 if(method==='GET' || method==='HEAD') {
  return /^\/(?:$|web(?:\/|$)|odoo(?:\/|$)|websocket(?:\/|$))/.test(p)
    || /^\/[a-zA-Z0-9_]+\/static\/[a-zA-Z0-9_./@-]+$/.test(p)
    || /^\/[a-z]{2}(?:_[A-Z]{2})?\/web\/login\/?$/.test(p)
    || /^\/website\/translations\/[a-f0-9]{40,64}$/.test(p)
    || p==='/bus/websocket_worker_bundle';
 }
 if(method!=='POST') return false;
 if(p==='/web/login') return req.loginAllowed===true;
 if(['/web/session/get_session_info','/web/action/load','/web/webclient/version_info'].includes(p)) return true;
 // Exact Odoo startup/read endpoints only after the account and database have been verified.
 if(req.sessionVerified===true && ['/mail/data','/mail/inbox/messages'].includes(p)) return true;
 if(p==='/web/dataset/call_kw'||p.startsWith('/web/dataset/call_kw/')) {
  try {
   const params=JSON.parse(req.body).params;
   if(typeof params.model!=='string'||typeof params.method!=='string'||(p!=='/web/dataset/call_kw'&&p!==`/web/dataset/call_kw/${params.model}/${params.method}`))return false;
   if(READ.has(params.method))return true;
   // Operator-reviewed project exceptions are exact pairs for this source commit.
   // No wildcard, arbitrary args, extra kwargs, pre-auth calls, or mutation allowance.
   // Search Panel calls require a reviewed exact pair and verified session.
   if(['search_panel_select_range','search_panel_select_multi_range'].includes(params.method)){
    if(req.sessionVerified!==true||!Array.isArray(req.readRpcMethods))return false;
    if(!req.readRpcMethods.some(x=>x&&x.model===params.model&&x.method===params.method))return false;
    if(!Array.isArray(params.args)||params.args.length!==1||typeof params.args[0]!=='string'||!/^[a-z_][a-z0-9_]{0,127}$/.test(params.args[0]))return false;
    const kw=params.kwargs??{};
    if(!kw||typeof kw!=='object'||Array.isArray(kw))return false;
    const domains=['search_domain','category_domain','filter_domain','comodel_domain'];
    const flags=['enable_counters','expand','hierarchize'];
    const keys=new Set(['context','limit','group_by','group_domain',...domains,...flags]);
    if(Object.keys(kw).some(k=>!keys.has(k)))return false;
    if('context' in kw&&(!kw.context||typeof kw.context!=='object'||Array.isArray(kw.context)))return false;
    if(domains.some(k=>k in kw&&!Array.isArray(kw[k])))return false;
    if(flags.some(k=>k in kw&&typeof kw[k]!=='boolean'))return false;
    if('limit' in kw&&kw.limit!==null&&(!Number.isInteger(kw.limit)||kw.limit<0||kw.limit>10000))return false;
    if('group_by' in kw&&kw.group_by!==false&&kw.group_by!==null&&(typeof kw.group_by!=='string'||!/^[a-z_][a-z0-9_]{0,127}$/.test(kw.group_by)))return false;
    if('group_domain' in kw&&kw.group_domain!==null&&typeof kw.group_domain!=='object')return false;
    return true;
   }
   const kwargs=params.kwargs??{};
   if(req.sessionVerified!==true||!Array.isArray(req.readRpcMethods)||!/^get_[a-z][a-z0-9_]{0,75}$/.test(params.method)||!Array.isArray(params.args)||params.args.length!==0||!kwargs||typeof kwargs!=='object'||Array.isArray(kwargs)||Object.keys(kwargs).some(k=>k!=='context'))return false;
   if('context' in kwargs&&(!kwargs.context||typeof kwargs.context!=='object'||Array.isArray(kwargs.context)))return false;
   return req.readRpcMethods.some(x=>x&&x.model===params.model&&x.method===params.method);
  } catch {return false;}
 }
 return false;
}
function verifySession(info, expected) {
 assert.ok(info && Number.isInteger(info.uid) && info.uid>0, 'authenticated_session');
 assert.equal(info.db,expected.database,'wrong_database');
 const major=Array.isArray(info.server_version_info)?Number(info.server_version_info[0]):Number(String(info.server_version||'').split('.')[0]);
 assert.equal(major,expected.odoo_version,'wrong_odoo_major');
}
// External website decorations are replaced locally, never requested over the network.
function omittedDecoration(req) {
 let u; try {u=new URL(req.url);} catch {return null;}
 if(req.method!=='GET'||u.username||u.password)return null;
 // Exact project-approved image paths are fulfilled locally; never fetched.
 if(req.resourceType==='image' && typeof req.origin==='string'
    && u.origin!==req.origin && Array.isArray(req.imageOmissions)
    && req.imageOmissions.includes(u.origin+u.pathname)) return 'image';
 if(u.origin==='https://fonts.googleapis.com' && ['/css','/css2'].includes(u.pathname) && req.resourceType==='stylesheet') return 'stylesheet';
 if(u.origin==='https://www.google.com' && u.pathname==='/maps/embed' && req.resourceType==='document') return 'map';
 return null;
}
module.exports={allowed,verifySession,omittedDecoration};
