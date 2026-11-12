// UNINSTALLED injected context-menu dispatcher. No ambient Chrome, menu creation,
// startup reads or permission requests. The eventual worker owns menu lifecycle.
// A Chrome gesture and host-local consent are separate; hasGrant is an injected
// cooperating check, NOT a Chrome/OS/host identity proof. Receipt = HOST preview.
export const SELECTION_MENU = 'imperium-selected-text-preview';
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
function field(object, name) {
  if (!object || typeof object !== 'object') throw Error();
  const d = Object.getOwnPropertyDescriptor(object,name);
  if (!d) return undefined;
  if (!Object.hasOwn(d,'value')) throw Error();
  return d.value;
}
function page(url, origin) {
  if (typeof url !== 'string' || url.length > 4096 || /[\u0000-\u0020\u007f]/.test(url)) return false;
  const parsed = new URL(url);
  return parsed.protocol === 'https:' && !parsed.username && !parsed.password && parsed.origin === origin;
}
export function createSelectionGesture({allowedOrigin, hasGrant, newId, port}) {
  if (typeof allowedOrigin !== 'string' || !page(allowedOrigin,allowedOrigin)
      || new URL(allowedOrigin).origin !== allowedOrigin || new URL(allowedOrigin).port !== '' || typeof hasGrant !== 'function'
      || typeof newId !== 'function' || typeof port?.capture !== 'function'
      || typeof port?.cancel !== 'function' || typeof port?.close !== 'function') throw Error('selection-gesture-refused');
  let active=null, closed=false, retiring=false, terminalPending=false;
  function settle(op, value=null) {
    if (active !== op) return;
    active=null; op.resolve(value);
  }
  function stop(terminal=false) {
    if (retiring) { if (terminal) {closed=true;terminalPending=true;} return; }
    if (closed) return;
    if (terminal) closed=true;
    const op=active; active=null; retiring=true;
    op?.resolve(null);
    try { terminal ? port.close() : port.cancel(); } catch {}
    finally {
      if (!terminal && terminalPending) {
        terminalPending=false;try {port.close();} catch {}
      }
      terminalPending=false;retiring=false;
    }
  }
  function current(op) { return active === op && !closed; }
  return Object.freeze({
    // Configuration only: caller must create this item through reviewed worker
    // setup. Do not include selected text in menu titles, badges or diagnostics.
    menu() { return Object.freeze({id:SELECTION_MENU,title:'Preview selected text in Imperium',
      contexts:Object.freeze(['selection']),documentUrlPatterns:Object.freeze([allowedOrigin+':443/*'])}); },
    status() { return Object.freeze({phase:closed?'closed':retiring?'retiring':active?'active':'idle'}); },
    click(info, clickedTab) {
      if (closed || active || retiring) return Promise.resolve(null);
      let resolve;const result=new Promise(done=>{resolve=done;});const op={resolve};active=op;
      let tab;
      try {
        // Own data descriptors only, snapshot BEFORE any injected callback.
        const id=field(clickedTab,'id'),url=field(clickedTab,'url'),incognito=field(clickedTab,'incognito');
        const menu=field(info,'menuItemId'),editable=field(info,'editable'),frame=field(info,'frameId'),pageUrl=field(info,'pageUrl'),frameUrl=field(info,'frameUrl');
        if (menu !== SELECTION_MENU || editable !== false || frame !== 0 || incognito !== false
            || (frameUrl !== undefined && frameUrl !== pageUrl)
            || !Number.isSafeInteger(id) || id<0 || id>2147483647 || !page(url,allowedOrigin)
            || pageUrl !== url) throw Error();
        tab=Object.freeze({id,url});
        if (!current(op)) return result;
        if (hasGrant(allowedOrigin)!==true || !current(op)) {settle(op);return result;}
        const captureId=newId();
        if (!current(op) || typeof captureId!=='string' || !UUID.test(captureId)) {settle(op);return result;}
        if (hasGrant(allowedOrigin)!==true || !current(op)) {settle(op);return result;}
        Promise.resolve(port.capture(tab,captureId)).then(receipt=>{
          if (!current(op)) return;
          try {
            const keys=Object.keys(receipt).sort().join(',');
            if(keys!=='authority,id,preview_id,session,status,type')throw Error();
            const copy={};for(const key of Object.keys(receipt))copy[key]=field(receipt,key);
            if(copy.type!=='selection-receipt'||copy.status!=='preview-pending'||copy.authority!=='preview-only'
                || copy.id!==captureId || typeof copy.session!=='string'||!UUID.test(copy.session)
                || typeof copy.preview_id!=='string'||!UUID.test(copy.preview_id))throw Error();
            settle(op,Object.freeze(copy));
          }catch{settle(op);}
        },()=>settle(op));
      } catch {settle(op);}
      return result;
    },
    cancel(){stop();}, revoke(){stop();}, close(){stop(true);}
  });
}
