// ================= APP STORE — Phase 3: Shared State + Event Bus =================
// Cross-panel state is managed here so chat and graph panels can observe
// each other without direct coupling or shared globals.
const AppStore = (() => {
  const _state = {
    sessionId: null,  // Active chat session ID
    selectedNode: null,  // Currently selected graph node (Graph → Chat bridge)
    commitIndex: 0,     // Time Machine commit index (Chat → Graph bridge)
  };
  const _subs = {};

  function get(key) { return _state[key]; }

  function set(key, value) {
    const prev = _state[key];
    if (prev === value) return;
    _state[key] = value;
    (_subs[key] || []).forEach(fn => fn(value, prev));
  }

  function subscribe(key, fn) {
    if (!_subs[key]) _subs[key] = [];
    _subs[key].push(fn);
    return () => { _subs[key] = _subs[key].filter(s => s !== fn); };
  }

  return { get, set, subscribe };
})();

// ── Internal single-panel state (no cross-panel observation needed) ───────
let isGenerating = false;
let activeSSE = null;

let network = null;
let allNodes = null;
let allEdges = null;
let rawNodesData = [];
let rawEdgesData = [];
let timelineCommits = [];
const GROUP_STYLE = {
  commit: { bg: '#2583FF', border: '#60A5FA', size: 18, shape: 'dot' },
  function: { bg: '#22D3EE', border: '#67E8F9', size: 13, shape: 'dot' },
  file: { bg: '#38BDF8', border: '#93C5FD', size: 14, shape: 'diamond' },
  developer: { bg: '#F59E0B', border: '#FCD34D', size: 20, shape: 'star' },
};
const EDGE_COLOR = {
  PRECEDES: '#2583FF',
  MODIFIED: '#22D3EE',
  CONTAINS: '#38BDF8',
  AUTHORED: '#F59E0B',
};
function styleOf(group) {
  return GROUP_STYLE[group] || { bg: '#64748B', border: '#94A3B8', size: 12, shape: 'dot' };
}
let isDimmed = false;

function paintGraph(nodes, edges) {
  rawNodesData = nodes.map(n => {
    const s = styleOf(n.group);
    return Object.assign({}, n, {
      shape: s.shape,
      size: s.size,
      color: {
        background: s.bg,
        border: s.border,
        highlight: { background: s.border, border: '#FFFFFF' },
        hover: { background: s.border, border: '#FFFFFF' },
      },
      font: { color: '#F1F5F9', size: 11 },
    });
  });
  rawEdgesData = edges.map(e => ({
    ...e,
    arrows: { to: { enabled: true, scaleFactor: 0.6 } },
    dashes: e.group === 'PRECEDES' ? [5, 4] : false,
    width: e.group === 'PRECEDES' ? 2 : 1.2,
    color: { color: EDGE_COLOR[e.group] || '#64748B', opacity: e.group === 'PRECEDES' ? 0.85 : 0.65 },
  }));
}
let isPlaying = false;
let playTimer = null;
// ── View Switcher Logic (Phase 1 & Phase 4 Split Mode) ────────────────
let currentView = 'chat'; // 'chat' | 'split' | 'graph'
let splitPercentage = 50; // default 50% split in dual mode

function switchView(viewName) {
  if (viewName !== 'chat' && viewName !== 'split' && viewName !== 'graph') return;
  currentView = viewName;

  const viewChat = document.getElementById('view-chat');
  const viewGraph = document.getElementById('view-graph');
  const splitGutter = document.getElementById('split-gutter');
  const btnChat = document.getElementById('tab-btn-chat');
  const btnSplit = document.getElementById('tab-btn-split');
  const btnGraph = document.getElementById('tab-btn-graph');

  // Update button active states
  if (btnChat) btnChat.classList.toggle('active', viewName === 'chat');
  if (btnSplit) btnSplit.classList.toggle('active', viewName === 'split');
  if (btnGraph) btnGraph.classList.toggle('active', viewName === 'graph');

  if (viewName === 'chat') {
    viewChat.style.display = 'flex';
    viewChat.style.width = '100%';
    viewChat.style.flex = '1';
    if (splitGutter) splitGutter.style.display = 'none';
    viewGraph.style.display = 'none';
  } else if (viewName === 'graph') {
    viewChat.style.display = 'none';
    if (splitGutter) splitGutter.style.display = 'none';
    viewGraph.style.display = 'flex';
    viewGraph.style.width = '100%';
    viewGraph.style.flex = '1';

    setTimeout(() => {
      if (network) {
        network.redraw();
        network.fit({ animation: { duration: 300, easingFunction: 'easeInOutQuad' } });
      }
    }, 60);
  } else if (viewName === 'split') {
    viewChat.style.display = 'flex';
    viewChat.style.width = splitPercentage + '%';
    viewChat.style.flex = 'none';
    if (splitGutter) splitGutter.style.display = 'block';
    viewGraph.style.display = 'flex';
    viewGraph.style.width = `calc(${100 - splitPercentage}% - 6px)`;
    viewGraph.style.flex = '1';

    setTimeout(() => {
      if (network) {
        network.redraw();
        network.fit({ animation: { duration: 300, easingFunction: 'easeInOutQuad' } });
      }
    }, 60);
  }
}

function initSplitGutter() {
  const gutter = document.getElementById('split-gutter');
  const container = document.getElementById('app-container');
  const viewChat = document.getElementById('view-chat');
  const viewGraph = document.getElementById('view-graph');
  if (!gutter || !container || !viewChat || !viewGraph) return;

  let isDragging = false;

  gutter.addEventListener('mousedown', (e) => {
    if (currentView !== 'split') return;
    isDragging = true;
    gutter.classList.add('dragging');
    document.body.style.userSelect = 'none';
    document.body.style.cursor = 'col-resize';
  });

  window.addEventListener('mousemove', (e) => {
    if (!isDragging || currentView !== 'split') return;
    const rect = container.getBoundingClientRect();
    const offsetX = e.clientX - rect.left;
    const totalW = rect.width;
    let pct = (offsetX / totalW) * 100;
    pct = Math.max(25, Math.min(75, pct));
    splitPercentage = pct;
    viewChat.style.width = pct + '%';
    viewGraph.style.width = `calc(${100 - pct}% - 6px)`;
  });

  window.addEventListener('mouseup', () => {
    if (!isDragging) return;
    isDragging = false;
    gutter.classList.remove('dragging');
    document.body.style.userSelect = '';
    document.body.style.cursor = '';
    if (network) {
      network.redraw();
    }
  });
}

function toggleSidebar() {
  const sidebar = document.getElementById('chat-sidebar');
  if (!sidebar) return;
  sidebar.classList.toggle('collapsed');
  setTimeout(() => {
    if (network && (currentView === 'split' || currentView === 'graph')) {
      network.redraw();
    }
  }, 260);
}

