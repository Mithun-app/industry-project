/* Forge Industrial Knowledge Assistant — client controller */
const state = {
  view: 'assistant',
  plant: 'Chennai Utilities',
  role: 'operator',
  pin: '',
  operator: 'Engineer',
  recipientEmail: 'mithunkkk@gmail.com',
  rolePinsEnabled: false,
  filterMachine: null,
  filterType: null,
  selectedPhoto: null,
  photoUrl: null,
  callSessionId: null,
  callTimerHandle: null,
  callSeconds: 0,
  recognition: null,
  isListening: false,
};

const VIEW_TITLES = {
  assistant: ['Assistant', 'Ask your plant anything.', 'Grounded procedures, citations, and safety warnings from indexed plant documents.'],
  call: ['Call Assistant', 'Hands-free voice & phone assistant.', 'Live browser voice calls and Twilio telephony webhooks with transcript email.'],
  documents: ['Documents & Data', 'Plant knowledge library & data intake.', 'Upload manuals, SOPs, SDS, or logs and mail data requests directly.'],
  photo: ['Photo Diagnosis', 'Equipment photo intake & email dispatch.', 'Attach machine photos for visual assessment and immediate email routing.'],
  faults: ['Fault Diagnosis', 'Maintenance history fault matcher.', 'Match current symptoms against historical entries in maintenance_log.csv.'],
  workorders: ['Work Orders & LOTO', 'Work orders & pre-work safety sign-off.', 'Create work orders, export PDFs, mail reports, and log LOTO verification.'],
  dashboard: ['Dashboard & Mail', 'Operations telemetry & email outbox.', 'Monitor usage, integrations, and every mailed data or photo request.'],
};

function toast(text) {
  const el = document.getElementById('toast');
  el.textContent = text;
  el.classList.add('show');
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => el.classList.remove('show'), 2800);
}

function authHeaders(extra = {}) {
  return {
    ...extra,
    'X-Forge-Role': state.role,
    'X-Forge-Pin': state.pin || '',
  };
}

function updateAvatar() {
  const name = (document.getElementById('operator-name').value || 'EN').trim();
  state.operator = name || 'Engineer';
  const initials = state.operator
    .split(/\s+/)
    .slice(0, 2)
    .map(part => part[0]?.toUpperCase() || '')
    .join('') || 'EN';
  document.getElementById('operator-avatar').textContent = initials;
}

function setResultBox(id, message, tone = '') {
  const el = document.getElementById(id);
  el.className = 'result-box' + (tone ? ` ${tone}` : '');
  el.textContent = message;
}

function switchView(view) {
  state.view = view;
  document.querySelectorAll('.view-panel').forEach(panel => {
    panel.classList.toggle('active', panel.id === `view-${view}`);
  });
  document.querySelectorAll('[data-view]').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.view === view);
  });
  const [crumb, title, sub] = VIEW_TITLES[view] || VIEW_TITLES.assistant;
  document.getElementById('crumb-label').textContent = crumb;
  document.getElementById('page-title').textContent = title;
  document.getElementById('page-subtitle').textContent = sub;

  if (view === 'documents') loadDocuments();
  if (view === 'workorders') { loadWorkOrders(); loadLotoSignoffs(); }
  if (view === 'dashboard') { loadDashboard(); loadEmails(); }
  if (view === 'call') loadCallSessions();
}

async function loadConfigStatus() {
  try {
    const res = await fetch('/api/config/status');
    if (!res.ok) return;
    const cfg = await res.json();
    state.recipientEmail = cfg.recipient_email || 'mithunkkk@gmail.com';
    state.rolePinsEnabled = Boolean(cfg.role_pins_enabled);
    document.getElementById('sidebar-email').textContent = state.recipientEmail;
    document.querySelectorAll('.recipient-inline').forEach(el => {
      el.textContent = state.recipientEmail;
    });

    const smtpChip = document.getElementById('smtp-status-chip');
    if (cfg.smtp_configured) {
      smtpChip.textContent = `Mail: SMTP ready → ${state.recipientEmail}`;
      smtpChip.className = 'status-chip good';
    } else {
      smtpChip.textContent = `Mail: Local outbox → ${state.recipientEmail}`;
      smtpChip.className = 'status-chip warn';
    }

    const aiChip = document.getElementById('ai-status-chip');
    aiChip.textContent = cfg.ollama_configured ? `AI: ${cfg.ollama_model}` : 'Mode: Grounded retrieval';

    const twilioEl = document.getElementById('twilio-status-val');
    if (twilioEl) {
      twilioEl.textContent = cfg.twilio_configured ? 'Configured' : 'Webhook ready (add TWILIO_* in .env for outbound)';
    }

    const origin = window.location.origin;
    const voiceUrl = document.getElementById('twilio-voice-url');
    const gatherUrl = document.getElementById('twilio-gather-url');
    if (voiceUrl) voiceUrl.textContent = `${origin}/api/call/twilio/voice`;
    if (gatherUrl) gatherUrl.textContent = `${origin}/api/call/twilio/gather`;

    const integrationList = document.getElementById('integration-list');
    if (integrationList) {
      integrationList.replaceChildren();
      const rows = [
        ['Destination email', state.recipientEmail],
        ['SMTP delivery', cfg.smtp_configured ? `Active (${cfg.smtp_host})` : 'Not configured in .env (requests logged in SQLite outbox)'],
        ['Local Ollama chat', cfg.ollama_configured ? cfg.ollama_model : 'Not configured (using BM25 retrieval)'],
        ['Local Vision AI', cfg.vision_configured ? cfg.vision_model : 'Not configured (photo intake + email active)'],
        ['Twilio telephony', cfg.twilio_configured ? 'Active (outbound + webhooks)' : 'Webhooks ready (outbound requires .env)'],
        ['Role PIN protection', cfg.role_pins_enabled ? 'Enabled' : 'Open demo mode (set FORGE_ADMIN_PIN in .env)'],
      ];
      rows.forEach(([k, v]) => {
        const row = document.createElement('div');
        row.className = 'signal';
        const left = document.createElement('span');
        left.textContent = k;
        const right = document.createElement('b');
        right.textContent = v;
        row.append(left, right);
        integrationList.append(row);
      });
    }
  } catch (err) {
    toast('Could not load integration status');
  }
}

