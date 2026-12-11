const $ = (id) => document.getElementById(id);
let currentState = {nodes: [], links: [], history: []};
let toastTimer;

async function api(url, options = {}) {
  const response = await fetch(url, {headers: {'Content-Type': 'application/json'}, ...options});
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}
function post(url, body) { return api(url, {method: 'POST', body: JSON.stringify(body)}); }
function showToast(message) {
  const el = $('toast'); el.textContent = message; el.classList.add('show');
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove('show'), 2800);
}
function escapeHtml(value) { return String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function fillSelect(id, nodes, selected) {
  const el = $(id), old = selected || el.value;
  el.innerHTML = nodes.map(n => `<option value="${escapeHtml(n.id)}">${escapeHtml(n.id)} — ${escapeHtml(n.label)}</option>`).join('');
  if (nodes.some(n => n.id === old)) el.value = old;
}
function renderStats() {
  $('nodeCount').textContent = currentState.nodes.length;
  $('linkCount').textContent = currentState.links.length;
  $('activeLinkCount').textContent = `${currentState.links.filter(l => !l.failed).length} active`;
  $('failedCount').textContent = currentState.links.filter(l => l.failed).length;
  $('runCount').textContent = currentState.total_runs ?? currentState.history.length;
}
function renderMap() {
  const box = $('networkMap'), nodes = currentState.nodes, links = currentState.links;
  if (!nodes.length) { box.innerHTML = '<p class="muted">No nodes available.</p>'; return; }
  const w = 760, h = 300, cx = w/2, cy = h/2, rx = Math.min(285, 85 + nodes.length*19), ry = 103;
  const pos = {};
  nodes.forEach((n,i) => { const a = -Math.PI/2 + (2*Math.PI*i/nodes.length); pos[n.id] = {x:cx+rx*Math.cos(a),y:cy+ry*Math.sin(a)}; });
  let svg = `<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Network nodes and links">`;
  links.forEach(l => {
    const a=pos[l.source], b=pos[l.target]; if(!a||!b)return;
    const mx=(a.x+b.x)/2, my=(a.y+b.y)/2;
    svg += `<line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" class="edge-line ${l.failed?'failed':''}"/>`;
    svg += `<text x="${mx}" y="${my-7}" class="edge-label" text-anchor="middle">${Number(l.latency_ms).toFixed(0)} ms · ${Number(l.congestion).toFixed(0)}%</text>`;
  });
  nodes.forEach(n => {
    const p=pos[n.id], color=n.kind==='Server'?'#169b78':n.kind==='Gateway'?'#d18a2c':'#3867dc';
    svg += `<circle cx="${p.x}" cy="${p.y}" r="19" fill="${color}" class="node-circle"/><text x="${p.x}" y="${p.y+4}" fill="white" font-size="12" font-weight="800" text-anchor="middle">${escapeHtml(n.id)}</text><text x="${p.x}" y="${p.y+34}" class="node-text">${escapeHtml(n.label.slice(0,19))}</text><text x="${p.x}" y="${p.y+47}" class="node-sub">${escapeHtml(n.kind)}</text>`;
  });
  box.innerHTML = svg + '</svg>';
}
function renderLinks() {
  $('linksTable').innerHTML = currentState.links.map(l => `<tr>
    <td><strong>${escapeHtml(l.source)} — ${escapeHtml(l.target)}</strong></td><td>${Number(l.latency_ms).toFixed(1)} ms</td><td>${Number(l.bandwidth_mbps).toFixed(1)} Mbps</td><td>${Number(l.congestion).toFixed(0)}%</td><td>${Number(l.loss_rate).toFixed(0)}%</td>
    <td><span class="status ${l.failed?'failed':''}">${l.failed?'FAILED':'ACTIVE'}</span></td>
    <td><button class="btn btn-small btn-outline" onclick="toggleFailure(${l.id},${!l.failed})">${l.failed?'Restore':'Fail'}</button> <button class="btn btn-small btn-outline" onclick="deleteLink(${l.id})">Delete</button></td></tr>`).join('') || '<tr><td colspan="7">No links available.</td></tr>';
}
function renderHistory() {
  $('historyTable').innerHTML = currentState.history.map(r => `<tr><td>${escapeHtml(r.created_at)}</td><td>${escapeHtml(r.source)} → ${escapeHtml(r.destination)}</td><td>${escapeHtml(r.algorithm)}</td><td>${r.sent}</td><td>${r.delivered}</td><td>${r.dropped}</td><td>${Number(r.avg_delay_ms).toFixed(2)} ms</td><td>${Number(r.throughput_mbps).toFixed(3)} Mbps</td></tr>`).join('') || '<tr><td colspan="8">No simulation runs yet.</td></tr>';
}
function renderConditionSelect() {
  const el=$('conditionLink'), old=el.value;
  el.innerHTML=currentState.links.map(l=>`<option value="${l.id}">${escapeHtml(l.source)} — ${escapeHtml(l.target)}</option>`).join('');
  if(currentState.links.some(l=>String(l.id)===old))el.value=old;
  loadSelectedCondition();
}
function loadSelectedCondition() {
  const l=currentState.links.find(x=>String(x.id)===$('conditionLink').value);
  $('congestionSlider').value=l?.congestion??0; $('lossSlider').value=l?.loss_rate??0;
  $('congestionValue').textContent=`${$('congestionSlider').value}%`; $('lossValue').textContent=`${$('lossSlider').value}%`;
}
async function refresh() {
  currentState=await api('/api/state'); renderStats(); renderMap(); renderLinks(); renderHistory();
  fillSelect('routeSource',currentState.nodes,'A'); fillSelect('routeDestination',currentState.nodes,'F');
  fillSelect('newLinkSource',currentState.nodes); fillSelect('newLinkTarget',currentState.nodes);
  renderConditionSelect();
}
async function toggleFailure(id, failed) { try { await api(`/api/links/${id}`,{method:'PATCH',body:JSON.stringify({failed})}); await refresh(); showToast(failed?'Link failure simulated':'Link restored'); } catch(e){showToast(e.message);} }
async function deleteLink(id) { if(!confirm('Delete this link permanently?'))return; try{await api(`/api/links/${id}`,{method:'DELETE'});await refresh();showToast('Link deleted');}catch(e){showToast(e.message);} }

$('refreshBtn').addEventListener('click',()=>refresh().catch(e=>showToast(e.message)));
$('findRouteBtn').addEventListener('click',async()=>{
  try { const r=await post('/api/route',{source:$('routeSource').value,destination:$('routeDestination').value,algorithm:$('routeAlgorithm').value});
    $('routeResult').innerHTML=r.reachable?`<div class="route-path">${r.path.join(' → ')}</div><div class="route-meta">Algorithm: ${escapeHtml(r.algorithm)} · Total route weight: ${r.cost} · Hops: ${r.hops}</div>`:'<strong>No route available.</strong>';
  }catch(e){showToast(e.message);}
});
$('simulateBtn').addEventListener('click',async()=>{
  const btn=$('simulateBtn');btn.disabled=true;btn.textContent='Simulating…';
  try {const r=await post('/api/simulate',{source:$('routeSource').value,destination:$('routeDestination').value,algorithm:$('routeAlgorithm').value,packet_count:Number($('packetCount').value),packet_size_kb:Number($('packetSize').value)});
    $('simulationResult').classList.remove('muted');
    $('simulationResult').innerHTML=`<strong>Route: ${r.path.join(' → ')}</strong><div class="metric-grid">
      <div class="metric"><strong>${r.delivery_ratio}%</strong><span>Delivery ratio</span></div><div class="metric"><strong>${r.packet_loss}%</strong><span>Packet loss</span></div>
      <div class="metric"><strong>${r.avg_delay_ms} ms</strong><span>Average delay</span></div><div class="metric"><strong>${r.throughput_mbps} Mbps</strong><span>Estimated throughput</span></div></div>
      <p class="help">${r.delivered} delivered · ${r.dropped} dropped · ${r.sent} sent. ${escapeHtml(r.note)}</p>
      <details><summary>View packet log</summary><div class="table-wrap"><table><thead><tr><th>Packet</th><th>Status</th><th>Delay</th></tr></thead><tbody>${r.packets.map(p=>`<tr><td>${p.packet_id}</td><td>${p.status}</td><td>${p.delay_ms} ms</td></tr>`).join('')}</tbody></table></div></details>`;
    await refresh();showToast('Packet simulation completed');
  }catch(e){showToast(e.message);}finally{btn.disabled=false;btn.textContent='Run packet simulation';}
});
$('compareBtn').addEventListener('click',async()=>{
  try{const r=await api(`/api/compare?source=${encodeURIComponent($('routeSource').value)}&destination=${encodeURIComponent($('routeDestination').value)}`);
    $('compareResult').innerHTML=`<div class="compare-table table-wrap"><table><thead><tr><th>Algorithm</th><th>Path</th><th>Weight</th><th>Hops</th></tr></thead><tbody>${r.results.map(x=>`<tr><td>${escapeHtml(x.algorithm)}</td><td>${x.path.length?escapeHtml(x.path.join(' → ')):'Unreachable'}</td><td>${x.cost??'—'}</td><td>${x.hops}</td></tr>`).join('')}</tbody></table></div>`;
  }catch(e){showToast(e.message);}
});
$('addNodeForm').addEventListener('submit',async e=>{e.preventDefault();try{await post('/api/nodes',{id:$('newNodeId').value,label:$('newNodeLabel').value,kind:$('newNodeKind').value});e.target.reset();await refresh();showToast('Node added');}catch(err){showToast(err.message);}});
$('addLinkForm').addEventListener('submit',async e=>{e.preventDefault();try{await post('/api/links',{source:$('newLinkSource').value,target:$('newLinkTarget').value,latency_ms:Number($('newLinkLatency').value),bandwidth_mbps:Number($('newLinkBandwidth').value)});await refresh();showToast('Link created');}catch(err){showToast(err.message);}});
$('conditionLink').addEventListener('change',loadSelectedCondition);
$('congestionSlider').addEventListener('input',()=> $('congestionValue').textContent=`${$('congestionSlider').value}%`);
$('lossSlider').addEventListener('input',()=> $('lossValue').textContent=`${$('lossSlider').value}%`);
$('saveConditionBtn').addEventListener('click',async()=>{try{await api(`/api/links/${$('conditionLink').value}`,{method:'PATCH',body:JSON.stringify({congestion:Number($('congestionSlider').value),loss_rate:Number($('lossSlider').value)})});await refresh();showToast('Link conditions updated');}catch(e){showToast(e.message);}});
$('resetBtn').addEventListener('click',async()=>{if(!confirm('Restore the default network and clear simulation history?'))return;try{await post('/api/reset',{});$('routeResult').innerHTML='<span class="muted">Select source and destination, then calculate a route.</span>';$('simulationResult').textContent='Simulation metrics will appear here.';$('compareResult').innerHTML='';await refresh();showToast('Default network restored');}catch(e){showToast(e.message);}});
refresh().catch(e=>showToast(`Could not load simulator: ${e.message}`));