// ================= INITIALIZATION =================
window.addEventListener('DOMContentLoaded', async () => {
  // ── Register cross-panel reactive subscriptions ──────────────────────
  // When selectedNode changes → update the chat context banner reactively
  AppStore.subscribe('selectedNode', (node) => {
    const banner = document.getElementById('active-node-banner');
    if (!node) {
      if (banner) banner.style.display = 'none';
      return;
    }
    const badge = document.getElementById('active-node-badge');
    const label = document.getElementById('active-node-label');
    const promptsContainer = banner ? banner.querySelector('.active-node-prompts') : null;

    const ntype = (node.type || 'node').toLowerCase();
    if (badge) {
      badge.className = 'active-node-badge node-' + ntype;
      badge.textContent = ntype.toUpperCase();
    }
    if (label) {
      label.textContent = node.label || node.id;
      label.title = node.id;
    }

    // Tailored prompt chips for rich bidirectional interaction
    if (promptsContainer) {
      if (ntype === 'function') {
        promptsContainer.innerHTML = `
          <span class="prompt-chip" onclick="askAboutSelected('Why was this modified?')">Why modified?</span>
          <span class="prompt-chip" onclick="askAboutSelected('Who authored this?')">Who authored?</span>
          <span class="prompt-chip" onclick="askAboutSelected('Show causal flow to Head')">Causal flow</span>
        `;
      } else if (ntype === 'commit') {
        promptsContainer.innerHTML = `
          <span class="prompt-chip" onclick="askAboutSelected('Why was this commit made?')">Why made?</span>
          <span class="prompt-chip" onclick="askAboutSelected('What functions did it touch?')">Functions touched</span>
          <span class="prompt-chip" onclick="askAboutSelected('Explain architectural intent')">Intent</span>
        `;
      } else if (ntype === 'file') {
        promptsContainer.innerHTML = `
          <span class="prompt-chip" onclick="askAboutSelected('Why was this file created?')">Why created?</span>
          <span class="prompt-chip" onclick="askAboutSelected('Highest bug density files')">Bug density</span>
          <span class="prompt-chip" onclick="askAboutSelected('Show modification history')">History</span>
        `;
      } else {
        promptsContainer.innerHTML = `
          <span class="prompt-chip" onclick="askAboutSelected('Explain why this node was introduced')">Explain origin</span>
          <span class="prompt-chip" onclick="askAboutSelected('Show connected graph relationships')">Relationships</span>
        `;
      }
    }
    if (banner) banner.style.display = 'flex';

    // Update Sub-header Context Bar dynamically with node type and label
    const typePrefix = ntype.charAt(0).toUpperCase() + ntype.slice(1);
    updateContextBar(`${typePrefix}: ${node.label || node.id}`);
  });

  // When commitIndex changes → keep the Time Machine slider in sync
  AppStore.subscribe('commitIndex', (idx) => {
    const slider = document.getElementById('time-slider');
    if (slider) slider.value = idx;
  });

  initChatTextarea();
  initKeyboardShortcuts();
  initSplitGutter();
  applyWorkspacePrefsOnStartup();
  await loadRepoMetrics();
  await loadHotspots();
  await loadSessions();
  await initGraphData();
});

// ── Global Keyboard Shortcuts (Phase 2 & Phase 4) ────────────────
function initKeyboardShortcuts() {
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeSettingsModal();
    }
    // Skip hotkeys if focused in an input or textarea
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;

    if (e.key === 'g' || e.key === 'G') {
      e.preventDefault();
      if (currentView === 'chat') {
        switchView('split');
      } else if (currentView === 'split') {
        switchView('graph');
      } else {
        switchView('chat');
      }
    } else if ((e.metaKey || e.ctrlKey) && e.key === '1') {
      e.preventDefault();
      switchView('chat');
    } else if ((e.metaKey || e.ctrlKey) && e.key === '2') {
      e.preventDefault();
      switchView('graph');
    } else if ((e.metaKey || e.ctrlKey) && e.key === '3') {
      e.preventDefault();
      switchView('split');
    }
  });
}

// ── Repository Status & Context Index Metrics ────────────────────
async function loadRepoMetrics() {
  try {
    const resp = await fetch('/api/status');
    const data = await resp.json();
    const g = data.graph || {};
    const commits = g.commits || 0;
    const funcs = g.functions || 0;
    const files = g.files || 0;

    const repoName = document.querySelector('.top-repo-name');
    if (repoName && data.repo) repoName.textContent = data.repo;

    const topCommit = document.getElementById('top-commit-count');
    const topFunc = document.getElementById('top-func-count');
    const topFile = document.getElementById('top-file-count');
    const ctxCommit = document.getElementById('context-commits-count');

    if (topCommit) topCommit.textContent = commits;
    if (topFunc) topFunc.textContent = funcs;
    if (topFile) topFile.textContent = files;
    if (ctxCommit) ctxCommit.textContent = commits;
  } catch (err) {
    console.error('Failed to load repo metrics:', err);
  }
}

function updateContextBar(inquiryTarget = 'New chat', branch = 'main') {
  const pill = document.getElementById('context-node-pill');
  if (pill) {
    pill.textContent = inquiryTarget;
  }
}

function openHotspotsModal() {
  switchView('graph');
  setTimeout(() => {
    setPreset('hotspots');
  }, 120);
}

// ================= WORKSPACE SETTINGS =================
const DEFAULT_WORKSPACE_PREFS = {
  defaultView: 'chat',
  autoSplitOnExplore: true,
};

function getWorkspacePrefs() {
  try {
    const raw = localStorage.getItem('codelore_workspace_prefs');
    if (!raw) return { ...DEFAULT_WORKSPACE_PREFS };
    return { ...DEFAULT_WORKSPACE_PREFS, ...JSON.parse(raw) };
  } catch (e) {
    return { ...DEFAULT_WORKSPACE_PREFS };
  }
}

function saveWorkspacePref(key, value) {
  const prefs = getWorkspacePrefs();
  prefs[key] = value;
  try {
    localStorage.setItem('codelore_workspace_prefs', JSON.stringify(prefs));
  } catch (e) {
    console.warn('Could not persist workspace preferences:', e);
  }
  if (key === 'defaultView' && ['chat', 'split', 'graph'].includes(value)) {
    switchView(value);
  }
}

function applyWorkspacePrefsOnStartup() {
  const prefs = getWorkspacePrefs();
  if (prefs.defaultView && ['chat', 'split', 'graph'].includes(prefs.defaultView) && prefs.defaultView !== 'chat') {
    switchView(prefs.defaultView);
  }
}

async function openSettingsModal() {
  const overlay = document.getElementById('settings-modal-overlay');
  if (!overlay) return;

  const prefs = getWorkspacePrefs();
  const viewSelect = document.getElementById('pref-default-view');
  const autoSplitChk = document.getElementById('pref-auto-split');
  if (viewSelect) viewSelect.value = prefs.defaultView || 'chat';
  if (autoSplitChk) autoSplitChk.checked = prefs.autoSplitOnExplore !== false;

  overlay.classList.add('open');

  try {
    const resp = await fetch('/api/status');
    const data = await resp.json();
    const g = data.graph || {};
    const repoEl = document.getElementById('set-repo-path');
    const provEl = document.getElementById('set-provider-model');
    const graphEl = document.getElementById('set-graph-counts');
    const boundsEl = document.getElementById('set-retrieval-bounds');

    if (repoEl) repoEl.textContent = data.repo_path || data.repo || '—';
    if (provEl) provEl.textContent = data.provider ? `${data.provider} (${data.model || 'default'})` : '—';
    if (graphEl) graphEl.textContent = `${g.commits || 0} commits · ${g.functions || 0} functions · ${g.files || 0} files`;
    if (boundsEl) boundsEl.textContent = `Max retries: ${data.max_retries ?? 2} · Max hops: ${data.max_graph_hops ?? 3}`;
  } catch (err) {
    console.warn('Failed to fetch status for settings modal:', err);
  }
}

function closeSettingsModal() {
  const overlay = document.getElementById('settings-modal-overlay');
  if (overlay) overlay.classList.remove('open');
}

function setSplitLayout(percentage) {
  splitPercentage = Math.max(25, Math.min(75, percentage));
  switchView('split');
}

// ================= CHAT INPUT LOGIC =================
function initChatTextarea() {
  const ta = document.getElementById('chat-textarea');
  if (!ta) return;
  ta.addEventListener('input', () => {
    ta.style.height = 'auto';
    ta.style.height = Math.min(ta.scrollHeight, 140) + 'px';
  });
  ta.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendUserMessage();
    }
  });
}