function updateScopeLabels() {
  const plantLabel = state.plant === 'all' ? 'All Plants' : state.plant;
  document.getElementById('kb-plant-label').textContent = plantLabel;
  const filters = [
    state.filterMachine ? `Machine: ${state.filterMachine}` : null,
    state.filterType ? `Type: ${state.filterType.toUpperCase()}` : null,
  ].filter(Boolean);
  document.getElementById('chat-scope-label').textContent = `${plantLabel} · ${filters.length ? filters.join(' · ') : 'All document types'}`;
}

function updateRightSources(citations, hasEvidence) {
  const list = document.getElementById('answer-sources-list');
  list.replaceChildren();
  if (!citations || !citations.length) {
    const empty = document.createElement('div');
    empty.className = 'callout';
    empty.textContent = 'No matching source documents found for this query.';
    list.append(empty);
  } else {
    citations.slice(0, 5).forEach(source => {
      const row = document.createElement('div');
      row.className = 'doc';
      row.onclick = () => toast(`${source.source}${source.section ? ' · ' + source.section : ''}`);
      const ext = (source.source.split('.').pop() || 'DOC').toUpperCase().slice(0, 4);
      const icon = document.createElement('div');
      icon.className = 'fileicon' + (ext === 'CSV' ? ' csv' : ext === 'PDF' ? ' pdf' : '');
      icon.textContent = ext;
      const info = document.createElement('div');
      info.className = 'docinfo';
      const title = document.createElement('b');
      title.textContent = source.source;
      const sub = document.createElement('span');
      sub.textContent = [source.section, source.page ? `p. ${source.page}` : null, source.sheet].filter(Boolean).join(' · ') || 'Indexed excerpt';
      info.append(title, sub);
      const dot = document.createElement('span');
      dot.className = 'status';
      dot.textContent = '●';
      row.append(icon, info, dot);
      list.append(row);
    });
  }
  const badge = document.getElementById('evidence-badge');
  const callout = document.getElementById('evidence-callout');
  if (hasEvidence) {
    badge.style.color = 'var(--green)';
    badge.textContent = '● Source-backed';
    callout.textContent = `Answer grounded in ${citations.length} retrieved source citation(s).`;
  } else {
    badge.style.color = 'var(--amber)';
    badge.textContent = '● Needs document';
    callout.textContent = `Insufficient evidence. Upload the manual/SOP or mail a data request to ${state.recipientEmail}.`;
  }
}

async function sendFeedback(queryId, vote, btn, sibling) {
  try {
    const res = await fetch('/api/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query_id: queryId, vote }),
    });
    if (!res.ok) throw new Error('Feedback failed');
    btn.classList.add('voted');
    sibling.classList.remove('voted');
    toast('Feedback recorded in audit log');
  } catch (err) {
    toast('Could not save feedback');
  }
}

async function mailAnswerSummary(question, result) {
  const citationsText = (result.citations || [])
    .map(c => `- ${c.source}${c.section ? ' · ' + c.section : ''}: ${c.snippet || ''}`)
    .join('\n');
  try {
    const res = await fetch('/api/requests/email', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        category: 'assistant_report',
        subject: `Assistant Inquiry: ${question.slice(0, 80)}`,
        plant: state.plant === 'all' ? 'Chennai Utilities' : state.plant,
        asset: state.filterMachine || '',
        requested_by: state.operator,
        details: `Question: ${question}\n\nAnswer:\n${result.answer}\n\nCitations:\n${citationsText || 'None'}`,
      }),
    });
    const data = await res.json();
    toast(data.message || `Logged for ${state.recipientEmail}`);
  } catch (err) {
    toast('Email dispatch failed');
  }
}

function speakText(text) {
  if (!('speechSynthesis' in window)) {
    toast('Speech synthesis is not supported in this browser');
    return;
  }
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  utter.rate = 1.0;
  window.speechSynthesis.speak(utter);
}

