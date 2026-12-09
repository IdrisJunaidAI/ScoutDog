'use strict';
const $ = id => document.getElementById(id);
const client = crypto.randomUUID().replaceAll('-', '');
let csrf = '', epoch = null, latest = null, streaming = false, pending = false, heartbeatPending = false, lastEvent = 0, polling = false;
let followId=null, followPending=false, lastFollowEvent=-1;
let gaitPending=false;
let intent = 0, holding = false, holdStarted = false, holdRenewPending = false;
let toastTimer, modePending = false, patrolId = null, patrolPending = false, lastPatrolEvent = -1, lastModeGeneration = -1, scenePending = false;
function toast(message) { $('toast').textContent = message; $('toast').hidden = false; clearTimeout(toastTimer); toastTimer = setTimeout(() => {$('toast').hidden = true;}, 5500); }
async function post(path, extra = {}, keepalive = false) {
  const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Scout-CSRF': csrf}, body: JSON.stringify({client, epoch, control_epoch:latest?.control.epoch, patrol_id:patrolId, follow_id:followId, ...extra}), keepalive, signal: keepalive ? undefined : AbortSignal.timeout(4000)});
  const data = await response.json(); if (!response.ok) throw new Error(data.error || 'Command failed'); return data;
}
async function stop() {
  intent++; holding = false; holdStarted = false;
  const wasEnabled = epoch !== null || patrolId !== null || followId !== null; epoch = null; patrolId = null; followId = null; disableActions();
  try { await post('/api/stop', {}, true); if (wasEnabled) toast('Motion stopped.'); await poll(); }
  catch (error) { toast('Connection unavailable. Use the dog’s physical power switch if it is moving.'); }
}
function disableActions() { document.querySelectorAll('[data-action], #hold-forward').forEach(button => button.disabled = true); }
function render(state) {
  if(epoch !== null && state.control.epoch < epoch) return;
  latest = state;
  $('connection').textContent = state.mode === 'preview' ? 'Preview connected' : 'BestPi connected';
  $('connection-dot').classList.add('online');
  $('mode').textContent = state.mode === 'preview' ? 'PREVIEW · NO ROBOT' : 'Raspberry Pi 5 · Local';
  const c = state.camera, motion = state.control, patrol = state.patrol;
  $('live-dot').classList.toggle('online', c.live);
  $('camera-mode').textContent = c.live ? 'LIVE · 720p' : c.starting ? 'Starting camera' : 'Camera offline';
  $('camera').hidden = !c.live; $('camera-empty').hidden = c.live;
  $('snapshot').disabled = !c.live;
  $('camera-title').textContent = state.mode === 'preview' ? 'Interface preview' : c.starting ? 'Waking up the camera' : 'Waiting for the camera';
  $('camera-description').textContent = state.mode === 'preview' ? 'This preview is not connected to a robot or camera.' : c.error || 'No fresh frames yet. The robot can remain still while you view the camera.';
  $('retry').hidden = state.mode === 'preview';
  $('frame-status').textContent = c.live ? `${c.resolution.join(' × ')} · ${c.autofocus ? 'Continuous autofocus' : 'Fixed focus'}` : 'No live image';
  if(c.live && !streaming) { streaming = true; $('camera').src = '/api/stream?t=' + Date.now(); }
  if(!c.live && streaming) { streaming = false; $('camera').removeAttribute('src'); }
  const distance = state.sensors.distance_cm;
  $('distance').replaceChildren(document.createTextNode(distance === null ? '—' : Math.round(distance).toString()), Object.assign(document.createElement('small'), {textContent: 'cm'}));
  $('distance-note').textContent = state.mode === 'preview' ? 'Illustrative preview reading' : distance === null ? state.sensors.range_fault || 'No echo · movement remains available' : distance < 35 ? 'Too close for walking' : state.sensors.distance_latest_valid === false ? 'Last reading · awaiting next echo' : 'Live ultrasonic reading';
  $('cpu').replaceChildren(document.createTextNode(state.cpu_temp_c === null ? '—' : state.cpu_temp_c.toFixed(1)), Object.assign(document.createElement('small'), {textContent: '°C'}));
  const voltage = state.sensors.battery_v;
  $('battery').replaceChildren(document.createTextNode(voltage === null || voltage === undefined ? '—' : voltage.toFixed(2)), Object.assign(document.createElement('small'),{textContent:'V'}));
  const bars = voltage === null || voltage === undefined ? -1 : Math.max(0,Math.min(5,Math.round((voltage-6)/2.4*5)));
  const batteryLabel = bars < 0 ? 'Battery reading unavailable' : voltage < 7.15 ? `${bars}/5 voltage bars · recharge` : `${bars}/5 voltage bars`;
  $('battery-note').textContent = batteryLabel;
  $('battery-bars').setAttribute('aria-label', batteryLabel);
  Array.from($('battery-bars').children).forEach((bar,index) => bar.classList.toggle('filled',index < bars));
  const husky = state.huskylens;
  if(husky.mode && husky.mode_generation !== lastModeGeneration) {$('husky-mode').value = husky.mode; lastModeGeneration = husky.mode_generation;}
  $('husky-state').textContent = husky.connected ? 'Connected' : 'Not connected';
  $('husky-note').textContent = husky.connected ? 'I²C · Onboard recognition' : husky.message;
  const blocks = husky.blocks || [], arrows = husky.arrows || [];
  $('husky-apply').disabled = !husky.connected || husky.switching || modePending || (Boolean(patrol?.active) || Boolean(latest?.following?.active)) || Boolean(motion.action) || motion.initializing;
  $('husky-apply').textContent = husky.switching ? 'Switching…' : 'Apply mode';
  $('husky-mode-status').textContent = husky.mode_error || (husky.switching ? 'Waiting for the sensor to confirm the new mode…' : 'Last confirmed mode: ' + husky.mode_label);
  $('target-count').textContent = husky.connected ? `${blocks.length + arrows.length} detection${blocks.length + arrows.length === 1 ? '' : 's'}` : 'No data';
  $('detections').replaceChildren();
  if(blocks.length) blocks.forEach(block => {const target = document.createElement('span'); target.className = 'target'; target.textContent = `${block.label ? block.label + ' · ID ' + block.id : block.id > 0 ? 'Learned ID ' + block.id : 'Unlearned target'} · ${block.x}, ${block.y}`; $('detections').append(target);});
  else if(!arrows.length) $('detections').textContent = husky.connected ? 'No detections in this view. Some modes need a target taught using the HUSKYLENS Learn button.' : husky.message;
  arrows.forEach(arrow => {const line = document.createElement('span'); line.className = 'target'; line.textContent = `Line ${arrow.id} · ${arrow.x_tail}, ${arrow.y_tail} → ${arrow.x_head}, ${arrow.y_head}`; $('detections').append(line);});
  if(!motion.armed || epoch !== motion.epoch) epoch = null;
  const owned = motion.armed && epoch !== null;
  $('control-state').textContent = motion.initializing ? 'Initializing' : motion.action ? 'Moving' : 'Ready';
  const blocked = Boolean(motion.action) || pending || patrolPending || followPending || (Boolean(patrol?.active) || Boolean(latest?.following?.active)) || Boolean(state.vision?.busy) || motion.initializing || (motion.armed && !owned);
  $('control-reason').textContent = motion.error || (motion.armed && !owned ? 'Another dashboard tab has control. Press Stop here to take over.' : motion.action || motion.initializing ? motion.reason : 'Choose an action. No enable checklist is required.');
  document.querySelectorAll('[data-action]').forEach(button => button.disabled = blocked || holding || (button.dataset.action.startsWith('head_') && button.dataset.action!=='head_center' && !state.sensors.head_position));
  $('hold-forward').disabled = !holding && blocked;
  $('hold-forward').textContent = holding ? 'Walking · release to stop' : 'Hold to walk forward';
  $('gait-speed').disabled = gaitPending || blocked;
  if(!gaitPending && state.sensors.gait_speed) $('gait-speed').value=state.sensors.gait_speed;
  const head=state.sensors.head_position;
  $('head-position').textContent = head ? `Commanded: turn ${Math.round(head[0])}° · tilt ${Math.round(head[1])}° · height ${Math.round(head[2]-45)}°. No sag feedback.` : 'Press Center head first. Its initial position is not measured; centering may visibly reposition it. Then use 5° adjustments.';
  if(motion.events.length && motion.events[0].id !== lastEvent) {
    lastEvent = motion.events[0].id; $('activity').replaceChildren();
    motion.events.slice(0,12).forEach(event => {const li = document.createElement('li'); const time = document.createElement('time'); time.textContent = event.time; const text = document.createElement('span'); text.textContent = event.message; li.append(time,text); $('activity').append(li);});
  }
  renderScene(state.vision, motion, patrol, c);
  renderPatrol(patrol, motion, husky);
  renderFollowing(state.following,motion,husky);
  if(state.following?.active) $('control-reason').textContent='Following is running. Stop motion to use manual controls.';
}
function renderScene(vision, motion, patrol, camera) {
  if(!vision) return;
  const current = vision.phase === 'ready' && vision.scene_generation === vision.generation;
  $('scene-state').textContent = vision.busy ? 'Reading snapshot' : vision.error ? 'Unavailable' : current ? 'Analyzed' : 'Ready';
  $('scene-analyze').disabled = !vision.enabled || scenePending || vision.busy || motion.armed || motion.initializing || (Boolean(patrol?.active) || Boolean(latest?.following?.active)) || Boolean(patrol?.worker_busy) || !camera.live;
  $('scene-analyze').textContent = vision.busy ? `Analyzing on the Pi · ${Math.round(vision.request_age_seconds || 0)}s` : 'Describe camera view';
  $('scene-description').textContent = vision.error || vision.scene?.description || 'Let the local vision model describe a camera snapshot while Scout stays still.';
  $('scene-objects').replaceChildren();
  (vision.scene?.objects || []).forEach(name => {const item=document.createElement('span'); item.className='target'; item.textContent=name; $('scene-objects').append(item);});
  const age = vision.age_seconds === null || vision.age_seconds === undefined ? 'capture time unavailable' : `image captured ${Math.round(vision.age_seconds)}s ago`;
  const notes = vision.scene ? `${current ? '' : 'Previous result. '}${age}. ${vision.view_current ? '' : 'Robot controls changed; analyze a new view before using it with AI. '}${vision.scene.uncertainty}` : vision.busy ? 'Scout remains still while the local model reads one snapshot.' : 'No camera image analyzed yet.';
  $('scene-detail').textContent = notes;
}
function displayAIText(message) {return message.replaceAll('next_goal: finish_observation','The observation is complete.').replaceAll('inspect_remaining_modes','check the remaining sensor modes').replaceAll('continue_patrol','continue the patrol').replaceAll('finish_observation','finish this observation').replaceAll('next_goal:','Next task:');}
function renderPatrol(patrol, motion, husky) {
  if(!patrol) return;
  if(patrolId !== null && !patrolPending && patrol.run_id >= patrolId && (!patrol.active || patrolId !== patrol.run_id)) patrolId = null;
  $('patrol-state').textContent = patrol.active ? patrol.phase.replaceAll('_',' ') : patrol.worker_busy ? 'Finishing AI request' : 'Stopped';
  $('patrol-reason').textContent = displayAIText(patrol.reason);
  $('patrol-progress').textContent = `${patrol.model} · ${patrol.decisions} decisions · ${patrol.steps}/${patrol.max_steps} forward cycles` + (patrol.active ? ` · ${patrol.remaining_seconds}s left` : '') + (patrol.active && patrol.batch_remaining ? ` · ${patrol.batch_remaining} cycles left in this group` : '');
  const walk = $('patrol-kind').value === 'walk';
  const needsScene = $('patrol-task').value === 'scene';
  const sceneReady = latest?.vision?.scene && latest.vision.phase === 'ready' && latest.vision.scene_generation === latest.vision.generation && latest.vision.view_current && latest.vision.age_seconds !== null && latest.vision.age_seconds <= 300 && !latest.vision.busy;
  $('patrol-start').textContent = patrol.active ? 'AI session running' : walk ? 'Start AI patrol' : 'Start AI watch';
  $('patrol-start').disabled = followPending || Boolean(latest?.following?.active) || patrolPending || patrol.active || patrol.worker_busy || Boolean(latest?.vision?.busy) || (needsScene && (!sceneReady || walk)) || !husky.connected || husky.switching || Boolean(motion.action) || motion.initializing || (motion.armed && epoch === null);
  if(!patrol.active && needsScene && (walk || !sceneReady)) $('patrol-reason').textContent = walk ? 'Camera-informed watch is stationary. Choose Watch in place.' : 'Describe the camera view first, then start Camera-informed watch.';
  $('patrol-task').disabled = $('patrol-kind').disabled = patrol.active || patrolPending;
  const eventId = patrol.events.length ? patrol.events[0].id : 0;
  if(eventId !== lastPatrolEvent) {
    lastPatrolEvent = eventId; $('patrol-events').replaceChildren();
    patrol.events.forEach(event => {const li=document.createElement('li'), time=document.createElement('time'); time.textContent=event.time; li.append(time,document.createTextNode(displayAIText(event.message))); $('patrol-events').append(li);});
  }
}
function renderFollowing(follow,motion,husky) {
  if(!follow) return;
  if(followId!==null && !followPending && follow.run_id>=followId && (!follow.active || followId!==follow.run_id)) followId=null;
  $('follow-state').textContent=follow.phase || 'Ready';
  $('follow-reason').textContent=follow.reason || 'Ready to follow one visible person.';
  $('follow-progress').textContent=`Brisk · ${follow.steps || 0} movement cycles · continuous follow and search`;
  $('follow-start').textContent=follow.active ? 'Following is running' : 'Start following';
  $('follow-start').disabled=followPending || pending || patrolPending || follow.active || Boolean(latest?.patrol?.active) || Boolean(latest?.patrol?.worker_busy) || Boolean(latest?.vision?.busy) || Boolean(motion.action) || motion.initializing || !husky.connected || husky.switching || (motion.armed && epoch===null);
  const events=follow.events || [], eventId=events[0]?.id || 0;
  if(eventId!==lastFollowEvent) {
    lastFollowEvent=eventId; $('follow-events').replaceChildren();
    events.slice(0,8).forEach(event => {const li=document.createElement('li'),time=document.createElement('time');time.textContent=event.time;li.append(time,document.createTextNode(event.message));$('follow-events').append(li);});
  }
}
async function poll() {
  if(polling) return;
  polling = true;
  try { let response = await fetch('/api/status', {signal: AbortSignal.timeout(2500)}); if(response.status === 401) {epoch = null; const session = await (await fetch('/api/session',{signal:AbortSignal.timeout(2500)})).json(); csrf = session.csrf; response = await fetch('/api/status',{signal:AbortSignal.timeout(2500)});} if(!response.ok) throw new Error('Disconnected'); render(await response.json()); }
  catch(error) { epoch = null; patrolId = null; followId = null; disableActions(); $('patrol-start').disabled = true; $('follow-start').disabled = true; $('scene-analyze').disabled = true; $('husky-apply').disabled = true; $('connection').textContent = 'Disconnected'; $('connection-dot').classList.remove('online'); $('control-state').textContent = 'Offline'; $('control-reason').textContent = 'Check the SSH connection. Motion controls are disabled.'; $('live-dot').classList.remove('online'); $('camera-mode').textContent = 'Connection lost'; $('camera').hidden = true; $('camera-empty').hidden = false; $('camera-title').textContent = 'Connection lost'; $('camera-description').textContent = 'Reconnect to Scout to resume the camera view.'; $('snapshot').disabled = true; streaming = false; $('camera').removeAttribute('src'); }
  finally {polling = false;}
}
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
function stillRequested(request) { if(request !== intent || document.hidden) throw new Error('Command cancelled.'); }
async function waitForRobot(request, predicate, timeout=15000) {
  const deadline = Date.now()+timeout;
  while(Date.now()<deadline) {
    stillRequested(request); await poll(); stillRequested(request);
    if(latest?.control.error) throw new Error(latest.control.error);
    if(predicate(latest?.control)) return;
    await sleep(150);
  }
  throw new Error('Robot did not finish preparing. Press Stop and try again.');
}
async function prepareControl(request, walking=false) {
  stillRequested(request);
  if(!latest?.control.connected) {
    toast('Preparing legs and tail…'); await post('/api/initialize');
    if(request !== intent || document.hidden) {await stop(); throw new Error('Command cancelled.');}
    await waitForRobot(request, c => c?.connected && !c.initializing);
  }
  stillRequested(request);
  if(epoch === null) {
    const response=await post('/api/arm'); epoch=response.epoch; latest.control.epoch=epoch; latest.control.armed=true;
    if(request !== intent || document.hidden) {await stop(); throw new Error('Command cancelled.');}
  }
  if(walking && latest.control.posture !== 'stand') {
    await post('/api/action',{action:'stand'});
    await waitForRobot(request,c => c?.posture==='stand' && !c.action);
  }
  stillRequested(request);
}
document.querySelectorAll('[data-action]').forEach(button => button.addEventListener('click', async () => {
  if(pending || holding || followPending || patrolPending) return; pending=true; const request=++intent; disableActions();
  try {await prepareControl(request,['forward','backward','turn_left','turn_right'].includes(button.dataset.action)); await post('/api/action',{action:button.dataset.action});}
  catch(error) {toast(error.message);}
  finally {pending=false; await poll();}
}));
async function beginHold() {
  if(pending || holding || followPending || patrolPending) return;
  holding=true; pending=true; const request=++intent;
  try {
    await prepareControl(request,true); stillRequested(request);
    await post('/api/drive/start');
    if(!holding || request!==intent) {await stop(); return;}
    holdStarted=true;
  } catch(error) {holding=false; holdStarted=false; toast(error.message);}
  finally {pending=false; await poll();}
}
function releaseHold() {if(holding) stop();}
$('hold-forward').addEventListener('pointerdown',event => {if(event.button!==0) return; event.preventDefault(); $('hold-forward').setPointerCapture(event.pointerId); beginHold();});
['pointerup','pointercancel','lostpointercapture'].forEach(name => $('hold-forward').addEventListener(name,releaseHold));
$('hold-forward').addEventListener('keydown',event => {if(event.code==='Enter' && !event.repeat) {event.preventDefault(); beginHold();}});
$('hold-forward').addEventListener('keyup',event => {if(event.code==='Enter') releaseHold();});
window.addEventListener('blur',releaseHold);
setInterval(async () => {
  if(!holding || !holdStarted || holdRenewPending) return;
  holdRenewPending=true;
  try {await post('/api/drive/renew');} catch(error) {await stop(); toast(error.message);}
  finally {holdRenewPending=false;}
},150);
$('follow-start').addEventListener('click', async () => {
  if(followPending || pending || patrolPending) return; followPending=true; const request=++intent;
  $('follow-start').disabled=true;
  try {
    await prepareControl(request,true);
    const head=latest.sensors.head_position;
    if(!head || head[0]!==0 || head[1]!==0) {
      await post('/api/action',{action:'head_center'});
      await waitForRobot(request,c => !c.action && latest.sensors.head_position?.[0]===0);
    }
    if(!latest.huskylens.connected || latest.huskylens.switching) await waitForRobot(request,c => !c.action && latest.huskylens.connected && !latest.huskylens.switching,5000);
    stillRequested(request);
    const response=await post('/api/follow/start');
    if(request!==intent) {await stop(); return;}
    followId=response.follow_id;
  } catch(error) {toast(error.message);}
  finally {followPending=false; await poll();}
});
$('gait-speed').addEventListener('change', async () => {
  gaitPending=true;
  try {await post('/api/gait',{speed:$('gait-speed').value}); toast('Walking pace updated.');}
  catch(error) {toast(error.message);}
  finally {gaitPending=false; await poll();}
});
$('stop').addEventListener('click',stop); $('stop-top').addEventListener('click',stop);
document.addEventListener('keydown', event => {if(event.code === 'Space' && !['INPUT','TEXTAREA'].includes(event.target.tagName)) {event.preventDefault(); stop();}});
document.addEventListener('visibilitychange', () => {if(document.hidden && (epoch !== null || patrolId !== null || followId !== null || pending || holding || followPending)) stop();});
window.addEventListener('pagehide', () => {if(epoch !== null || patrolId !== null || followId !== null || pending || holding || followPending) stop();});
$('camera').addEventListener('error', () => {streaming = false;});
$('snapshot').addEventListener('click', async () => {
  try {const r = await fetch('/api/snapshot'); if(!r.ok) throw new Error('No fresh image is available.'); const url = URL.createObjectURL(await r.blob()); const a = document.createElement('a'); a.href = url; a.download = 'scoutdog-' + new Date().toISOString().replaceAll(':','-') + '.jpg'; a.click(); setTimeout(() => URL.revokeObjectURL(url),10000); toast('Saved a 720p camera photo.');} catch(error) {toast(error.message);}
});
$('fullscreen').addEventListener('click', async () => {try {await $('viewfinder').requestFullscreen();} catch(error) {toast('Expand view is unavailable in this browser.');}});
['patrol-kind','patrol-task'].forEach(id => $(id).addEventListener('change', () => {if(latest) renderPatrol(latest.patrol,latest.control,latest.huskylens);}));
$('scene-analyze').addEventListener('click',async () => {
  if(scenePending) return; scenePending=true; $('scene-analyze').disabled=true;
  try {await post('/api/vision/analyze');}
  catch(error) {toast(error.message);}
  finally {scenePending=false; await poll();}
});
$('patrol-start').addEventListener('click', async () => {
  if(patrolPending || followPending || pending) return; patrolPending = true; $('patrol-start').disabled = true;
  try {
    const walking=$('patrol-kind').value==='walk', request=++intent;
    if(walking) await prepareControl(request,true);
    else if(epoch!==null) {const before=latest.control.epoch; await post('/api/stop'); epoch=null; await waitForRobot(request,c => !c.armed && c.epoch>before);}
    stillRequested(request);
    const response=await post('/api/patrol/start',{task:$('patrol-task').value,walking});
    if(request!==intent) {await stop(); return;} patrolId=response.patrol_id;
  }
  catch(error) {toast(error.message);}
  finally {patrolPending=false; await poll();}
});
$('husky-apply').addEventListener('click', async () => {
  if(modePending) return; modePending = true; $('husky-apply').disabled = true;
  try {await post('/api/huskylens/mode', {mode:$('husky-mode').value}); toast('Mode requested. Waiting for HUSKYLENS confirmation.');}
  catch(error) {toast(error.message);}
  finally {modePending = false; await poll();}
});
$('retry').addEventListener('click', async () => {try {await post('/api/camera/retry'); await poll();} catch(error) {toast(error.message);}});
setInterval(async () => {
  if((epoch === null && patrolId === null && followId === null) || document.hidden || heartbeatPending) return;
  heartbeatPending = true;
  try {await post('/api/heartbeat');} catch(error) {epoch = null; patrolId = null; followId = null; disableActions();}
  finally {heartbeatPending = false;}
}, 300);
(async () => {try {const r = await fetch('/api/session'); const session = await r.json(); csrf = session.csrf; await poll(); setInterval(poll,700);} catch(error) {toast('The dashboard service is unavailable. Check the SSH connection.');}})();