// ================= SESSIONS MANAGEMENT (PHASE 2 SIDEBAR) =================
function getRelativeTimeString(dateObj) {
  const now = new Date();
  const diffMs = now - dateObj;
  const diffSec = Math.floor(diffMs / 1000);
  const diffMin = Math.floor(diffSec / 60);
  const diffHour = Math.floor(diffMin / 60);
  const diffDay = Math.floor(diffHour / 24);

  if (diffDay >= 7) return Math.floor(diffDay / 7) + 'w';
  if (diffDay >= 1) return diffDay + 'd';
  if (diffHour >= 1) return diffHour + 'h';
  if (diffMin >= 1) return diffMin + 'm';
  return 'just now';
}

let savedSessions = [];

async function loadSessions() {
  try {
    const resp = await fetch('/api/chat/sessions');
    savedSessions = await resp.json();
  } catch (err) {
    console.error('Failed to load sessions:', err);
    savedSessions = [];
  }
  renderSessionsSidebar(savedSessions);
  startNewSession();
}

function renderSessionsSidebar(sessions) {
  const sidebar = document.getElementById('sidebar-inquiries-list');
  if (!sidebar) return;

  const allItems = [...(sessions || [])];
  const now = new Date();
  const todayItems = [];
  const yesterdayItems = [];
  const prevItems = [];

  allItems.forEach(item => {
    const d = new Date(item.updated_at || item.created_at || now);
    const diffDays = (now - d) / (1000 * 60 * 60 * 24);
    if (diffDays < 1) {
      todayItems.push({ ...item, dateObj: d });
    } else if (diffDays < 2) {
      yesterdayItems.push({ ...item, dateObj: d });
    } else {
      prevItems.push({ ...item, dateObj: d });
    }
  });

  if (!allItems.length) {
    sidebar.innerHTML = '<div class="sidebar-empty">No previous inquiries. This chat starts fresh.</div>';
    return;
  }

  const activeId = AppStore.get('sessionId');

  const renderGroup = (header, items) => {
    if (!items || items.length === 0) return '';
    return `
      <div class="inquiry-group-header">${header}</div>
      ${items.map(s => {
      const isActive = s.session_id === activeId;
      const rel = getRelativeTimeString(s.dateObj);
      return `
          <div class="inquiry-item ${isActive ? 'active' : ''}" onclick="switchSession('${s.session_id}')">
            <span class="inquiry-item-title" title="${escapeHtml(s.title || '')}">${escapeHtml(s.title || 'Untitled Inquiry')}</span>
            <div class="inquiry-item-meta">
              ${isActive ? '<span class="active-coral-dot"></span>' : ''}
              <span class="inquiry-item-time">${rel}</span>
            </div>
          </div>
        `;
    }).join('')}
    `;
  };

  sidebar.innerHTML = `
    ${renderGroup('Today', todayItems)}
    ${renderGroup('Yesterday', yesterdayItems)}
    ${renderGroup('Previous 7 Days', prevItems)}
  `;
}

async function switchSession(sessionId) {
  clearSelectedNodeContext();
  AppStore.set('sessionId', sessionId);
  try {
    const resp = await fetch(`/api/chat/sessions/${sessionId}`);
    if (!resp.ok) {
      updateContextBar('Inquiry');
      showWelcome();
      return;
    }
    const session = await resp.json();
    updateContextBar(session.title ? `Inquiry: ${session.title}` : 'Inquiry');
    renderSessionMessages(session.messages || []);
  } catch (err) {
    console.error('Error switching session:', err);
  }
  renderSessionsSidebar(savedSessions);
}

function showWelcome() {
  const container = document.getElementById('messages-container');
  if (!container) return;
  container.innerHTML = `
    <div class="welcome-card" id="welcome-card">
      <div class="welcome-title">Ask about this repository</div>
      <div class="suggested-chips" id="suggested-chips-container"></div>
    </div>
  `;
  loadHotspots();
}

function startNewSession() {
  clearSelectedNodeContext();
  AppStore.set('sessionId', null);
  const ta = document.getElementById('chat-textarea');
  if (ta) {
    ta.value = '';
    ta.style.height = 'auto';
  }
  updateContextBar('New chat', 'main');
  showWelcome();
  renderSessionsSidebar(savedSessions);
}

async function loadHotspots() {
  try {
    const resp = await fetch('/api/hotspots');
    const hotspots = await resp.json();
    const container = document.getElementById('suggested-chips-container');
    if (!container) return;
    container.innerHTML = hotspots.slice(0, 4).map(h => `
      <div class="suggested-chip" onclick="askPreset('${escapeHtml(h.suggested_question)}')">
        ${escapeHtml(h.suggested_question)}
      </div>
    `).join('');
  } catch (e) {
    console.warn('Hotspots endpoint note:', e);
  }
}

function renderSessionMessages(messages) {
  const container = document.getElementById('messages-container');
  container.innerHTML = '';
  if (!messages || messages.length === 0) {
    showWelcome();
    return;
  }
  messages.forEach(m => appendMessageBubble(m));
  scrollChatToBottom();
}

// ================= MESSAGING & STREAMING =================
function askPreset(question) {
  document.getElementById('chat-textarea').value = question;
  sendUserMessage();
}

function askAboutSelected(questionTemplate) {
  const node = AppStore.get('selectedNode');
  if (!node) return;
  if (currentView === 'graph') {
    const targetView = (window.innerWidth >= 960) ? 'split' : 'chat';
    switchView(targetView);
  }
  const q = `${questionTemplate} for ${node.type} '${node.label || node.id}'`;
  document.getElementById('chat-textarea').value = q;
  sendUserMessage();
}

async function sendUserMessage() {
  if (isGenerating) return;
  const ta = document.getElementById('chat-textarea');
  const text = ta.value.trim();
  if (!text) return;

  ta.value = '';
  ta.style.height = 'auto';

  // Hide welcome hero if present
  const welcome = document.getElementById('welcome-card');
  if (welcome) welcome.remove();

  // Render User Message
  const userMsgObj = {
    role: 'user',
    content: text,
    selected_node: AppStore.get('selectedNode'),
    timestamp: formatMessageTime(),
  };
  appendMessageBubble(userMsgObj);

  // Create streaming Assistant Bubble placeholder
  const asstBubbleId = 'asst_' + Date.now();
  const asstMsgContainer = createAssistantPlaceholder(asstBubbleId);
  scrollChatToBottom();

  isGenerating = true;
  document.getElementById('btn-send').disabled = true;

  // Start SSE Streaming POST
  try {
    const payload = {
      message: text,
      session_id: AppStore.get('sessionId'),
      selected_node: AppStore.get('selectedNode'),
    };

    const response = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });

    if (!response.ok) {
      throw new Error(`HTTP Error ${response.status}: ${response.statusText}`);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let accumulatedText = '';
    let citations = [];
    let graphActions = [];
    let isGrounded = true;
    let isFallback = false;
    let evidenceList = [];

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n\n');
      buffer = lines.pop(); // keep partial

      for (const line of lines) {
        const trimmed = line.trim();
        if (!trimmed.startsWith('data: ')) continue;
        const jsonStr = trimmed.substring(6).trim();
        if (!jsonStr) continue;

        try {
          const event = JSON.parse(jsonStr);
          if (event.type === 'init') {
            AppStore.set('sessionId', event.session_id);
            document.getElementById('active-session-title').textContent = event.session_title || 'Conversation';
          } else if (event.type === 'status') {
            updateAssistantStatus(asstBubbleId, event.message);
          } else if (event.type === 'token') {
            accumulatedText += event.content;
            updateAssistantText(asstBubbleId, accumulatedText);
          } else if (event.type === 'done') {
            citations = event.citations || [];
            graphActions = event.graph_actions || [];
            isGrounded = event.is_grounded;
            isFallback = event.is_fallback;
            evidenceList = event.evidence_items || [];
          }
        } catch (err) {
          console.error('Error parsing SSE event:', err);
        }
      }
    }

    // Finalize assistant bubble
    finalizeAssistantBubble(asstBubbleId, accumulatedText, citations, graphActions, isGrounded, isFallback, evidenceList);

    // Execute Bidirectional Graph Actions!
    if (graphActions && graphActions.length > 0) {
      executeGraphActions(graphActions);
    }
    try {
      const resp = await fetch('/api/chat/sessions');
      savedSessions = await resp.json();
      renderSessionsSidebar(savedSessions);
    } catch (err) {
      console.error('Failed to refresh sessions:', err);
    }

  } catch (err) {
    console.error('Chat error:', err);
    updateAssistantStatus(asstBubbleId, `Error: ${err.message}`, true);
  } finally {
    isGenerating = false;
    document.getElementById('btn-send').disabled = false;
    scrollChatToBottom();
  }
}

