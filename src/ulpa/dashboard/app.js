'use strict';
(() => {
  let token = '';
  let busy = false;
  const $ = id => document.getElementById(id);
  const text = (node, value) => { node.textContent = value === null || value === undefined ? 'UNKNOWN' : String(value); };
  const safe = value => value === null || value === undefined ? 'UNKNOWN' : String(value);
  const message = (value, kind) => { const n=$('auth-message'); text(n,value); n.className='message '+(kind||''); };
  async function api(path) {
    const response = await fetch(path,{method:'GET',cache:'no-store',headers:{Authorization:'Bearer '+token,Accept:'application/json'}});
    const body = await response.json().catch(()=>({}));
    if(!response.ok) throw new Error(body.reason||body.detail||('HTTP_'+response.status));
    return body;
  }
  function metric(id,value){text($(id),value);}
  function renderGates(status) {
    const entries=[
      ['Runtime recorder',status.runtime_recorder],
      ['Provider adapters',status.provider_adapters],
      ['Billing reconciliation',status.billing_reconciliation],
      ['Signed SCAR',status.signed_scar],
      ['Production certification',status.production_certification]
    ];
    const root=$('gate-grid');root.replaceChildren();
    entries.forEach(([name,value])=>{const card=document.createElement('div');card.className='gate';const label=document.createElement('span');text(label,name);const val=document.createElement('strong');text(val,value);card.append(label,val);root.append(card);});
  }
  function renderComparison(data) {
    const root=$('comparison');root.replaceChildren();
    const rows=Array.isArray(data.models)?data.models:[];
    if(!rows.length){const p=document.createElement('p');p.className='empty';text(p,'No invocation records passed independent ULPA verification. Unverified and unknown records are excluded.');root.append(p);return;}
    const table=document.createElement('table');const head=document.createElement('thead');const hr=document.createElement('tr');
    ['Provider','Exact model','Verified calls','Input tokens','Output tokens','Billed cost (micro-units)'].forEach(label=>{const th=document.createElement('th');text(th,label);hr.append(th);});head.append(hr);table.append(head);
    const body=document.createElement('tbody');
    rows.forEach(row=>{const tr=document.createElement('tr');const values=[row.provider,row.model,row.verified_invocations,row.complete_totals&&row.complete_totals.input_tokens,row.complete_totals&&row.complete_totals.output_tokens,JSON.stringify(row.cost_microunits_by_currency||{})];values.forEach(value=>{const td=document.createElement('td');text(td,value);tr.append(td);});body.append(tr);});
    table.append(body);root.append(table);
    const note=document.createElement('p');note.className='hint';text(note,'Excluded events: '+safe(data.excluded_events)+'. Cost totals include only records carrying accepted billed-cost evidence.');root.append(note);
  }
  function renderEvents(data) {
    const root=$('events');root.replaceChildren();
    const rows=Array.isArray(data.events)?data.events:[];
    if(!rows.length){const p=document.createElement('p');p.className='empty';text(p,'Ledger is empty. No provider invocation has been recorded.');root.append(p);return;}
    rows.forEach(event=>{const card=document.createElement('article');card.className='event';const head=document.createElement('div');head.className='event-head';const title=document.createElement('strong');text(title,safe(event.provider)+' / '+safe(event.model));const state=document.createElement('span');text(state,event.evidence_status);head.append(title,state);const meta=document.createElement('div');meta.className='event-meta';text(meta,'Outcome: '+safe(event.invocation_status)+' · Type: '+safe(event.event_type)+' · Input: '+safe(event.input_tokens)+' · Output: '+safe(event.output_tokens)+' · Retries: '+safe(event.retry_count));const ref=document.createElement('code');text(ref,'invocation_ref: '+safe(event.invocation_ref));card.append(head,meta,ref);root.append(card);});
  }
  async function refresh() {
    if(!token||busy)return;busy=true;$('refresh').disabled=true;message('Refreshing canonical ULPA ledger and evidence projections…');
    try {
      const [status,ledger,comparison,events]=await Promise.all([api('/v1/status'),api('/v1/ledger'),api('/v1/comparison'),api('/v1/events?limit='+$('event-limit').value)]);
      metric('metric-integrity',ledger.integrity);metric('metric-entries',ledger.entries+' ledger entries');
      metric('metric-verified',comparison.verified_invocations);metric('metric-excluded',comparison.excluded_events);
      metric('metric-head',ledger.head_hash?ledger.head_hash.slice(0,16)+'…':'GENESIS');
      renderGates(status);renderComparison(comparison);renderEvents(events);
      $('connection-dot').className='dot online';text($('connection-state'),'CONNECTED');message('Connected. Read-only dashboard projection loaded.','success');
      text($('last-updated'),'Last refresh: '+new Date().toISOString());
    } catch(error) {
      $('connection-dot').className='dot error';text($('connection-state'),'ERROR');
      message(error.message||'ULPA request failed.','error');
      if(/AUTH_REQUIRED|HTTP_401/.test(error.message)){token='';$('refresh').disabled=true;}
    } finally {busy=false;$('refresh').disabled=!token;}
  }
  $('connect-form').addEventListener('submit',event=>{event.preventDefault();token=$('api-token').value.trim();if(!token){message('Bearer token required.','error');return;}refresh();});
  $('disconnect').addEventListener('click',()=>{token='';$('api-token').value='';$('refresh').disabled=true;$('connection-dot').className='dot';text($('connection-state'),'DISCONNECTED');message('Disconnected. Token cleared from page memory.');});
  $('refresh').addEventListener('click',refresh);
  $('event-limit').addEventListener('change',refresh);
})();