// Fixture-only UI logic test. No network, browser, model, or actual emergency.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';

const html=readFileSync(new URL('../frontend/public/index.html',import.meta.url),'utf8');
const script=readFileSync(new URL('../frontend/public/app.js',import.meta.url),'utf8');
const idList=[...html.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]);
class Element {
  constructor(){this.textContent='';this.hidden=false;this.children=[];this.handlers={};this.className='';this.classList={toggle(){}};this.disabled=false;}
  addEventListener(event,handler){this.handlers[event]=handler;}
  replaceChildren(...children){this.children=children;}
  append(...children){this.children.push(...children);}
  removeAttribute(name){delete this[name];}
  hasAttribute(name){return this[name]!==undefined;}
  pause(){} load(){} scrollIntoView(){} showModal(){}
}
const elements=new Map(idList.map(id=>[id,new Element()]));
const E=id=>elements.get(id);
let activeSocket,rows=[],camera={camera_status:'online',camera_detail:'Fixture camera',camera_id:'CAM-01',gesture_seconds:0,latched:false,model:'fixture'};
class Socket {
  constructor(){activeSocket=this;this.readyState=0;}
  close(){this.readyState=3;}
  sendFixture(type,data){this.onmessage({data:JSON.stringify({type,data})});}
}
const response=(body,code=200)=>({ok:code>=200&&code<300,status:code,json:async()=>body});
async function fetchFixture(url,options={}){
  if(url==='/api/status')return response({...camera});
  if(url==='/incidents')return response(rows.map(r=>({...r})));
  if(url==='/api/settings'){camera.hold_seconds=JSON.parse(options.body).hold_seconds;return response({hold_seconds:camera.hold_seconds});}
  if(url==='/api/benchmarks')return response({comparison:null,gesture_trials:null});
  const match=url.match(/^\/incidents\/([^/]+)(?:\/(.*))?$/);
  if(match){const row=rows.find(r=>r.id===match[1]);if(!row)return response({detail:'Not found'},404);
    if(options.method==='DELETE'){rows=rows.filter(r=>r!==row);return response(null,204);}
    if(match[2]==='acknowledge'){row.status='acknowledged';row.acknowledged_at='2026-12-05T12:00:07Z';}
    if(match[2]==='simulate-dispatch'){row.status='dispatched';row.dispatched_at='2026-12-05T12:00:12Z';}
    return response({...row});}
  return response({detail:'Unknown fixture path'},404);
}
const context=vm.createContext({document:{getElementById:E,createElement:()=>new Element()},location:{protocol:'http:',host:'test-fixture'},WebSocket:Socket,fetch:fetchFixture,setInterval:()=>0,setTimeout:()=>0,clearTimeout(){},console});
vm.runInContext(script,context,{filename:'app.js'});
const settle=()=>new Promise(resolve=>setImmediate(resolve));
await settle();activeSocket.readyState=1;activeSocket.onopen();await settle();
assert.equal(E('camera-stat').textContent,'Online');
activeSocket.sendFixture('gesture_progress',{...camera,gesture_seconds:5});
assert.equal(E('gesture-time').textContent,'5.0');assert.equal(E('alert').hidden,true);
const row={id:'fixture-001',camera_id:'CAM-01',created_at:'2026-12-05T12:00:00Z',status:'open',analysis_status:'pending',analysis:null,analysis_error:null,evidence_status:'recording'};
rows.push(row);activeSocket.sendFixture('incident_created',{...row});
assert.equal(E('open-count').textContent,'1');assert.equal(E('alert').hidden,false);
row.analysis_status='failed';row.analysis_error='Fixture inference failure';activeSocket.sendFixture('analysis_updated',{...row});
assert.equal(E('alert').hidden,false);assert.equal(E('analysis-error').textContent,'Fixture inference failure');
row.evidence_status='ready';activeSocket.sendFixture('incident_updated',{...row});
assert.equal(E('evidence-video').src,'/incidents/fixture-001/evidence');assert.equal(E('evidence-video').hidden,false);
E('acknowledge').onclick();await settle();assert.equal(E('incident-status').textContent,'Acknowledged');assert.equal(E('response-timer').textContent,'7.0 s');assert.equal(E('alert').hidden,true);
E('dispatch').onclick();await settle();assert.equal(E('incident-status').textContent,'Dispatch simulated');
E('delete').onclick();E('delete-dialog').returnValue='confirm';E('delete-dialog').handlers.close();await settle();
assert.equal(E('total-count').textContent,'0');assert.equal(E('empty-incident').hidden,false);assert.equal(rows.length,0);
E('hold-input').value='4';E('hold-input').handlers.input();E('hold-apply').onclick();await settle();assert.equal(E('gesture-target').textContent,' / 4.0 s');
activeSocket.sendFixture('gesture_progress',{...camera,gesture_phase:2,gesture_seconds:0});assert.equal(E('gesture-label').textContent,'Thumb tucked · close fingers');
const welfare={...row,id:'welfare',status:'open',trigger_type:'welfare_check'};rows.push(welfare);activeSocket.sendFixture('incident_created',welfare);assert.equal(E('alert-title').textContent,'Welfare check requested');assert.equal(E('trigger-type').textContent,'Welfare check');
const signal={...row,id:'dynamic',status:'open',trigger_type:'signal_for_help'};rows.push(signal);activeSocket.sendFixture('incident_created',signal);assert.equal(E('trigger-type').textContent,'Signal for Help');assert.match(E('alert-title').textContent,/1 SOS/);
activeSocket.sendFixture('camera_status',{...camera,camera_status:'offline'});assert.equal(E('camera-stat').textContent,'Offline');
console.log('PASS: offline UI fixture — status, event, failed VLM, evidence link, response timer, simulated dispatch, deletion, configurable hold, gesture stages, welfare vs SOS, disconnect');