function createAssistantPlaceholder(bubbleId) {
  const container = document.getElementById('messages-container');
  const row = document.createElement('div');
  row.className = 'msg-row msg-assistant';
  row.id = bubbleId;
  row.innerHTML = `
    <div class="msg-asst-container">
      <div class="msg-asst-avatar" title="CodeLore">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="12" cy="12" r="3"></circle>
          <path d="M12 3v6m0 6v6M3 12h6m6 0h6"></path>
        </svg>
      </div>
      <div class="msg-asst-body" id="${bubbleId}_body">
        <div class="msg-bubble" id="${bubbleId}_bubble">
          <div class="msg-meta-header">
            <span class="bot-badge">
              <span class="stat-dot functions"></span> Answer
            </span>
            <span class="grounding-tag verified" id="${bubbleId}_grounding" style="display:none;">Verified</span>
          </div>
          <div class="streaming-status" id="${bubbleId}_status">
            <span>Analyzing repository institutional memory...</span>
          </div>
          <div class="msg-content" id="${bubbleId}_content"></div>
          <div class="citations-ribbon" id="${bubbleId}_citations" style="display:none;"></div>
          <div class="evidence-disclosure" id="${bubbleId}_evidence" style="display:none;"></div>
          <div class="msg-actions" id="${bubbleId}_actions" style="display:none;">
            <button class="btn-msg-action" onclick="copyMessageText('${bubbleId}_content', this)">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg> Copy
            </button>
          </div>
        </div>
      </div>
    </div>
  `;
  container.appendChild(row);
  return row;
}

function updateAssistantStatus(bubbleId, text, isError = false) {
  const statusEl = document.getElementById(`${bubbleId}_status`);
  if (!statusEl) return;
  statusEl.textContent = text;
  if (isError) {
    statusEl.style.color = 'var(--critical)';
    statusEl.style.borderColor = 'var(--critical)';
  }
}

function updateAssistantText(bubbleId, rawText) {
  const contentEl = document.getElementById(`${bubbleId}_content`);
  const statusEl = document.getElementById(`${bubbleId}_status`);
  if (statusEl) statusEl.style.display = 'none';

  if (contentEl) {
    contentEl.innerHTML = marked.parse(rawText) + '<span class="typing-cursor"></span>';
  }
  scrollChatToBottom();
}

function finalizeAssistantBubble(bubbleId, fullText, citations, graphActions, isGrounded, isFallback, evidenceList) {
  const bodyEl = document.getElementById(`${bubbleId}_body`);
  const statusEl = document.getElementById(`${bubbleId}_status`);
  if (statusEl) statusEl.style.display = 'none';

  if (evidenceList && evidenceList.length > 0) {
    const primaryEv = evidenceList[0];
    const cardHtml = buildLoreCardHTML({
      bubbleId,
      commitHash: primaryEv.commit_hash || (citations && citations[0]) || '',
      author: primaryEv.author || '',
      date: primaryEv.date || '',
      message: primaryEv.message || '',
      whyRequired: fullText || '',
      functions: primaryEv.functions_modified || [],
      files: primaryEv.files_changed || [],
      diffSnippet: primaryEv.diff_snippet || '',
      citations: citations || [],
      isFallback: isFallback,
    });
    if (bodyEl) {
      bodyEl.innerHTML = cardHtml;
    }
  } else {
    const contentEl = document.getElementById(`${bubbleId}_content`);
    const groundingEl = document.getElementById(`${bubbleId}_grounding`);
    const citationsEl = document.getElementById(`${bubbleId}_citations`);
    const actionsEl = document.getElementById(`${bubbleId}_actions`);

    if (contentEl) {
      contentEl.innerHTML = marked.parse(fullText);
    }

    if (groundingEl) {
      groundingEl.style.display = 'inline-block';
      if (isFallback) {
        groundingEl.className = 'grounding-tag fallback';
        groundingEl.textContent = 'Honest Fallback';
      } else {
        groundingEl.className = 'grounding-tag verified';
        groundingEl.textContent = 'Grounded: Verified';
      }
    }

    if (citationsEl && citations && citations.length > 0) {
      citationsEl.style.display = 'flex';
      citationsEl.innerHTML = `
        <span class="citation-label">Verified Citations:</span>
        ${citations.map(c => `
          <span class="citation-pill" onclick="onCitationClick('${escapeHtml(c)}')">
            #${escapeHtml(c.substring(0, 8))} &rarr;
          </span>
        `).join('')}
      `;
    }

    if (actionsEl) actionsEl.style.display = 'flex';
  }
  scrollChatToBottom();
}

function toggleEvidenceDrawer(id) {
  const el = document.getElementById(id);
  if (!el) return;
  el.style.display = (el.style.display === 'flex') ? 'none' : 'flex';
}

function formatMessageTime(timestamp) {
  if (!timestamp) {
    const d = new Date();
    const hh = String(d.getHours()).padStart(2, '0');
    const mm = String(d.getMinutes()).padStart(2, '0');
    const ss = String(d.getSeconds()).padStart(2, '0');
    return `Today ${hh}:${mm}:${ss}`;
  }
  if (typeof timestamp === 'string' && timestamp.startsWith('Today')) {
    return timestamp;
  }
  try {
    const d = new Date(timestamp);
    if (isNaN(d.getTime())) return timestamp;
    const now = new Date();
    const isToday = d.toDateString() === now.toDateString();
    const hh = String(d.getHours()).padStart(2, '0');
    const mm = String(d.getMinutes()).padStart(2, '0');
    const ss = String(d.getSeconds()).padStart(2, '0');
    return isToday ? `Today ${hh}:${mm}:${ss}` : `${d.toISOString().substring(0, 10)} ${hh}:${mm}`;
  } catch (e) {
    return timestamp;
  }
}

function extractTopicTag(message, files) {
  if (!message && (!files || files.length === 0)) return '';
  const text = (message || '').toLowerCase();
  if (text.includes('auth') || text.includes('session') || text.includes('webhook') || text.includes('race')) return 'auth-flow-fix';
  if (text.includes('schema') || text.includes('migration') || text.includes('prisma')) return 'schema-migration';
  if (text.includes('cascade') || text.includes('delete')) return 'cascade-flow';
  if (text.includes('api') || text.includes('route')) return 'api-routing';
  if (text.includes('perf') || text.includes('speed')) return 'perf-optimization';

  const m = (message || '').match(/^[a-z]+(?:\(([^)]+)\))?:/i);
  if (m && m[1]) return m[1].toLowerCase().replace(/\s+/g, '-');
  if (files && files.length > 0) {
    const fParts = files[0].split('/');
    return fParts[fParts.length - 1].replace(/\.[^/.]+$/, '');
  }
  return '';
}