async function askQuestion() {
  const input = document.getElementById('question');
  const question = input.value.trim();
  if (question.length < 2) return;

  const thread = document.getElementById('thread');
  const btn = document.getElementById('ask-btn');
  btn.disabled = true;
  btn.textContent = '…';

  const userMsg = document.createElement('div');
  userMsg.className = 'msg usermsg';
  const uBadge = document.createElement('div');
  uBadge.className = 'badge';
  uBadge.textContent = document.getElementById('operator-avatar').textContent;
  const uBubble = document.createElement('div');
  uBubble.className = 'bubble';
  uBubble.textContent = question;
  userMsg.append(uBadge, uBubble);
  thread.append(userMsg);

  const reply = document.createElement('div');
  reply.className = 'msg';
  const aBadge = document.createElement('div');
  aBadge.className = 'badge';
  aBadge.textContent = 'F';
  const bubble = document.createElement('div');
  bubble.className = 'bubble';
  bubble.textContent = 'Searching indexed plant documents…';
  reply.append(aBadge, bubble);
  thread.append(reply);
  input.value = '';
  thread.scrollTop = thread.scrollHeight;

  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        question,
        plant: state.plant === 'all' ? null : state.plant,
        machine: state.filterMachine,
        doc_type: state.filterType,
        operator: state.operator,
      }),
    });
    if (!res.ok) throw new Error('Assistant service unavailable');
    const result = await res.json();

    bubble.replaceChildren();
    const lead = document.createElement('p');
    lead.className = 'answerlead';
    lead.textContent = result.answer || "I don't have enough information to answer that.";
    bubble.append(lead);

    (result.safety_warnings || []).forEach(source => {
      const warning = document.createElement('div');
      warning.className = 'safety';
      const label = document.createElement('b');
      label.textContent = `Safety source · ${source.source}${source.section ? ' · ' + source.section : ''}: `;
      warning.append(label, document.createTextNode(source.snippet || 'Review the cited safety procedure before work.'));
      bubble.append(warning);
    });

    if (result.citations && result.citations.length) {
      const cites = document.createElement('div');
      cites.className = 'citations';
      result.citations.forEach(source => {
        const cite = document.createElement('button');
        cite.type = 'button';
        cite.className = 'cite';
        cite.textContent = `↗ ${source.source}${source.page ? ' · p. ' + source.page : ''}${source.sheet ? ' · ' + source.sheet : ''}${source.section ? ' · ' + source.section : ''}`;
        cite.onclick = () => toast(`${source.source}${source.section ? ' · ' + source.section : ''}`);
        cites.append(cite);
      });
      bubble.append(cites);
      result.citations.forEach(source => {
        if (!source.snippet) return;
        const details = document.createElement('details');
        details.className = 'evidence-excerpt';
        const summary = document.createElement('summary');
        summary.textContent = `View excerpt · ${source.source}${source.section ? ' · ' + source.section : ''}`;
        const excerpt = document.createElement('p');
        excerpt.textContent = source.snippet;
        details.append(summary, excerpt);
        bubble.append(details);
      });
    }

    if (!result.has_evidence) {
      const hint = document.createElement('p');
      hint.textContent = `No indexed match yet. Upload the document in Documents & Data or mail a request to ${state.recipientEmail}.`;
      bubble.append(hint);
    }

    const actions = document.createElement('div');
    actions.className = 'msg-actions';
    const upBtn = document.createElement('button');
    upBtn.type = 'button';
    upBtn.className = 'mini-btn';
    upBtn.textContent = '👍 Helpful';
    const downBtn = document.createElement('button');
    downBtn.type = 'button';
    downBtn.className = 'mini-btn';
    downBtn.textContent = '👎 Needs review';
    upBtn.onclick = () => sendFeedback(result.query_id, 'up', upBtn, downBtn);
    downBtn.onclick = () => sendFeedback(result.query_id, 'down', downBtn, upBtn);

    const mailBtn = document.createElement('button');
    mailBtn.type = 'button';
    mailBtn.className = 'mini-btn';
    mailBtn.textContent = '✉ Mail report';
    mailBtn.onclick = () => mailAnswerSummary(question, result);

    const woBtn = document.createElement('button');
    woBtn.type = 'button';
    woBtn.className = 'mini-btn';
    woBtn.textContent = '▣ Create Work Order';
    woBtn.onclick = () => {
      document.getElementById('wo-asset').value = state.filterMachine || 'Pump P-101';
      document.getElementById('wo-issue').value = question;
      document.getElementById('wo-observations').value = result.answer || '';
      switchView('workorders');
    };

    const speakBtn = document.createElement('button');
    speakBtn.type = 'button';
    speakBtn.className = 'mini-btn';
    speakBtn.textContent = '🔊 Speak';
    speakBtn.onclick = () => speakText(result.answer || '');

    actions.append(upBtn, downBtn, mailBtn, woBtn, speakBtn);
    bubble.append(actions);

    updateRightSources(result.citations || [], result.has_evidence);
  } catch (err) {
    bubble.textContent = 'The assistant service is unavailable. Verify the backend is running.';
  } finally {
    btn.disabled = false;
    btn.textContent = 'Ask ↑';
    thread.scrollTop = thread.scrollHeight;
  }
}

/* ---------- DOCUMENTS & DATA ---------- */
async function loadDocuments() {
  try {
    const param = state.plant && state.plant !== 'all' ? `?plant=${encodeURIComponent(state.plant)}` : '';
    const res = await fetch(`/api/documents${param}`);
    const data = await res.json();
    const docs = data.documents || [];
    document.getElementById('kb-doc-count').textContent = String(docs.length);
    const totalChunks = docs.reduce((acc, d) => acc + (d.chunk_count || 0), 0);
    document.getElementById('kb-chunk-count').textContent = String(totalChunks);

    const tbody = document.getElementById('docs-table-body');
    if (!tbody) return;
    tbody.replaceChildren();
    if (!docs.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 7;
      td.textContent = 'No documents indexed for this plant filter yet.';
      tr.append(td);
      tbody.append(tr);
      return;
    }
    docs.forEach(doc => {
      const tr = document.createElement('tr');
      [
        doc.source,
        doc.plant || 'Chennai Utilities',
        doc.machine || '—',
        (doc.document_type || 'txt').toUpperCase(),
        String(doc.chunk_count || 0),
        doc.sample ? 'Sample' : `Uploaded (${doc.uploaded_by || 'Operator'})`,
      ].forEach(val => {
        const td = document.createElement('td');
        td.textContent = val;
        tr.append(td);
      });
      const actionTd = document.createElement('td');
      if (!doc.sample) {
        const del = document.createElement('button');
        del.type = 'button';
        del.className = 'btn-danger';
        del.textContent = 'Delete';
        del.onclick = () => deleteDocument(doc.id, doc.source);
        actionTd.append(del);
      } else {
        actionTd.textContent = 'Built-in';
      }
      tr.append(actionTd);
      tbody.append(tr);
    });
  } catch (err) {
    toast('Failed to load document library');
  }
}

