// Offline operator console. All data comes from the same-origin FastAPI station.
const $ = id => document.getElementById(id);
const text = (id, value) => { $(id).textContent = String(value ?? '—'); };
const show = (id, yes) => { $(id).hidden = !yes; };
const tag = (id, label, tone = '') => { $(id).textContent = label; $(id).className = `tag ${tone}`; };
const incidents = new Map();
let selected = null, status = null, socket = null, connected = false, reachable = false;
let revision = 0, refreshing = false, busy = false, reconnect = null, streamKey = null;
let mediaKey = null, pendingDelete = null, holdDirty = false, settingsBusy = false, posePreviewKey = null;
const triggerName = i => ({open_palm:'Open palm',signal_for_help:'Signal for Help',welfare_check:'Welfare check'})[i?.trigger_type] || 'Open palm';
const isWelfare = i => i?.trigger_type==='welfare_check';
const duration = (a,b) => {if(!a||!b)return null;const t=(new Date(b)-new Date(a))/1000;return Number.isFinite(t)&&t>=0?t:null;};
const elapsedText = t => t===null?'Not recorded':t<60?`${t.toFixed(1)} s`:`${Math.floor(t/60)}m ${Math.floor(t%60)}s`;
const ackElapsed = i => duration(i?.created_at,i?.acknowledged_at);
const humanTime = s => { const d = new Date(s); return Number.isNaN(+d) ? String(s ?? '—') : d.toLocaleString([], {dateStyle:'short',timeStyle:'medium'}); };
const ordered = () => [...incidents.values()].sort((a,b) => b.created_at.localeCompare(a.created_at));
const openRequests = () => ordered().filter(i => i.status === 'open').sort((a,b)=>Number(isWelfare(a))-Number(isWelfare(b)));
const pretty = s => ({open:'Awaiting review',acknowledged:'Acknowledged',dispatched:'Dispatch simulated',recording:'Recording',ready:'Ready',failed:'Unavailable',pending:'Pending',provisional:'Provisional',complete:'Complete'})[s] ?? s ?? '—';
const tone = s => s === 'open' ? 'danger' : ['ready','complete','acknowledged','dispatched','online'].includes(s) ? 'good' : ['failed','offline','provisional'].includes(s) ? 'warn' : '';
const path = (id, suffix='') => `/incidents/${encodeURIComponent(id)}${suffix}`;
function notice(message='') { text('notice',message); show('notice',Boolean(message)); }
async function request(url, options={}) {
  const r = await fetch(url,{cache:'no-store',...options});
  if (!r.ok) { let detail=''; try { detail=(await r.json()).detail; } catch {} throw new Error(typeof detail==='string' && detail ? detail : `HTTP ${r.status}`); }
  return r.status === 204 ? null : r.json();
}
function connection() { tag('connection',connected?'LIVE EVENTS':reachable?'POLLING':'DISCONNECTED',connected?'good':reachable?'warn':''); }
function setStream(active) {
  if (active && streamKey === null) {
    streamKey = Date.now(); $('live-image').src=`/video?v=${streamKey}`;
    show('live-image',true); show('video-placeholder',false); show('camera-overlay',true);
  } else if (!active && streamKey !== null) {
    streamKey=null; $('live-image').removeAttribute('src');
    show('live-image',false); show('video-placeholder',true); show('camera-overlay',false);
  }
}
$('live-image').addEventListener('error',()=>{ if(streamKey!==null){setStream(false);text('video-message','Video stream interrupted. Reconnecting…');} });
function renderStatus() {
  const s=status || {}; const state=reachable ? s.camera_status || 'starting' : 'offline';
  text('camera-stat',state==='online'?'Online':state==='offline'?'Offline':'Starting');
  text('camera-detail',reachable?s.camera_detail||'Opening device':'Station connection unavailable');
  tag('camera-tag',state,tone(state)); text('camera-id',s.camera_id||'CAM-01');
  text('source-label',s.source_type==='replay'||/replay/i.test(s.camera_detail||'')?'RECORDED REPLAY':'LIVE CAMERA');
  text('model-name',s.model||'—');
  const target=Math.max(2,Math.min(10,Number(s.hold_seconds)||6));
  const hold=state==='online'?Math.max(0,Math.min(target,Number(s.gesture_seconds)||0)):0;
  const latch=state==='online' && s.latched;
  text('gesture-time',hold.toFixed(1));text('gesture-target',` / ${target.toFixed(1)} s`);$('gesture-progress').max=target; $('gesture-progress').value=hold; $('gesture-progress').classList.toggle('confirmed',Boolean(latch));
  const phase=state==='online'?Number(s.gesture_phase)||0:0;
  text('gesture-label',latch?(s.gesture_trigger==='signal_for_help'?'Signal for Help confirmed':'SOS confirmed'):phase===2?'Thumb tucked · close fingers':hold>0?'Hold detected':state==='online'?'Waiting for open palm':'Camera unavailable');
  $('step-open').classList.toggle('done',phase>=1);$('step-tuck').classList.toggle('done',phase>=2);$('step-close').classList.toggle('done',phase>=3);
  text('gesture-help',`Hold an open palm toward the camera for ${target} seconds, or use Signal for Help.`);
  if(!holdDirty&&!settingsBusy){$('hold-input').value=String(target);text('hold-value',`${target} s`);}
  $('hold-apply').disabled=settingsBusy||!reachable||!holdDirty;
  const poseState=s.pose_status||'disabled';tag('pose-tag',poseState,poseState==='online'?'good':poseState==='failed'?'warn':'');
  text('pose-detail',s.pose_detail||'Start with -EnablePose to enable local posture checks.');
  text('pose-metrics',poseState==='online'&&Number.isFinite(s.pose_latency_ms)?`Last sample: ${s.pose_latency_ms.toFixed(0)} ms · ${s.pose_people??'—'} people detected · one sample at a time`:'');
  show('pose-preview-panel',state==='online'&&poseState==='online'&&Number(s.pose_revision)>0&&!/stale/i.test(s.pose_detail||''));
  updatePosePreview();
  show('latched',Boolean(latch));
  text('video-message',state==='offline'?(reachable?s.camera_detail||'Camera offline':'Station disconnected'):'Waiting for the local camera');
  setStream(state==='online');
}
function updatePosePreview(){
  const panel=$('pose-preview-panel'),img=$('pose-preview');
  if(panel.hidden||!panel.open){posePreviewKey=null;img.removeAttribute('src');show('pose-preview',false);return;}
  const key=status?.pose_revision;
  if(key!==posePreviewKey){posePreviewKey=key;img.src=`/api/pose-preview?v=${key}`;}
}
$('pose-preview-panel').addEventListener('toggle',updatePosePreview);
$('pose-preview').addEventListener('load',()=>show('pose-preview',!$('pose-preview-panel').hidden&&$('pose-preview-panel').open));
$('pose-preview').addEventListener('error',()=>show('pose-preview',false));
function renderMedia(i) {
  const key=i?`${i.id}:${i.evidence_status}`:'none';
  if(mediaKey===key) return;
  mediaKey=key;
  const video=$('evidence-video'), thumb=$('evidence-thumb');
  video.pause(); video.removeAttribute('src'); video.load(); thumb.removeAttribute('src');
  show('evidence-video',false);show('evidence-thumb',false);show('evidence-message',true);
  if(!i){text('evidence-message','No evidence selected');return;}
  if(i.evidence_status==='ready') {
    video.src=path(i.id,'/evidence');show('evidence-video',true);show('evidence-message',false);
  } else if(i.evidence_status==='recording') {
    thumb.src=path(i.id,'/thumbnail');text('evidence-message','Recording post-confirmation evidence. Full clip will appear when ready.');
  } else { text('evidence-message','Evidence is unavailable. The SOS remains active until reviewed.'); }
}
$('evidence-thumb').addEventListener('load',()=>{ if(mediaKey?.endsWith(':recording'))show('evidence-thumb',true); });
$('evidence-thumb').addEventListener('error',()=>{show('evidence-thumb',false);});
$('evidence-video').addEventListener('error',()=>{if($('evidence-video').hasAttribute('src')){show('evidence-video',false);show('evidence-message',true);text('evidence-message','Clip cannot be played. Try refreshing or review the local evidence file.');}});
function renderResponseTimer(){
  const i=incidents.get(selected);if(!i)return;
  if(i.status==='open'){
    text('response-label',reachable?'Awaiting acknowledgement':'Last known · station offline');
    text('response-timer',elapsedText(duration(i.created_at,new Date())));
  }else{
    text('response-label','Time to acknowledgement');text('response-timer',elapsedText(ackElapsed(i)));
  }
  text('ack-time',i.acknowledged_at?humanTime(i.acknowledged_at):'—');
  text('dispatch-time',i.dispatched_at?`${humanTime(i.dispatched_at)} (${elapsedText(duration(i.created_at,i.dispatched_at))} after alert)`:'—');
}
$('hold-input').addEventListener('input',()=>{holdDirty=true;text('hold-value',`${$('hold-input').value} s`);$('hold-apply').disabled=settingsBusy||!reachable;});
$('hold-apply').onclick=async()=>{
  if(settingsBusy||!reachable)return;settingsBusy=true;$('hold-apply').disabled=true;
  const requested=Number($('hold-input').value);
  try{const response=await request('/api/settings',{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({hold_seconds:requested})});status={...(status||{}),hold_seconds:response.hold_seconds,gesture_seconds:0,gesture_phase:0};holdDirty=false;notice(`Open-palm confirmation set to ${response.hold_seconds} seconds for this session.`);}
  catch(e){notice(`Settings failed: ${e.message}`);}finally{settingsBusy=false;renderStatus();}
};
function renderIncident() {
  const i=incidents.get(selected); show('empty-incident',!i);show('incident-detail',Boolean(i));
  if(!i){tag('incident-status','No selection');renderMedia(null);return;}
  tag('incident-status',pretty(i.status),tone(i.status));text('incident-id',`${i.camera_id} / ${i.id.slice(0,8).toUpperCase()}`);text('incident-time',humanTime(i.created_at));text('trigger-type',triggerName(i));text('trigger-note',isWelfare(i)?'Experimental posture-based check: not a confirmed fall or an intentional SOS. Review before responding.':i.trigger_type==='signal_for_help'?'Dynamic help signal: request support discreetly; do not infer violence or intent.':'Operator review required; no real emergency dispatch.');renderResponseTimer();
  tag('analysis-status',i.analysis_status==='failed'?'Failed / limited':pretty(i.analysis_status),tone(i.analysis_status));
  tag('evidence-status',pretty(i.evidence_status),tone(i.evidence_status));
  const a=i.analysis;
  text('analysis-category',a?.category || (i.analysis_status==='failed'?'Unknown emergency':'Awaiting local analysis'));
  text('analysis-description',a?.description || (i.analysis_status==='failed'?'Scene analysis unavailable. The request is still valid.':'The alert has already been created. Analysis will update independently.'));
  text('analysis-uncertainty',a?.uncertainty||'Human review is required.');
  text('analysis-offsets',a?.evidence_seconds?.length?'Evidence offsets from clip start: '+a.evidence_seconds.map(t=>`${Number(t).toFixed(1)}s`).join(', '):'');
  text('analysis-error',i.analysis_error||'');show('analysis-error',Boolean(i.analysis_error));
  $('acknowledge').disabled=busy||!reachable||i.status!=='open';
  $('dispatch').disabled=busy||!reachable||i.status==='dispatched';
  $('delete').disabled=busy||!reachable;
  renderMedia(i);
}
function select(id, scroll=false){selected=id;render();if(scroll)$('incident-title').scrollIntoView({block:'nearest',behavior:'smooth'});}
function makeCell(tr,value){const td=document.createElement('td');td.textContent=value;tr.append(td);return td;}
function renderHistory(){
  const body=$('history-body');body.replaceChildren();const all=ordered();show('empty-history',!all.length);
  for(const i of all){const tr=document.createElement('tr');if(i.id===selected)tr.className='selected';makeCell(tr,`${i.id.slice(0,8).toUpperCase()} / ${i.camera_id}`);makeCell(tr,humanTime(i.created_at));makeCell(tr,triggerName(i));for(const value of [i.status,i.analysis_status,i.evidence_status]){const td=makeCell(tr,'');const span=document.createElement('span');span.className=`tag ${tone(value)}`;span.textContent=pretty(value);td.append(span);if(value===i.status)makeCell(tr,i.status==='open'?'Pending':elapsedText(ackElapsed(i)));}const td=makeCell(tr,'');const b=document.createElement('button');b.className='button';b.textContent='Review';b.addEventListener('click',()=>select(i.id,true));td.append(b);body.append(tr);}
}
function render(){
  const open=openRequests();text('open-count',open.length);text('total-count',incidents.size);show('alert',open.length>0);
  if(open.length){const sos=open.filter(i=>!isWelfare(i));$('alert').classList.toggle('welfare-alert',sos.length===0);text('alert-title',open.length===1?(isWelfare(open[0])?'Welfare check requested':'SOS request received'):`${sos.length} SOS · ${open.length-sos.length} welfare checks awaiting review`);text('alert-detail',`${open[0].camera_id} · ${triggerName(open[0])} · ${humanTime(open[0].created_at)} · Human review required.`);}
  if(!incidents.has(selected))selected=open[0]?.id||ordered()[0]?.id||null;
  renderIncident();renderHistory();
}
$('review-alert').onclick=()=>{const i=openRequests()[0];if(i)select(i.id,true);};
function eventMessage(m){if(!m||typeof m!=='object')return;const {type,data}=m;
  if(type==='camera_status'||type==='gesture_progress'){status=data;renderStatus();return;}
  if(['incident_created','incident_updated','analysis_updated'].includes(type)&&data?.id){revision++;incidents.set(data.id,data);if(type==='incident_created'&&(!isWelfare(data)||!openRequests().some(i=>!isWelfare(i))))selected=data.id;render();}
  else if(type==='incident_deleted'&&data?.id){revision++;incidents.delete(data.id);render();}
}
async function refresh(){if(refreshing)return;refreshing=true;const snapshot=revision;
  try {const [s,list]=await Promise.all([request('/api/status'),request('/incidents')]);reachable=true;status=s;
    if(snapshot===revision){incidents.clear();for(const i of list)incidents.set(i.id,i);}
    notice();
  } catch(e){reachable=false;notice(`Cannot reach the local station: ${e.message}. Last incident data may be stale.`);}
  finally{refreshing=false;connection();renderStatus();render();}
}
function connect(){if(socket&&socket.readyState<2)return;const ws=new WebSocket(`${location.protocol==='https:'?'wss:':'ws:'}//${location.host}/events`);socket=ws;
  ws.onopen=()=>{if(socket!==ws)return;connected=true;reachable=true;connection();refresh();};
  ws.onmessage=e=>{if(socket!==ws)return;try{reachable=true;eventMessage(JSON.parse(e.data));}catch(err){console.warn('Invalid event',err);}};
  ws.onerror=()=>ws.close();
  ws.onclose=()=>{if(socket!==ws)return;connected=false;connection();refresh();clearTimeout(reconnect);reconnect=setTimeout(connect,1800);};
}
async function action(kind,id=selected){if(!id||busy)return;busy=true;renderIncident();notice();
  try {if(kind==='delete'){renderMedia(null);await request(path(id),{method:'DELETE'});revision++;incidents.delete(id);}else{const i=await request(path(id,'/'+kind),{method:'POST'});revision++;incidents.set(i.id,i);}}
  catch(e){notice(`Action failed: ${e.message}`);}finally{busy=false;render();}
}
$('acknowledge').onclick=()=>action('acknowledge');$('dispatch').onclick=()=>action('simulate-dispatch');$('refresh').onclick=()=>refresh();
$('delete').onclick=()=>{pendingDelete=selected;$('delete-dialog').returnValue='cancel';$('delete-dialog').showModal();};
$('delete-dialog').addEventListener('close',()=>{const id=pendingDelete;pendingDelete=null;if($('delete-dialog').returnValue==='confirm')action('delete',id);});
const number=v=>typeof v==='number'&&Number.isFinite(v)?v.toLocaleString('en-US',{maximumFractionDigits:2}):'Not measured';
const sumTokens=a=>Number.isFinite(a.prompt_tokens)&&Number.isFinite(a.generated_tokens)?a.prompt_tokens+a.generated_tokens:null;
function el(tagName,value,cls){const node=document.createElement(tagName);if(value!==undefined)node.textContent=value;if(cls)node.className=cls;return node;}
async function loadBenchmark(){const box=$('benchmark-body');try{const data=await request('/api/benchmarks');const b=data.comparison;box.replaceChildren();if(!b?.periodic||!b?.event){box.append(el('p','No benchmark file available. Run the benchmark script before presenting.'));return;}
  const p=b.periodic,e=b.event;const reduce=p.attempts>0?100*(1-e.attempts/p.attempts):null;
  box.append(el('p',`Archived run: ${b.model||'unknown model'} · ${b.gpu||'GPU not reported'} · ${b.synthetic?'illustrated fixture':'provided video'} · ${number(b.duration_s)} s. These results were supplied with the project, not measured by this browser session.`));
  const grid=el('div',undefined,'bench-grid');for(const [v,l] of [[`${number(p.attempts)} → ${number(e.attempts)}`,'VLM attempts'],[reduce===null?'—':`${number(reduce)}%`,'Fewer VLM attempts'],[`${number(p.peak_device_vram_mib)} / ${number(e.peak_device_vram_mib)}`,'Peak device VRAM (MiB)']]){const div=el('div',undefined,'bench-stat');div.append(el('strong',v),el('span',l));grid.append(div);}box.append(grid);
  const scroll=el('div'),table=el('table');const rows=[['Metric','Periodic VLM','Event-triggered'],['Valid responses',`${p.valid_responses}/${p.attempts}`,`${e.valid_responses}/${e.attempts}`],['Tokens (successful responses only)',number(sumTokens(p)),number(sumTokens(e))],['Median successful call (s)',number(p.median_success_latency_s),number(e.median_success_latency_s)],['All-attempt elapsed time (s)',number(p.total_attempt_latency_s),number(e.total_attempt_latency_s)],['Sampled working set (MiB)',number(p.peak_working_set_mib),number(e.peak_working_set_mib)],['Exact fixture people matches',number(p.exact_people_matches),number(e.exact_people_matches)]];for(let idx=0;idx<rows.length;idx++){const tr=el('tr');for(const v of rows[idx])tr.append(el(idx===0?'th':'td',v));table.append(tr);}scroll.append(table);box.append(scroll);
  box.append(el('p','Trade-off: fewer VLM calls does not imply the same reduction in energy or peak memory. This archived comparison covers the original gesture-only architecture. The new dynamic gesture and optional Focoos welfare-check mode need separate end-to-end measurements. Failed calls may have unreported token usage. The benchmark excludes continuous detector overhead and is not clinical accuracy evidence.'));
  const trials=data.gesture_trials?.trials;if(Array.isArray(trials)){const matches=trials.filter(t=>t.alerts_s?.length===t.expected_alerts).length;box.append(el('p',`Archived gesture fixture trials: ${matches}/${trials.length} matched the expected alert count. Repeated static-image variants; not a live-user validation.`));}
}catch(e){box.replaceChildren(el('p',`Benchmark results unavailable: ${e.message}`));}}
setInterval(()=>{text('clock',new Date().toLocaleString());renderResponseTimer();},250);text('clock',new Date().toLocaleString());
// Poll even when the socket is quiet, to recover events after a connection loss.
setInterval(()=>{if(!connected||!reachable)refresh();},2000);setInterval(()=>refresh(),15000);
refresh();connect();loadBenchmark();