function renderDiffBlock(diffSnippet, primaryFile) {
  let fileTitle = primaryFile || '';
  let tagText = '+ Idempotency Lock';

  let rawLines = [];
  if (diffSnippet && diffSnippet.trim()) {
    const lines = diffSnippet.split('\n');
    for (const l of lines) {
      if (l.startsWith('diff --git')) {
        const parts = l.split(' ');
        if (parts.length > 2) fileTitle = parts[2].replace(/^b\//, '').replace(/^a\//, '');
      } else if (l.startsWith('---') || l.startsWith('+++') || l.startsWith('index ')) {
        continue;
      } else if (l.trim()) {
        rawLines.push(l);
      }
    }
  }

  if (rawLines.length === 0) return '';
  const addLine = rawLines.find(l => l.startsWith('+'));
  if (addLine) {
    const match = addLine.match(/\b([A-Za-z0-9_]+)\b/g);
    if (match && match.length > 1) {
      tagText = '+ ' + match[1];
    }
  }

  const formattedLines = rawLines.slice(0, 16).map(line => {
    if (line.startsWith('-')) {
      return `<span class="diff-line del">${escapeHtml(line)}</span>`;
    } else if (line.startsWith('+')) {
      return `<span class="diff-line add">${escapeHtml(line)}</span>`;
    } else if (line.startsWith('@@')) {
      return `<span class="diff-line hunk">${escapeHtml(line)}</span>`;
    } else {
      return `<span class="diff-line ctx">${escapeHtml(line)}</span>`;
    }
  }).join('');

  return `
    <div class="lore-diff-card">
      <div class="lore-diff-header">
        <span class="lore-diff-file">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg>
          ${escapeHtml(fileTitle)} &middot; Diff
        </span>
        <span class="lore-diff-tag">${escapeHtml(tagText)}</span>
      </div>
      <pre class="lore-diff-code"><code>${formattedLines}</code></pre>
    </div>
  `;
}

function buildLoreCardHTML({
  bubbleId,
  commitHash = '',
  author = '',
  date = '',
  message = '',
  whyRequired = '',
  functions = [],
  files = [],
  diffSnippet = '',
  citations = [],
  isFallback = false,
}) {
  const shortHash = (commitHash || '').substring(0, 7);
  const topicTag = extractTopicTag(message, files);
  const dateStr = date ? date.substring(0, 10) : '';

  let headlineText = (message || '').trim();
  headlineText = headlineText.replace(/^(feat|fix|refactor|perf|chore)(\(.*?\))?:\s*/i, '');
  if (headlineText && !headlineText.toLowerCase().startsWith('to ')) {
    headlineText = 'to ' + headlineText;
  }
  if (headlineText === 'to ') headlineText = '';

  let cleanWhy = (whyRequired || '').trim();
  let whyHtml = cleanWhy ? marked.parse(cleanWhy) : '';

  let funcsList = Array.isArray(functions) ? functions : [];
  let filesList = Array.isArray(files) ? files : [];

  const funcChips = funcsList.slice(0, 4).map((f, idx) => {
    const fnDisplay = f.endsWith('()') ? f : `${f}()`;
    const isMutex = f.toLowerCase().includes('mutex') || f.toLowerCase().includes('lock');
    const badgeType = isMutex ? 'MUTEX ADD' : 'MODIFIED';
    const badgeClass = isMutex ? 'badge-add' : 'badge-mod';
    return `
      <div class="lore-entity-chip" onclick="exploreEntityInGraph('function:${escapeHtml(f)}', event)" title="Click to view in Knowledge Graph">
        <div class="lore-entity-left">
          <span class="entity-dot function"></span>
          <span class="lore-entity-name">${escapeHtml(fnDisplay)}</span>
        </div>
        <span class="lore-entity-badge ${badgeClass}">${badgeType}</span>
      </div>
    `;
  });

  const fileChips = filesList.slice(0, 4).map((fl) => {
    return `
      <div class="lore-entity-chip" onclick="exploreEntityInGraph('file:${escapeHtml(fl)}', event)" title="Click to view in Knowledge Graph">
        <div class="lore-entity-left">
          <span class="entity-dot file"></span>
          <span class="lore-entity-name">${escapeHtml(fl)}</span>
        </div>
      </div>
    `;
  });

  const allChips = [...funcChips, ...fileChips];
  const totalCount = funcsList.length + filesList.length + 1;

  const primaryFile = filesList[0] || '';
  const diffHtml = diffSnippet && String(diffSnippet).trim() ? renderDiffBlock(diffSnippet, primaryFile) : '';

  const citCount = citations && citations.length > 0 ? citations.length : 0;

  return `
    <div class="lore-card" id="${bubbleId}_card">
      <div class="lore-card-top">
        <div class="lore-badges-left">
          <span class="badge-lore-verified">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"></polyline></svg>
            Citations
          </span>
          ${topicTag ? `<span class="badge-lore-tag">${escapeHtml(topicTag)}</span>` : ''}
          ${dateStr ? `<span class="badge-lore-date">${escapeHtml(dateStr)}</span>` : ''}
        </div>
        <button class="btn-msg-action" onclick="copyCardContent('${bubbleId}_card', this)">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg> Copy
        </button>
      </div>

      <div class="lore-headline">
        ${shortHash ? `Commit <span class="lore-commit-pill" onclick="exploreNodesInGraph('${escapeHtml(commitHash)}')">${escapeHtml(shortHash)}</span>` : ''}
        ${author ? ` was authored by ${escapeHtml(author)}` : ''}
        ${escapeHtml(headlineText)}
      </div>

      ${whyHtml ? `<div class="lore-why-box"><div class="lore-why-title">Why it was required:</div><div class="lore-why-content">${whyHtml}</div></div>` : ''}

      ${allChips.length ? `<div class="lore-entities-section"><div class="lore-entities-title">Affected functions and files (${totalCount})</div><div class="lore-entities-grid">${allChips.join('')}</div></div>` : ''}

      ${diffHtml}

      <div class="lore-card-footer">
        <button class="btn-explore-graph" onclick="exploreNodesInGraph('${escapeHtml(commitHash)}')">
          Explore ${totalCount} connected nodes in Graph &rarr;
        </button>
        ${citCount ? `<span class="lore-citations-count">${citCount} citations</span>` : ''}
      </div>
    </div>
  `;
}

function copyCardContent(cardId, btn) {
  const card = document.getElementById(cardId);
  if (!card) return;
  const headline = card.querySelector('.lore-headline')?.innerText || '';
  const why = card.querySelector('.lore-why-content')?.innerText || '';
  const diff = card.querySelector('.lore-diff-code')?.innerText || '';
  const full = `${headline}\n\nWhy it was required:\n${why}\n\nDiff:\n${diff}`;
  navigator.clipboard.writeText(full).then(() => {
    const original = btn.innerHTML;
    btn.innerHTML = '&#x2713; Copied!';
    setTimeout(() => { btn.innerHTML = original; }, 1800);
  });
}

function exploreNodesInGraph(commitHash) {
  if (!commitHash) return;
  const prefs = getWorkspacePrefs();
  const targetView = (prefs.autoSplitOnExplore && window.innerWidth >= 960) ? 'split' : 'graph';
  switchView(targetView);

  // Allow layout transition to finish so network canvas has real dimensions
  setTimeout(() => {
    if (network) {
      network.redraw();
    }
    let targetId = commitHash;
    if (!targetId.startsWith('commit:')) {
      targetId = 'commit:' + targetId.toLowerCase();
    }

    let foundNode = allNodes ? allNodes.get(targetId) : null;
    if (!foundNode && allNodes) {
      const match = allNodes.get({
        filter: n => (n.id && n.id.toLowerCase().includes(commitHash.toLowerCase())) ||
          (n.data && n.data.hash && n.data.hash.toLowerCase().startsWith(commitHash.toLowerCase()))
      });
      if (match && match.length > 0) {
        foundNode = match[0];
        targetId = foundNode.id;
      }
    }

    navigateToCommitHash(commitHash);

    if (foundNode || (allNodes && allNodes.get(targetId))) {
      focusAndHighlightNode(targetId);
      setSelectedNodeContext(targetId);
    }
  }, 240);
}

function exploreEntityInGraph(entityId, event) {
  if (event) event.stopPropagation();
  if (!entityId) return;
  const prefs = getWorkspacePrefs();
  const targetView = (prefs.autoSplitOnExplore && window.innerWidth >= 960) ? 'split' : 'graph';
  switchView(targetView);

  setTimeout(() => {
    if (network) {
      network.redraw();
    }
    if (!allNodes) return;
    let targetNode = allNodes.get(entityId);
    if (!targetNode) {
      const clean = entityId.replace(/^(function:|file:)/, '').replace(/\(\)$/, '');
      const match = allNodes.get({
        filter: n => n.id.includes(clean) || (n.label && n.label.includes(clean))
      });
      if (match && match.length > 0) {
        targetNode = match[0];
      }
    }
    if (targetNode) {
      focusAndHighlightNode(targetNode.id);
      setSelectedNodeContext(targetNode.id);
    }
  }, 240);
}

function appendMessageBubble(msg) {
  const container = document.getElementById('messages-container');
  const row = document.createElement('div');

  if (msg.role === 'user') {
    row.className = 'msg-row msg-user';
    let nodeTag = '';
    if (msg.selected_node) {
      nodeTag = `<div style="font-size:10px; color:var(--accent-secondary); margin-bottom:4px; font-family:var(--font-mono);">[Context: ${escapeHtml(msg.selected_node.label || msg.selected_node.id)}]</div>`;
    }
    const timeStr = formatMessageTime(msg.timestamp);
    row.innerHTML = `
      <div class="msg-user-container">
        <div class="msg-user-content-group">
          <div class="msg-bubble">
            ${nodeTag}
            <div>${escapeHtml(msg.content)}</div>
          </div>
          <div class="msg-time-sub">${escapeHtml(timeStr)}</div>
        </div>
        <div class="msg-user-avatar">U</div>
      </div>
    `;
  } else {
    const bubbleId = 'hist_' + (msg.id || Math.random().toString(36).substring(2, 7));
    row.className = 'msg-row msg-assistant';
    row.id = bubbleId;

    const evidence = msg.evidence || [];
    const citations = msg.citations || [];

    let innerContent = '';
    if (evidence && evidence.length > 0) {
      const primaryEv = evidence[0];
      innerContent = buildLoreCardHTML({
        bubbleId,
        commitHash: primaryEv.commit_hash || (citations[0] || ''),
        author: primaryEv.author || '',
        date: primaryEv.date || '',
        message: primaryEv.message || '',
        whyRequired: msg.content || '',
        functions: primaryEv.functions_modified || [],
        files: primaryEv.files_changed || [],
        diffSnippet: primaryEv.diff_snippet || '',
        citations: citations,
        isFallback: Boolean(msg.is_fallback),
      });
    } else {
      const isFallback = Boolean(msg.is_fallback);
      innerContent = `
        <div class="msg-bubble" id="${bubbleId}_bubble">
          <div class="msg-meta-header">
            <span class="bot-badge">
              <span class="stat-dot functions"></span> Answer
            </span>
            <span class="grounding-tag ${isFallback ? 'fallback' : 'verified'}">
              ${isFallback ? 'Honest Fallback' : 'Grounded: Verified'}
            </span>
          </div>
          <div class="msg-content" id="${bubbleId}_content">${marked.parse(msg.content || '')}</div>
          ${citations.length > 0 ? `
            <div class="citations-ribbon">
              <span class="citation-label">Verified Citations:</span>
              ${citations.map(c => `<span class="citation-pill" onclick="onCitationClick('${escapeHtml(c)}')">#${escapeHtml(c.substring(0, 8))} &rarr;</span>`).join('')}
            </div>
          ` : ''}
          <div class="msg-actions">
            <button class="btn-msg-action" onclick="copyMessageText('${bubbleId}_content', this)">
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg> Copy
            </button>
          </div>
        </div>
      `;
    }

    row.innerHTML = `
      <div class="msg-asst-container">
        <div class="msg-asst-avatar" title="CodeLore">
          <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <circle cx="12" cy="12" r="3"></circle>
            <path d="M12 3v6m0 6v6M3 12h6m6 0h6"></path>
          </svg>
        </div>
        <div class="msg-asst-body" id="${bubbleId}_body">
          ${innerContent}
        </div>
      </div>
    `;
  }
  container.appendChild(row);
}

function scrollChatToBottom() {
  const container = document.getElementById('messages-container');
  container.scrollTop = container.scrollHeight;
}

function copyMessageText(contentId, btn) {
  const el = document.getElementById(contentId);
  if (!el) return;
  navigator.clipboard.writeText(el.innerText).then(() => {
    const original = btn.innerHTML;
    btn.innerHTML = '&#x2713; Copied!';
    setTimeout(() => { btn.innerHTML = original; }, 1800);
  });
}

// ================= BIDIRECTIONAL GRAPH & AI INTEGRATION =================
// A. AI to Graph: Execute actions returned by the RAG service
function executeGraphActions(actions) {
  if (!actions || actions.length === 0) return;

  actions.forEach(act => {
    if (act.action === 'focus_node' && act.node_id) {
      focusAndHighlightNode(act.node_id);
    } else if (act.action === 'navigate_commit' && act.commit_hash) {
      navigateToCommitHash(act.commit_hash);
    } else if (act.action === 'highlight_relationships' && act.node_id) {
      selectAndDim(act.node_id);
    }
  });
}

function onCitationClick(commitHash) {
  const commitNodeId = 'commit:' + commitHash.toLowerCase();
  focusAndHighlightNode(commitNodeId);
  navigateToCommitHash(commitHash);
}

function focusAndHighlightNode(nodeId) {
  if (!network || !allNodes) return;
  const node = allNodes.get(nodeId);
  if (!node) return;

  selectAndDim(nodeId);
  showInspector(nodeId);

  // Gather target node plus its direct connected neighbors for optimal context framing
  const connected = network.getConnectedNodes(nodeId);
  const nodesToFit = [nodeId, ...(connected || []).slice(0, 10)];

  network.fit({
    nodes: nodesToFit,
    animation: { duration: 450, easingFunction: 'easeInOutQuad' }
  });
}

function navigateToCommitHash(chash) {
  const idx = timelineCommits.findIndex(c => c.hash.toLowerCase().startsWith(chash.toLowerCase()));
  if (idx !== -1) {
    setCommitIndex(idx, false);
  }
}

// B. Graph → AI: Selected node pinned as context in chat.
// AppStore.set triggers the 'selectedNode' subscription registered in
// DOMContentLoaded, which updates the banner DOM reactively.
function setSelectedNodeContext(nodeId) {
  if (!allNodes) return;
  const node = allNodes.get(nodeId);
  if (!node) return;
  AppStore.set('selectedNode', {
    id: nodeId,
    type: node.group,
    label: node.label,
    data: node.data || {},
  });
}

function clearSelectedNodeContext() {
  AppStore.set('selectedNode', null); // subscription handles banner hide
  resetDimming();
  closeInspector();
}

// ================= VIS.JS KNOWLEDGE GRAPH ENGINE =================
async function initGraphData() {
  try {
    const resp = await fetch('/api/graph');
    const data = await resp.json();

    paintGraph(data.nodes || [], data.edges || []);
    timelineCommits = data.timeline_commits || [];

    // Update stats
    const counts = data.counts || {};
    document.getElementById('stat-commits').textContent = counts.commits || 0;
    document.getElementById('stat-functions').textContent = counts.functions || 0;
    document.getElementById('stat-files').textContent = counts.files || 0;
    document.getElementById('stat-devs').textContent = counts.devs || 0;

    // Update Top Navigation Bar Stats
    const topCommits = document.getElementById('top-commit-count');
    const topFiles = document.getElementById('top-file-count');
    if (topCommits) topCommits.textContent = counts.commits || 0;
    if (topFiles) topFiles.textContent = counts.files || 0;

    // Init Vis.js DataSets
    allNodes = new vis.DataSet(rawNodesData);
    allEdges = new vis.DataSet(rawEdgesData);

    const container = document.getElementById('network-canvas');
    const options = {
      physics: {
        enabled: true,
        barnesHut: {
          gravitationalConstant: -18000,
          centralGravity: 0.22,
          springLength: 140,
          springConstant: 0.04,
          damping: 0.09,
          avoidOverlap: 0.4
        },
        stabilization: {
          iterations: 120,
          updateInterval: 25,
        }
      },
      interaction: {
        hover: true,
        hoverConnectedEdges: true,
        tooltipDelay: 80,
        hideEdgesOnDrag: false,
        zoomView: true,
        navigationButtons: false,
        zoomSpeed: 0.4,
      }
    };

    network = new vis.Network(container, { nodes: allNodes, edges: allEdges }, options);

    network.once('stabilizationIterationsDone', () => {
      network.setOptions({ physics: { enabled: false } });
      renderMinimap();
    });

    // Hover feedback and cursor handling
    network.on('hoverNode', (params) => {
      container.style.cursor = 'pointer';
      if (!isDimmed) {
        const nid = params.node;
        const node = allNodes.get(nid);
        if (node) {
          allNodes.update({
            id: nid,
            font: { color: '#FFFFFF', size: 13 },
            borderWidth: 3
          });
        }
      }
    });

    network.on('blurNode', (params) => {
      container.style.cursor = 'default';
      if (!isDimmed) {
        const nid = params.node;
        const node = allNodes.get(nid);
        if (node) {
          allNodes.update({
            id: nid,
            font: { color: '#F1F5F9', size: 11 },
            borderWidth: 2
          });
        }
      }
    });

    // Network Click Events: Focus node cleanly without erratic zoom
    network.on('click', (params) => {
      if (params.nodes && params.nodes.length > 0) {
        const nid = params.nodes[0];
        selectAndDim(nid);
        setSelectedNodeContext(nid);
        showInspector(nid);
      } else {
        // Clicked background: reset dimming and inspector without changing camera zoom
        resetDimming();
        closeInspector();
      }
    });

    network.on('afterDrawing', () => {
      renderMinimap();
    });

    // Timeline Slider Setup
    const slider = document.getElementById('time-slider');
    const initIdx = Math.max(0, timelineCommits.length - 1);
    slider.max = initIdx;
    slider.value = initIdx;
    AppStore.set('commitIndex', initIdx);
    updateHud(timelineCommits[initIdx]);

    // Search Autocomplete Setup
    initSearchAutocomplete();

  } catch (err) {
    console.error('Failed to init graph visualization:', err);
  }
}

// ================= SELECTION & ISOLATION =================
function selectAndDim(nodeId) {
  isDimmed = true;
  const connectedNodeIds = new Set(network.getConnectedNodes(nodeId));
  connectedNodeIds.add(nodeId);
  const connectedEdgeIds = new Set(network.getConnectedEdges(nodeId));

  const updateNodes = rawNodesData.map(n => {
    if (connectedNodeIds.has(n.id)) {
      const isCenter = (n.id === nodeId);
      return {
        id: n.id,
        hidden: false,
        color: {
          background: styleOf(n.group).bg,
          border: isCenter ? '#FFFFFF' : styleOf(n.group).border,
          highlight: { background: styleOf(n.group).border, border: '#FFFFFF' }
        },
        font: { color: isCenter ? '#FFFFFF' : (n.font ? n.font.color : '#F1F5F9'), size: isCenter ? 13 : 11 },
        borderWidth: isCenter ? 3.5 : 2,
        size: isCenter ? Math.floor(n.size * 1.3) : n.size
      };
    } else {
      // Hide all unconnected dots completely so only the relevant subgraph is visible
      return {
        id: n.id,
        hidden: true
      };
    }
  });
  allNodes.update(updateNodes);

  const updateEdges = rawEdgesData.map(e => {
    if (connectedEdgeIds.has(e.id)) {
      return {
        id: e.id,
        hidden: false,
        color: { color: EDGE_COLOR[e.group] || '#64748B', opacity: 0.95 },
        width: 2.2
      };
    } else {
      return {
        id: e.id,
        hidden: true
      };
    }
  });
  allEdges.update(updateEdges);

  showInspector(nodeId);
}

function resetDimming() {
  if (!isDimmed) return;
  isDimmed = false;

  const currentCommitIdx = AppStore.get('commitIndex');
  const maxIdx = (typeof currentCommitIdx === 'number') ? currentCommitIdx : Infinity;

  const updateNodes = rawNodesData.map(n => ({
    id: n.id,
    hidden: (n.introduced_at > maxIdx),
    color: {
      background: styleOf(n.group).bg,
      border: styleOf(n.group).border,
      highlight: { background: styleOf(n.group).border, border: '#FFFFFF' }
    },
    font: { color: n.font ? n.font.color : '#F1F5F9', size: 11 },
    borderWidth: 2,
    size: n.size
  }));
  allNodes.update(updateNodes);

  const updateEdges = rawEdgesData.map(e => ({
    id: e.id,
    hidden: (e.introduced_at > maxIdx),
    color: { color: EDGE_COLOR[e.group] || '#64748B', opacity: e.group === 'PRECEDES' ? 0.85 : 0.65 },
    width: e.group === 'PRECEDES' ? 2 : 1.2
  }));
  allEdges.update(updateEdges);
}
// ================= INSPECTOR DRAWER =================
function showInspector(nodeId) {
  const node = allNodes.get(nodeId);
  if (!node) return;

  const inspector = document.getElementById('inspector');
  const badge = document.getElementById('insp-badge');
  const title = document.getElementById('insp-title');
  const metaCard = document.getElementById('insp-meta-card');
  const connsContainer = document.getElementById('insp-conns');
  const connCount = document.getElementById('conn-count-badge');

  inspector.style.display = 'block';
  badge.className = 'active-node-badge node-' + (node.group || 'commit');
  badge.textContent = (node.group || 'NODE').toUpperCase();
  title.textContent = node.label;

  let html = '';
  const d = node.data || {};

  if (node.group === 'commit') {
    html += `<div class="meta-row"><span class="meta-label">Hash</span><span class="meta-val">${d.hash || ''}</span></div>`;
    html += `<div class="meta-row"><span class="meta-label">Author</span><span class="meta-val">${d.author || ''}</span></div>`;
    html += `<div class="meta-row"><span class="meta-label">Date</span><span class="meta-val">${d.date || ''}</span></div>`;
    html += `<div class="meta-row"><span class="meta-label">Message</span><span class="meta-val" style="font-family:inherit;">${d.message || ''}</span></div>`;
  } else if (node.group === 'function') {
    html += `<div class="meta-row"><span class="meta-label">Symbol</span><span class="meta-val" style="color:var(--accent-secondary);">${d.name || ''}</span></div>`;
    html += `<div class="meta-row"><span class="meta-label">File</span><span class="meta-val">${d.file_path || ''}</span></div>`;
  } else if (node.group === 'file') {
    html += `<div class="meta-row"><span class="meta-label">Path</span><span class="meta-val">${d.path || ''}</span></div>`;
  } else if (node.group === 'developer') {
    html += `<div class="meta-row"><span class="meta-label">Name</span><span class="meta-val">${d.name || ''}</span></div>`;
    html += `<div class="meta-row"><span class="meta-label">Email</span><span class="meta-val">${d.email || ''}</span></div>`;
  }
  metaCard.innerHTML = html;

  const connectedNodeIds = network.getConnectedNodes(nodeId);
  connCount.textContent = connectedNodeIds.length;
  connsContainer.innerHTML = connectedNodeIds.slice(0, 20).map(cid => {
    const cnode = allNodes.get(cid);
    return cnode ? `<span class="conn-pill" onclick="selectAndDim('${cid}'); setSelectedNodeContext('${cid}'); showInspector('${cid}');">${cnode.label.substring(0, 22)}</span>` : '';
  }).join('');
}

function closeInspector() {
  document.getElementById('inspector').style.display = 'none';
}

// ================= MINIMAP HUD =================
function renderMinimap() {
  const mCanvas = document.getElementById('minimap-canvas');
  const hud = document.getElementById('minimap-hud');
  if (!mCanvas || hud.style.display === 'none' || !network) return;

  const ctx = mCanvas.getContext('2d');
  const width = mCanvas.width;
  const height = mCanvas.height;
  ctx.clearRect(0, 0, width, height);

  const positions = network.getPositions();
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const id in positions) {
    const p = positions[id];
    if (p.x < minX) minX = p.x;
    if (p.x > maxX) maxX = p.x;
    if (p.y < minY) minY = p.y;
    if (p.y > maxY) maxY = p.y;
  }
  if (!isFinite(minX)) return;

  const pad = 80;
  minX -= pad; maxX += pad;
  minY -= pad; maxY += pad;
  const graphW = maxX - minX || 1;
  const graphH = maxY - minY || 1;

  for (const id in positions) {
    const p = positions[id];
    const nx = ((p.x - minX) / graphW) * width;
    const ny = ((p.y - minY) / graphH) * height;
    const node = allNodes.get(id);
    ctx.fillStyle = node ? styleOf(node.group).bg : '#2583FF';
    ctx.beginPath();
    ctx.arc(nx, ny, 1.4, 0, Math.PI * 2);
    ctx.fill();
  }

  // Camera Box
  const viewPos = network.getViewPosition();
  const scale = network.getScale();
  const container = document.getElementById('network-canvas');
  const camWorldW = container.clientWidth / scale;
  const camWorldH = container.clientHeight / scale;
  const camWorldX = viewPos.x - camWorldW / 2;
  const camWorldY = viewPos.y - camWorldH / 2;

  const vx = ((camWorldX - minX) / graphW) * width;
  const vy = ((camWorldY - minY) / graphH) * height;
  const vw = (camWorldW / graphW) * width;
  const vh = (camWorldH / graphH) * height;

  ctx.strokeStyle = '#2583FF';
  ctx.lineWidth = 1.5;
  ctx.fillStyle = 'rgba(37, 131, 255, 0.14)';
  ctx.fillRect(vx, vy, vw, vh);
  ctx.strokeRect(vx, vy, vw, vh);
}