async function deleteDocument(id, name) {
  try {
    const res = await fetch(`/api/documents/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      headers: authHeaders(),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      toast(err.detail || 'Switch role to Maintenance Lead or Admin to delete');
      return;
    }
    toast(`Deleted ${name}`);
    loadDocuments();
  } catch (err) {
    toast('Delete failed');
  }
}

/* ---------- PHOTO DIAGNOSIS ---------- */
function selectPhoto(file) {
  if (!file) return;
  if (!file.type.startsWith('image/')) {
    setResultBox('photo-result', 'Choose a valid JPEG, PNG, or WebP image file.', 'error');
    return;
  }
  if (file.size > 10 * 1024 * 1024) {
    setResultBox('photo-result', 'Image exceeds 10 MB limit.', 'error');
    return;
  }
  state.selectedPhoto = file;
  if (state.photoUrl) URL.revokeObjectURL(state.photoUrl);
  state.photoUrl = URL.createObjectURL(file);
  const preview = document.getElementById('photo-preview');
  preview.src = state.photoUrl;
  preview.style.display = 'block';
  document.getElementById('photo-analyze').disabled = false;
  setResultBox('photo-result', `Photo ready (${file.name}). Click "Analyze & Mail Request" to process and send to ${state.recipientEmail}.`);
}

async function analyzeAndMailPhoto() {
  if (!state.selectedPhoto) return;
  const btn = document.getElementById('photo-analyze');
  btn.disabled = true;
  setResultBox('photo-result', 'Uploading photo, running safety assessment, and emailing request…');
  try {
    const form = new FormData();
    form.append('image', state.selectedPhoto);
    form.append('question', document.getElementById('photo-context').value.trim());
    form.append('asset', document.getElementById('photo-asset').value.trim());
    form.append('plant', state.plant === 'all' ? 'Chennai Utilities' : state.plant);
    form.append('requested_by', state.operator);
    form.append('mail_to_admin', String(document.getElementById('photo-mail-check').checked));

    const res = await fetch('/api/diagnose-image', { method: 'POST', body: form });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Photo upload failed');

    const box = document.getElementById('photo-result');
    box.className = data.email_result?.sent ? 'result-box good' : 'result-box warn';
    box.replaceChildren();
    [
      ['Possible issue', data.likely_issue],
      ['Observations', data.observations],
      ['Safe next steps', data.safe_next_steps],
      ['Safety warning', data.safety_warning],
      ['Email status', data.email_result ? data.email_result.message : 'Email skipped'],
    ].filter(([, v]) => v).forEach(([label, val]) => {
      const p = document.createElement('p');
      const strong = document.createElement('strong');
      strong.textContent = `${label}: `;
      p.append(strong, document.createTextNode(val));
      box.append(p);
    });
    const woShortcut = document.createElement('button');
    woShortcut.type = 'button';
    woShortcut.className = 'btn-secondary';
    woShortcut.textContent = 'Create Work Order from Photo';
    woShortcut.onclick = () => {
      document.getElementById('wo-asset').value = document.getElementById('photo-asset').value.trim() || 'Equipment Photo';
      document.getElementById('wo-issue').value = document.getElementById('photo-context').value.trim() || 'Photo inspection requested';
      document.getElementById('wo-observations').value = `${data.likely_issue || ''}\n${data.observations || ''}`.trim();
      switchView('workorders');
    };
    box.append(woShortcut);
  } catch (err) {
    setResultBox('photo-result', err.message || 'Photo request failed.', 'error');
  } finally {
    btn.disabled = false;
  }
}

/* ---------- WORK ORDERS & LOTO ---------- */
async function loadWorkOrders() {
  try {
    const param = state.plant && state.plant !== 'all' ? `?plant=${encodeURIComponent(state.plant)}` : '';
    const res = await fetch(`/api/work-orders${param}`);
    const data = await res.json();
    const tbody = document.getElementById('wo-table-body');
    tbody.replaceChildren();
    const rows = data.work_orders || [];
    if (!rows.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 7;
      td.textContent = 'No work orders created yet.';
      tr.append(td);
      tbody.append(tr);
      return;
    }
    rows.forEach(order => {
      const tr = document.createElement('tr');
      const idTd = document.createElement('td');
      idTd.textContent = `WO-${order.id}`;
      const assetTd = document.createElement('td');
      assetTd.textContent = order.asset;
      const plantTd = document.createElement('td');
      plantTd.textContent = order.plant;
      const prioTd = document.createElement('td');
      const prioPill = document.createElement('span');
      prioPill.className = `pill ${order.priority}`;
      prioPill.textContent = order.priority.toUpperCase();
      prioTd.append(prioPill);
      const issueTd = document.createElement('td');
      issueTd.textContent = order.issue;

      const statusTd = document.createElement('td');
      const sel = document.createElement('select');
      sel.className = 'role-select';
      ['open', 'in_progress', 'completed'].forEach(st => {
        const opt = document.createElement('option');
        opt.value = st;
        opt.textContent = st.replace('_', ' ');
        opt.selected = order.status === st;
        sel.append(opt);
      });
      sel.onchange = async () => {
        const r = await fetch(`/api/work-orders/${order.id}`, {
          method: 'PATCH',
          headers: authHeaders({ 'Content-Type': 'application/json' }),
          body: JSON.stringify({ status: sel.value }),
        });
        toast(r.ok ? `WO-${order.id} updated to ${sel.value}` : 'Status update failed');
      };
      statusTd.append(sel);

      const actTd = document.createElement('td');
      const mailBtn = document.createElement('button');
      mailBtn.type = 'button';
      mailBtn.className = 'mini-btn';
      mailBtn.textContent = '✉ Mail PDF';
      mailBtn.onclick = async () => {
        const r = await fetch(`/api/work-orders/${order.id}/email`, { method: 'POST' });
        const d = await r.json();
        toast(d.message || 'Dispatched');
      };
      actTd.append(mailBtn);

      tr.append(idTd, assetTd, plantTd, prioTd, issueTd, statusTd, actTd);
      tbody.append(tr);
    });
  } catch (err) {
    toast('Failed to load work orders');
  }
}

async function loadLotoSignoffs() {
  try {
    const res = await fetch('/api/safety/checklists');
    const data = await res.json();
    const list = document.getElementById('loto-list');
    list.replaceChildren();
    const items = data.signoffs || [];
    if (!items.length) {
      list.textContent = 'No safety sign-offs logged yet.';
      list.className = 'callout';
      return;
    }
    items.slice(0, 5).forEach(item => {
      const row = document.createElement('div');
      row.className = 'signal';
      const left = document.createElement('span');
      left.textContent = `${item.asset} · ${item.operator_name}`;
      const right = document.createElement('b');
      right.textContent = 'LOTO + Zero Energy + PPE ✓';
      row.append(left, right);
      list.append(row);
    });
  } catch (err) {
    // ignore
  }
}

/* ---------- CALL ASSISTANT ---------- */
function appendCallTurn(speaker, text, safetyFlagged = false) {
  const box = document.getElementById('call-transcript');
  const item = document.createElement('div');
  item.className = `turn ${speaker === 'caller' ? 'caller' : 'assistant'}`;
  const label = document.createElement('small');
  label.textContent = speaker === 'caller' ? state.operator : (safetyFlagged ? 'Forge Voice · ⚠ Safety Priority' : 'Forge Voice');
  const body = document.createElement('div');
  body.textContent = text;
  item.append(label, body);
  box.append(item);
  box.scrollTop = box.scrollHeight;
}

function formatDuration(sec) {
  const m = String(Math.floor(sec / 60)).padStart(2, '0');
  const s = String(sec % 60).padStart(2, '0');
  return `${m}:${s}`;
}

async function startVoiceCall() {
  try {
    const res = await fetch('/api/call/session/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        caller: state.operator,
        plant: state.plant === 'all' ? 'Chennai Utilities' : state.plant,
      }),
    });
    const data = await res.json();
    state.callSessionId = data.session.id;
    state.callSeconds = 0;
    clearInterval(state.callTimerHandle);
    state.callTimerHandle = setInterval(() => {
      state.callSeconds += 1;
      document.getElementById('call-timer').textContent = formatDuration(state.callSeconds);
    }, 1000);

    document.getElementById('call-dot').classList.add('live');
    document.getElementById('call-status-label').textContent = `Live Call · ${state.callSessionId}`;
    document.getElementById('nav-call-pill').textContent = 'Live';
    document.getElementById('call-start-btn').disabled = true;
    document.getElementById('call-end-btn').disabled = false;
    document.getElementById('call-mic-btn').disabled = false;
    document.getElementById('call-text-input').disabled = false;
    document.getElementById('call-send-btn').disabled = false;

    const box = document.getElementById('call-transcript');
    box.replaceChildren();
    const greeting = `Forge Voice connected for ${state.plant === 'all' ? 'all plants' : state.plant}. Ask your equipment or safety question.`;
    appendCallTurn('assistant', greeting);
    if (document.getElementById('call-autospeak').checked && 'speechSynthesis' in window) {
      speakText(greeting);
    }
  } catch (err) {
    toast('Could not start voice call session');
  }
}

async function sendCallTurn(utterance) {
  if (!state.callSessionId || !utterance.trim()) return;
  const clean = utterance.trim();
  appendCallTurn('caller', clean);
  document.getElementById('call-text-input').value = '';
  try {
    const res = await fetch('/api/call/turn', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: state.callSessionId,
        utterance: clean,
        plant: state.plant === 'all' ? 'Chennai Utilities' : state.plant,
        caller: state.operator,
      }),
    });
    const data = await res.json();
    const hasSafety = Boolean((data.safety_warnings || []).length);
    appendCallTurn('assistant', data.spoken_text, hasSafety);
    if (data.escalated_email) {
      toast(data.escalated_email.message || `Escalation logged for ${state.recipientEmail}`);
    }
    if (document.getElementById('call-autospeak').checked && 'speechSynthesis' in window) {
      speakText(data.spoken_text);
    }
  } catch (err) {
    appendCallTurn('assistant', 'Call turn failed. Check backend connectivity.');
  }
}

async function endVoiceCall() {
  if (!state.callSessionId) return;
  if (state.recognition && state.isListening) {
    state.recognition.stop();
  }
  window.speechSynthesis?.cancel();
  clearInterval(state.callTimerHandle);
  const sid = state.callSessionId;
  state.callSessionId = null;

  document.getElementById('call-dot').classList.remove('live');
  document.getElementById('call-status-label').textContent = 'Call ended — transcript archived';
  document.getElementById('nav-call-pill').textContent = 'Ready';
  document.getElementById('call-start-btn').disabled = false;
  document.getElementById('call-end-btn').disabled = true;
  document.getElementById('call-mic-btn').disabled = true;
  document.getElementById('call-text-input').disabled = true;
  document.getElementById('call-send-btn').disabled = true;

  try {
    const res = await fetch(`/api/call/session/${encodeURIComponent(sid)}/end`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email_summary: true }),
    });
    const data = await res.json();
    const emailMsg = data.session?.email_result?.message;
    toast(emailMsg || 'Call ended and logged');
    loadCallSessions();
  } catch (err) {
    toast('Call ended');
  }
}

function toggleMicrophone() {
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    toast('Browser speech recognition unavailable here; type or use quick prompts below.');
    return;
  }
  if (state.isListening && state.recognition) {
    state.recognition.stop();
    return;
  }
  const rec = new SpeechRec();
  rec.lang = 'en-IN';
  rec.interimResults = false;
  rec.maxAlternatives = 1;
  rec.onstart = () => {
    state.isListening = true;
    document.getElementById('call-mic-btn').textContent = '⏹ Stop Mic';
    toast('Listening… speak your question');
  };
  rec.onresult = event => {
    const transcript = event.results?.[0]?.[0]?.transcript;
    if (transcript) sendCallTurn(transcript);
  };
  rec.onerror = event => {
    toast(`Mic error: ${event.error}. You can also type below.`);
  };
  rec.onend = () => {
    state.isListening = false;
    document.getElementById('call-mic-btn').textContent = '🎙 Listen (Mic)';
  };
  state.recognition = rec;
  rec.start();
}

async function loadCallSessions() {
  try {
    const res = await fetch('/api/call/sessions');
    const data = await res.json();
    const list = document.getElementById('call-history-list');
    list.replaceChildren();
    const sessions = data.sessions || [];
    if (!sessions.length) {
      list.textContent = 'No calls recorded yet.';
      return;
    }
    sessions.slice(0, 6).forEach(s => {
      const row = document.createElement('div');
      row.className = 'signal';
      const left = document.createElement('span');
      left.textContent = `${s.channel.toUpperCase()} · ${s.caller} (${s.turn_count || 0} turns)`;
      const right = document.createElement('b');
      right.textContent = s.summary_emailed ? `${s.status} · emailed` : s.status;
      row.append(left, right);
      list.append(row);
    });
  } catch (err) {
    // ignore
  }
}

/* ---------- DASHBOARD & EMAIL OUTBOX ---------- */
async function loadDashboard() {
  try {
    const res = await fetch('/api/admin/summary', { headers: authHeaders() });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      toast(err.detail || 'Admin/Lead PIN required for dashboard');
      return;
    }
    const data = await res.json();
    document.getElementById('kpi-docs').textContent = String(data.document_count ?? 0);
    document.getElementById('kpi-queries').textContent = String(data.query_count ?? 0);
    document.getElementById('kpi-wo').textContent = `${data.work_orders_open ?? 0} / ${data.work_orders_total ?? 0}`;
    document.getElementById('kpi-emails').textContent = `${data.emails_sent ?? 0} / ${data.emails_total ?? 0}`;

    const topEl = document.getElementById('top-queries-list');
    topEl.replaceChildren();
    const meta = document.createElement('div');
    meta.className = 'signal';
    meta.innerHTML = '';
    const mLeft = document.createElement('span');
    mLeft.textContent = `Feedback (+${data.feedback?.up || 0} / -${data.feedback?.down || 0}) · Calls: ${data.call_count || 0} · LOTO: ${data.signoff_count || 0}`;
    const mRight = document.createElement('b');
    mRight.textContent = `Unanswered: ${data.unanswered_count || 0}`;
    meta.append(mLeft, mRight);
    topEl.append(meta);

    (data.top_queries || []).forEach(q => {
      const row = document.createElement('div');
      row.className = 'signal';
      const left = document.createElement('span');
      left.textContent = q.question;
      const right = document.createElement('b');
      right.textContent = `${q.count}×`;
      row.append(left, right);
      topEl.append(row);
    });
  } catch (err) {
    toast('Could not load dashboard metrics');
  }
}

async function loadEmails() {
  try {
    const res = await fetch('/api/emails');
    const data = await res.json();
    const tbody = document.getElementById('email-table-body');
    tbody.replaceChildren();
    const emails = data.emails || [];
    if (!emails.length) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 6;
      td.textContent = `No email requests logged yet. Uploads, photos, work orders, and calls log to ${state.recipientEmail}.`;
      tr.append(td);
      tbody.append(tr);
      return;
    }
    emails.forEach(item => {
      const tr = document.createElement('tr');
      const cells = [
        (item.created_at || '').slice(0, 19).replace('T', ' '),
        item.category,
        item.recipient,
        item.subject,
        item.attachment_name || '—',
      ];
      cells.forEach(text => {
        const td = document.createElement('td');
        td.textContent = text;
        tr.append(td);
      });
      const statusTd = document.createElement('td');
      const pill = document.createElement('span');
      pill.className = `pill ${item.status}`;
      pill.textContent = item.status;
      pill.title = item.error_detail || '';
      statusTd.append(pill);
      tr.append(statusTd);
      tbody.append(tr);
    });
  } catch (err) {
    toast('Failed to load email outbox');
  }
}

/* ---------- EVENT WIRING ---------- */
document.addEventListener('DOMContentLoaded', () => {
  loadConfigStatus();
  loadDocuments();
  updateAvatar();
  updateScopeLabels();

  document.querySelectorAll('[data-view]').forEach(btn => {
    btn.addEventListener('click', () => switchView(btn.dataset.view));
  });

  document.getElementById('plant-select').addEventListener('change', e => {
    state.plant = e.target.value;
    updateScopeLabels();
    loadDocuments();
    if (state.view === 'workorders') loadWorkOrders();
  });

  document.getElementById('operator-name').addEventListener('input', updateAvatar);

  document.getElementById('role-select').addEventListener('change', async e => {
    const chosen = e.target.value;
    let pin = '';
    if (state.rolePinsEnabled && (chosen === 'admin' || chosen === 'lead')) {
      pin = window.prompt(`Enter ${chosen.toUpperCase()} PIN:`) || '';
      const res = await fetch('/api/auth/verify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ role: chosen, pin }),
      });
      if (!res.ok) {
        toast('Invalid PIN — staying in previous role');
        e.target.value = state.role;
        return;
      }
    }
    state.role = chosen;
    state.pin = pin;
    toast(`Active role: ${chosen}`);
    if (state.view === 'dashboard') loadDashboard();
  });

  // Assistant filters & ask
  document.querySelectorAll('#filter-row .filter').forEach(btn => {
    btn.addEventListener('click', () => {
      if (btn.dataset.filterMachine) {
        const active = btn.classList.toggle('active');
        state.filterMachine = active ? btn.dataset.filterMachine : null;
      } else if (btn.dataset.filterType) {
        const wasActive = btn.classList.contains('active');
        document.querySelectorAll('[data-filter-type]').forEach(b => b.classList.remove('active'));
        if (!wasActive) {
          btn.classList.add('active');
          state.filterType = btn.dataset.filterType;
        } else {
          state.filterType = null;
        }
      }
      updateScopeLabels();
    });
  });

  document.getElementById('ask-btn').addEventListener('click', askQuestion);
  document.getElementById('question').addEventListener('keydown', e => {
    if (e.key === 'Enter') askQuestion();
  });

  // Upload form
  document.getElementById('upload-form').addEventListener('submit', async e => {
    e.preventDefault();
    const fileInput = document.getElementById('upload-file');
    if (!fileInput.files.length) return;
    const btn = document.getElementById('upload-submit-btn');
    btn.disabled = true;
    setResultBox('upload-result', 'Uploading, indexing, and mailing file…');
    try {
      const form = new FormData();
      form.append('file', fileInput.files[0]);
      form.append('plant', state.plant === 'all' ? 'Chennai Utilities' : state.plant);
      form.append('machine', document.getElementById('upload-machine').value.trim());
      form.append('document_type', document.getElementById('upload-doctype').value);
      form.append('requested_by', state.operator);
      form.append('mail_to_admin', String(document.getElementById('upload-mail-check').checked));

      const res = await fetch('/api/upload', { method: 'POST', body: form });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Upload failed');
      const mailNote = data.email_result ? ` | ${data.email_result.message}` : '';
      setResultBox(
        'upload-result',
        `Indexed "${data.source}" (${data.chunk_count} chunk(s))${mailNote}`,
        data.email_result?.sent ? 'good' : 'warn'
      );
      fileInput.value = '';
      loadDocuments();
    } catch (err) {
      setResultBox('upload-result', err.message || 'Upload error', 'error');
    } finally {
      btn.disabled = false;
    }
  });

  // Custom data email request form
  document.getElementById('data-email-form').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const res = await fetch('/api/requests/email', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          category: 'data_request',
          subject: document.getElementById('req-subject').value.trim(),
          asset: document.getElementById('req-asset').value.trim(),
          details: document.getElementById('req-details').value.trim(),
          plant: state.plant === 'all' ? 'Chennai Utilities' : state.plant,
          requested_by: state.operator,
        }),
      });
      const data = await res.json();
      setResultBox('data-email-result', data.message || 'Request logged.', data.sent ? 'good' : 'warn');
      if (res.ok) e.target.reset();
    } catch (err) {
      setResultBox('data-email-result', 'Failed to send data request.', 'error');
    }
  });

  // Photo inputs
  document.getElementById('camera-input').addEventListener('change', e => {
    selectPhoto(e.target.files[0]);
    e.target.value = '';
  });
  document.getElementById('gallery-input').addEventListener('change', e => {
    selectPhoto(e.target.files[0]);
    e.target.value = '';
  });
  document.getElementById('photo-analyze').addEventListener('click', analyzeAndMailPhoto);

  // Fault diagnosis
  document.getElementById('fault-form').addEventListener('submit', async e => {
    e.preventDefault();
    const symptom = document.getElementById('fault-symptom').value.trim();
    if (symptom.length < 2) return;
    const container = document.getElementById('fault-results');
    container.textContent = 'Searching maintenance logs…';
    try {
      const res = await fetch('/api/diagnose', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ symptom, plant: state.plant === 'all' ? null : state.plant }),
      });
      const data = await res.json();
      container.replaceChildren();
      const summary = document.createElement('p');
      summary.textContent = data.message;
      container.append(summary);
      (data.matches || []).forEach(match => {
        const box = document.createElement('div');
        box.className = 'result-box';
        const head = document.createElement('strong');
        head.textContent = `${match.source} (score ${match.score})`;
        const body = document.createElement('p');
        body.textContent = match.snippet;
        const btnRow = document.createElement('div');
        btnRow.style.display = 'flex';
        btnRow.style.gap = '8px';
        const woBtn = document.createElement('button');
        woBtn.type = 'button';
        woBtn.className = 'mini-btn';
        woBtn.textContent = '▣ Escalate to Work Order';
        woBtn.onclick = () => {
          document.getElementById('wo-issue').value = symptom;
          document.getElementById('wo-observations').value = match.snippet;
          switchView('workorders');
        };
        const mailBtn = document.createElement('button');
        mailBtn.type = 'button';
        mailBtn.className = 'mini-btn';
        mailBtn.textContent = '✉ Mail Match';
        mailBtn.onclick = async () => {
          const r = await fetch('/api/requests/email', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              category: 'fault_diagnosis',
              subject: `Fault Diagnosis Match: ${symptom.slice(0, 60)}`,
              details: `Symptom: ${symptom}\n\nMatched Log (${match.source}):\n${match.snippet}`,
              plant: state.plant === 'all' ? 'Chennai Utilities' : state.plant,
              requested_by: state.operator,
            }),
          });
          const d = await r.json();
          toast(d.message || 'Dispatched');
        };
        btnRow.append(woBtn, mailBtn);
        box.append(head, body, btnRow);
        container.append(box);
      });
    } catch (err) {
      container.textContent = 'Fault lookup failed.';
    }
  });

  // Work order creation & PDF
  document.getElementById('wo-form').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const res = await fetch('/api/work-orders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          asset: document.getElementById('wo-asset').value.trim(),
          priority: document.getElementById('wo-priority').value,
          issue: document.getElementById('wo-issue').value.trim(),
          observations: document.getElementById('wo-observations').value.trim(),
          requested_by: state.operator,
          plant: state.plant === 'all' ? 'Chennai Utilities' : state.plant,
          email_notify: document.getElementById('wo-mail-check').checked,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not create work order');
      const mailNote = data.email_result ? ` | ${data.email_result.message}` : '';
      setResultBox('wo-result', `Created Work Order WO-${data.work_order.id}${mailNote}`, data.email_result?.sent ? 'good' : 'warn');
      e.target.reset();
      loadWorkOrders();
    } catch (err) {
      setResultBox('wo-result', err.message || 'Failed to create work order', 'error');
    }
  });

  document.getElementById('wo-pdf-btn').addEventListener('click', async () => {
    const asset = document.getElementById('wo-asset').value.trim() || 'Pump P-101';
    const issue = document.getElementById('wo-issue').value.trim() || 'Scheduled maintenance inspection';
    const observations = document.getElementById('wo-observations').value.trim();
    const res = await fetch('/api/work-orders.pdf', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        asset,
        issue,
        observations,
        requested_by: state.operator,
        plant: state.plant === 'all' ? 'Chennai Utilities' : state.plant,
        priority: document.getElementById('wo-priority').value,
      }),
    });
    if (!res.ok) {
      toast('PDF generation failed');
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'forge-work-order-draft.pdf';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });

  // LOTO sign-off
  document.getElementById('loto-form').addEventListener('submit', async e => {
    e.preventDefault();
    try {
      const res = await fetch('/api/safety/checklists', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          asset: document.getElementById('loto-asset').value.trim(),
          plant: state.plant === 'all' ? 'Chennai Utilities' : state.plant,
          operator_name: state.operator,
          loto_verified: document.getElementById('loto-check-1').checked,
          zero_energy_verified: document.getElementById('loto-check-2').checked,
          ppe_verified: document.getElementById('loto-check-3').checked,
          notes: document.getElementById('loto-notes').value.trim(),
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Sign-off failed');
      toast(`Safety sign-off recorded for ${data.signoff.asset}`);
      e.target.reset();
      loadLotoSignoffs();
    } catch (err) {
      toast(err.message || 'Check all safety confirmations');
    }
  });

  // Call assistant controls
  document.getElementById('call-start-btn').addEventListener('click', startVoiceCall);
  document.getElementById('call-end-btn').addEventListener('click', endVoiceCall);
  document.getElementById('call-mic-btn').addEventListener('click', toggleMicrophone);
  document.getElementById('call-send-btn').addEventListener('click', () => {
    sendCallTurn(document.getElementById('call-text-input').value);
  });
  document.getElementById('call-text-input').addEventListener('keydown', e => {
    if (e.key === 'Enter') sendCallTurn(e.target.value);
  });
  document.querySelectorAll('.call-quick').forEach(btn => {
    btn.addEventListener('click', async () => {
      if (!state.callSessionId) await startVoiceCall();
      await sendCallTurn(btn.dataset.utterance);
    });
  });

  document.getElementById('outbound-call-btn').addEventListener('click', async () => {
    const phone = document.getElementById('outbound-phone').value.trim();
    if (!phone) return;
    try {
      const res = await fetch('/api/call/outbound', {
        method: 'POST',
        headers: authHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ to_number: phone, plant: state.plant === 'all' ? 'Chennai Utilities' : state.plant }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Outbound call failed');
      setResultBox('outbound-call-result', `Call initiated (SID: ${data.sid})`, 'good');
    } catch (err) {
      setResultBox('outbound-call-result', err.message, 'warn');
    }
  });

  // Test email
  document.getElementById('test-email-btn').addEventListener('click', async () => {
    try {
      const res = await fetch('/api/emails/test', {
        method: 'POST',
        headers: authHeaders(),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Role Lead/Admin required');
      setResultBox('test-email-result', data.message, data.sent ? 'good' : 'warn');
      loadEmails();
      loadDashboard();
    } catch (err) {
      setResultBox('test-email-result', err.message, 'error');
    }
  });

  // Corner quick launcher
  const cornerPanel = document.getElementById('corner-panel');
  const cornerLauncher = document.getElementById('corner-launcher');
  const cornerInput = document.getElementById('corner-question');
  const cornerMessages = document.getElementById('corner-messages');

  function setCornerOpen(open) {
    cornerPanel.hidden = !open;
    cornerLauncher.setAttribute('aria-expanded', String(open));
    if (open) cornerInput.focus();
    else cornerLauncher.focus();
  }
  cornerLauncher.addEventListener('click', () => setCornerOpen(cornerPanel.hidden));
  document.getElementById('corner-close').addEventListener('click', () => setCornerOpen(false));
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !cornerPanel.hidden) setCornerOpen(false);
  });

  document.getElementById('corner-form').addEventListener('submit', async e => {
    e.preventDefault();
    const q = cornerInput.value.trim();
    if (!q) return;
    const u = document.createElement('div');
    u.className = 'corner-message user';
    u.textContent = q;
    cornerMessages.append(u);
    cornerInput.value = '';
    const pending = document.createElement('div');
    pending.className = 'corner-message';
    pending.textContent = 'Searching indexed documents…';
    cornerMessages.append(pending);
    cornerMessages.scrollTop = cornerMessages.scrollHeight;
    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: q, plant: state.plant === 'all' ? null : state.plant, operator: state.operator }),
      });
      const result = await res.json();
      pending.textContent = result.answer || "I don't have enough information to answer that.";
      for (const s of result.citations || []) {
        const cite = document.createElement('span');
        cite.className = 'corner-cite';
        cite.textContent = `↗ ${s.source}${s.section ? ' · ' + s.section : ''}`;
        pending.append(cite);
      }
    } catch (err) {
      pending.textContent = 'Assistant service unavailable.';
    }
    cornerMessages.scrollTop = cornerMessages.scrollHeight;
  });

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => navigator.serviceWorker.register('./service-worker.js').catch(() => {}));
  }
});