function toggleMinimap() {
  const hud = document.getElementById('minimap-hud');
  hud.style.display = (hud.style.display === 'none') ? 'flex' : 'none';
  if (hud.style.display === 'flex') renderMinimap();
}

// ================= ZOOM & PAN CONTROLS =================
function zoomIn() { if (network) network.moveTo({ scale: network.getScale() * 1.3, animation: { duration: 250 } }); }
function zoomOut() { if (network) network.moveTo({ scale: network.getScale() / 1.3, animation: { duration: 250 } }); }
function zoomFit() { if (network) network.fit({ animation: { duration: 350 } }); }

// ================= TIME MACHINE CONTROLS =================
function onScrub(val) {
  if (isPlaying) togglePlay();
  setCommitIndex(parseInt(val, 10), false);
}
function stepCommit(delta) {
  if (isPlaying) togglePlay();
  const nextIdx = Math.max(0, Math.min(timelineCommits.length - 1, AppStore.get('commitIndex') + delta));
  setCommitIndex(nextIdx, true);
}
function togglePlay() {
  isPlaying = !isPlaying;
  const btn = document.getElementById('btn-play');
  if (isPlaying) {
    btn.innerHTML = '&#x23F8; Pause';
    if (AppStore.get('commitIndex') >= timelineCommits.length - 1) setCommitIndex(0, true);
    runPlayLoop();
  } else {
    btn.innerHTML = '&#x25B6; Play';
    clearTimeout(playTimer);
  }
}
function runPlayLoop() {
  if (!isPlaying) return;
  const idx = AppStore.get('commitIndex');
  if (idx < timelineCommits.length - 1) {
    setCommitIndex(idx + 1, true);
    playTimer = setTimeout(runPlayLoop, 450);
  } else {
    togglePlay();
  }
}
function setCommitIndex(targetIdx, smoothPan) {
  const idx = Math.max(0, Math.min(timelineCommits.length - 1, targetIdx));
  AppStore.set('commitIndex', idx); // triggers slider-sync subscription

  const currentCommit = timelineCommits[idx];
  updateHud(currentCommit);

  const updateNodes = rawNodesData.map(n => ({
    id: n.id,
    hidden: (n.introduced_at > idx),
    size: (n.id === currentCommit.id) ? 24 : (n.group === 'commit' ? 18 : 13),
  }));
  allNodes.update(updateNodes);

  const updateEdges = rawEdgesData.map(e => ({
    id: e.id,
    hidden: (e.introduced_at > idx)
  }));
  allEdges.update(updateEdges);

  const followCam = document.getElementById('chk-follow').checked;
  if (smoothPan && followCam && currentCommit) {
    network.focus(currentCommit.id, { scale: 1.1, animation: { duration: 300 } });
  }
}
function updateHud(commit) {
  if (!commit) return;
  document.getElementById('tm-badge-num').textContent = `COMMIT ${commit.index + 1} OF ${timelineCommits.length}`;
  document.getElementById('tm-badge-hash').textContent = `[${commit.short_hash}]`;
  document.getElementById('tm-badge-date').textContent = (commit.date || '').substring(0, 10);
  document.getElementById('tm-badge-msg').textContent = `${commit.author}: ${commit.message}`;
}
function toggleTimelineCollapse() {
  const dock = document.getElementById('timeline-dock');
  const btn = document.getElementById('tm-collapse-btn');
  if (dock.classList.contains('collapsed')) {
    dock.classList.remove('collapsed');
    btn.innerHTML = '&#x25BE;';
  } else {
    dock.classList.add('collapsed');
    btn.innerHTML = '&#x25B4;';
  }
}

// ================= FILTERS & SEARCH =================
function applyFilters() {
  const showCommits = document.getElementById('flt-commit').checked;
  const showFuncs = document.getElementById('flt-func').checked;
  const showFiles = document.getElementById('flt-file').checked;
  const showDevs = document.getElementById('flt-dev').checked;

  const updates = rawNodesData.map(n => {
    let hidden = false;
    if (n.group === 'commit' && !showCommits) hidden = true;
    if (n.group === 'function' && !showFuncs) hidden = true;
    if (n.group === 'file' && !showFiles) hidden = true;
    if (n.group === 'developer' && !showDevs) hidden = true;
    return { id: n.id, hidden: hidden };
  });
  allNodes.update(updates);
}

function initSearchAutocomplete() {
  const input = document.getElementById('graph-search');
  const dd = document.getElementById('search-dropdown');

  input.addEventListener('input', () => {
    const query = input.value.trim().toLowerCase();
    if (!query) { dd.style.display = 'none'; return; }

    const matches = rawNodesData.filter(n => {
      const l = (n.label || '').toLowerCase();
      const d = JSON.stringify(n.data || {}).toLowerCase();
      return l.includes(query) || d.includes(query);
    }).slice(0, 8);

    if (matches.length === 0) {
      dd.innerHTML = '<div style="padding:8px 12px; font-size:11px; color:var(--text-muted);">No matching nodes</div>';
    } else {
      dd.innerHTML = matches.map(m => `
        <div class="search-item" onclick="onSearchResultSelect('${m.id}')">
          <span>${escapeHtml(m.label)}</span>
          <span class="active-node-badge node-${m.group}">${m.group}</span>
        </div>
      `).join('');
    }
    dd.style.display = 'block';
  });

  document.addEventListener('click', (e) => {
    if (!input.contains(e.target) && !dd.contains(e.target)) {
      dd.style.display = 'none';
    }
  });
}

function onSearchResultSelect(nodeId) {
  document.getElementById('search-dropdown').style.display = 'none';
  focusAndHighlightNode(nodeId);
  setSelectedNodeContext(nodeId);
}

// ================= UTILITIES =================
function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}
