import os

STATIC_DIR = r"D:\DHONI\gateway\static"

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DHONI</title>
    <style>
        :root {
            --gold: #d4af37;
            --gold-2: #b8912e;
            --gold-dim: #7a6320;
            --gold-line: #241d08;
            --panel: #050505;
        }
        * { box-sizing: border-box; }
        body { margin: 0; padding: 14px; background: #000; color: #e8dcc0;
               font-family: 'Segoe UI', Arial, sans-serif; height: 100vh; overflow: hidden; }
        .frame { height: calc(100vh - 28px); background: var(--panel);
                 border: 1px solid var(--gold-2); border-radius: 10px;
                 box-shadow: 0 0 16px rgba(212,175,55,.14), inset 0 0 0 1px rgba(212,175,55,.05);
                 display: flex; flex-direction: column; overflow: hidden; }
        header { display: flex; align-items: center; gap: 14px; padding: 10px 18px;
                 border-bottom: 1px solid var(--gold-dim);
                 background: linear-gradient(180deg, #0d0b04, #050505); }
        .orb { width: 40px; height: 40px; border-radius: 50%; object-fit: cover;
               border: 1px solid var(--gold); animation: glow 3s ease-in-out infinite; }
        @keyframes glow { 0%,100% { box-shadow: 0 0 6px rgba(212,175,55,.4); }
                          50% { box-shadow: 0 0 16px rgba(212,175,55,.8); } }
        .brand { font-size: 20px; font-weight: 700; letter-spacing: 7px; color: var(--gold);
                 text-shadow: 0 0 10px rgba(212,175,55,.45); }
        .sub { color: #8f7a3c; font-size: 11px; letter-spacing: 2px; }
        .clock { margin-left: auto; font-family: Consolas, monospace; color: var(--gold);
                 font-size: 15px; letter-spacing: 1px; }
        .main { flex: 1; display: grid; grid-template-columns: 210px 1fr 210px; min-height: 0; }
        .side { background: #040404; padding: 12px; font-size: 12px; overflow-y: auto; }
        .side.left { border-right: 1px solid var(--gold-line); }
        .side.right { border-left: 1px solid var(--gold-line); }
        .h { color: var(--gold); font-size: 11px; letter-spacing: 2px; padding-bottom: 6px;
             border-bottom: 1px solid var(--gold-line); margin-bottom: 8px; }
        .row { display: flex; justify-content: space-between; gap: 6px; padding: 5px 0; color: #c9bda0; }
        .row .val { color: #7bd88f; font-weight: 600; text-align: right; }
        .val.off { color: #e07a7a; }
        .val.warn { color: var(--gold); }
        .skill { padding: 7px 8px; margin: 5px 0; border: 1px solid var(--gold-line);
                 border-radius: 6px; background: #0a0803; }
        .skill b { color: #e8dcc0; font-size: 12px; display: block; }
        .skill span { color: #8f7a3c; font-size: 10px; }
        .btn-wide { width: 100%; margin-bottom: 8px; }
        .hint { color: #6f5e2e; font-size: 10px; text-align: center; margin: -2px 0 10px; }
        .center { display: flex; flex-direction: column; min-height: 0; background: #020202;
                  position: relative; }
        .center::before { content: ''; position: absolute; inset: 0;
                          background: url(orb.svg) center 40% / auto 88% no-repeat;
                          opacity: .16; pointer-events: none;
                          transform-origin: 50% 42%;
                          animation: dhoni-beat 1s cubic-bezier(.4,0,.2,1) infinite; }
        @keyframes dhoni-beat {
            0%   { transform: scale(1.00); }
            12%  { transform: scale(1.06); }
            28%  { transform: scale(1.012); }
            40%  { transform: scale(1.045); }
            60%  { transform: scale(1.004); }
            100% { transform: scale(1.00); }
        }
        @keyframes dhoni-beat-fast {
            0%   { transform: scale(1.00); }
            50%  { transform: scale(calc(1 + var(--beat, .06))); }
            100% { transform: scale(1.00); }
        }
        @keyframes dhoni-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
        body.st-thinking .center::before { animation: dhoni-spin 9s linear infinite; opacity: .22; }
        body.st-listening .center::before { animation: dhoni-beat-fast .55s ease-in-out infinite; }
        body.st-speaking .center::before { animation: dhoni-beat-fast .62s ease-in-out infinite; }
        body.st-alert .center::before, body.st-capturing .center::before {
            animation: dhoni-beat-fast .4s ease-in-out infinite;
            filter: hue-rotate(-70deg) saturate(1.5); }
        .orb-state { position: absolute; top: 10px; width: 100%; text-align: center;
                     font-size: 11px; letter-spacing: 1.5px; color: #c4b5fd; pointer-events: none;
                     text-shadow: 0 0 8px rgba(167,139,250,.6); z-index: 3; }
        body.st-capturing .orb-state { color: #ff9ec4; }
        #chat-box { flex: 1; overflow-y: auto; padding: 16px; display: flex; position: relative;
                    flex-direction: column; gap: 10px; }
        .msg { max-width: 78%; padding: 9px 13px; border-radius: 8px; font-size: 14px;
               line-height: 1.5; white-space: pre-wrap; word-wrap: break-word; }
        .msg.user { align-self: flex-end; background: #191301; border: 1px solid var(--gold-dim); color: #f0e6c8; }
        .msg.dhoni { align-self: flex-start; background: #0a0a0a; border: 1px solid #3a2f10;
                     color: #e8dcc0; box-shadow: 0 0 6px rgba(212,175,55,.08); }
        .msg.think { align-self: flex-start; color: #8f7a3c; font-style: italic;
                     background: transparent; border: none; }
        .composer { border-top: 1px solid var(--gold-line); padding: 10px 12px; position: relative;
                    display: flex; gap: 8px; background: #050505; }
        input[type="text"] { flex: 1; background: #0a0a0a; border: 1px solid var(--gold-dim);
                             color: #f0e6c8; padding: 11px; border-radius: 6px; font-size: 14px; }
        input[type="text"]:focus { outline: none; border-color: var(--gold);
                                   box-shadow: 0 0 8px rgba(212,175,55,.35); }
        button { background: #151205; color: var(--gold); border: 1px solid var(--gold-2);
                 padding: 11px 18px; border-radius: 6px; cursor: pointer;
                 font-weight: 600; letter-spacing: 1px; font-size: 13px; }
        button:hover { background: #221c07; box-shadow: 0 0 8px rgba(212,175,55,.35); }
        button:disabled { opacity: .5; cursor: default; box-shadow: none; }
        ::-webkit-scrollbar { width: 8px; }
        ::-webkit-scrollbar-track { background: #050505; }
        ::-webkit-scrollbar-thumb { background: #3a2f10; border-radius: 4px; }
    </style>
</head>
<body>
    <div class="frame">
        <header>
            <img class="orb" src="orb.svg" alt="orb">
            <div>
                <div class="brand">DHONI</div>
                <div class="sub">DYNAMIC HUMAN-ORIENTED NEURAL INTELLIGENCE - LOCAL ONLY</div>
            </div>
            <div class="clock" id="clock">--:--:--</div>
        </header>
        <div class="main">
            <div class="side left">
                <div class="h">SYSTEM</div>
                <div class="row"><span>Gateway</span><span class="val" id="st-gw">...</span></div>
                <div class="row"><span>Ollama</span><span class="val" id="st-ol">...</span></div>
                <div class="row"><span>Model</span><span class="val warn" id="st-model">...</span></div>
                <div class="row"><span>Warm-up</span><span class="val" id="st-warm">...</span></div>
                <div class="row"><span>Vault</span><span class="val" id="st-vault">...</span></div>
                <div class="row"><span>Queue</span><span class="val" id="st-queue">...</span></div>
                <div class="row"><span>Heartbeat</span><span class="val" id="st-hb">...</span></div>
                <div class="h" style="margin-top:14px;">IDENTITY</div>
                <div class="row"><span>You are</span><span class="val warn">Dhruv</span></div>
                <div class="row"><span>Machine</span><span class="val warn">EMPEROR-79</span></div>
                <div class="row"><span>Network</span><span class="val">LOCAL-ONLY</span></div>
            </div>
            <div class="center">
                <div class="orb-state" id="orb-state"></div>
                <div id="chat-box"></div>
                <div class="composer">
                    <input type="text" id="user-input" placeholder="Ask DHONI anything..."
                           onkeydown="if(event.key==='Enter') sendMessage()">
                    <button id="mic-btn" onclick="toggleMic()" title="Push to talk (local STT)">MIC</button>
                    <button id="send-btn" onclick="sendMessage()">SEND</button>
                </div>
            </div>
            <div class="side right">
                <div class="h">ACTIONS</div>
                <button class="btn-wide" id="screen-btn" onclick="screenPeek()">SCREEN</button>
                <div class="hint">let DHONI see what you are doing</div>
                <button class="btn-wide" onclick="newChat()">NEW CHAT</button>
                <div class="hint">start a fresh conversation</div>
                <div class="h" style="margin-top:6px;">SKILLS</div>
                <div id="skills">loading...</div>
            </div>
        </div>
    </div>

    <script>
        const esc = s => { const d = document.createElement('div'); d.textContent = s; return d.innerHTML; };
        const chatBox = document.getElementById('chat-box');

        function addMsg(text, who) {
            const el = document.createElement('div');
            el.className = 'msg ' + who;
            el.textContent = text;
            chatBox.appendChild(el);
            chatBox.scrollTop = chatBox.scrollHeight;
            return el;
        }

        async function loadHistory() {
            try {
                const res = await fetch('/chat/history');
                const data = await res.json();
                (data.messages || []).forEach(m => addMsg(m.content, m.role === 'user' ? 'user' : 'dhoni'));
            } catch (e) {}
            if (!chatBox.children.length)
                addMsg('DHONI online. Local-only, zero-cost. Ask me anything - or press SCREEN to let me see your screen.', 'dhoni');
        }

        async function sendMessage(voice) {
            const input = document.getElementById('user-input');
            const text = input.value.trim();
            if (!text) return;
            addMsg(text, 'user');
            input.value = '';
            const think = addMsg('thinking...', 'think');
            const btn = document.getElementById('send-btn');
            btn.disabled = true;
            try {
                const res = await fetch('/chat', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json',
                               'X-Source': voice ? 'voice' : 'typed' },
                    body: JSON.stringify({ prompt: text })
                });
                const data = await res.json();
                think.remove();
                addMsg(data.response || JSON.stringify(data), 'dhoni');
            } catch (err) {
                think.remove();
                addMsg('[Error: ' + err.message + ']', 'dhoni');
            }
            btn.disabled = false;
            input.focus();
        }

        let micRec = null;

        async function toggleMic() {
            const btn = document.getElementById('mic-btn');
            if (micRec && micRec.state === 'recording') { micRec.stop(); return; }
            try {
                const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
                const chunks = [];
                micRec = new MediaRecorder(stream, { mimeType: 'audio/webm' });
                micRec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
                micRec.onstop = async () => {
                    stream.getTracks().forEach(t => t.stop());
                    btn.textContent = '...';
                    try {
                        const blob = new Blob(chunks, { type: 'audio/webm' });
                        const res = await fetch('/listen', {
                            method: 'POST',
                            headers: { 'Content-Type': 'audio/webm' },
                            body: blob
                        });
                        const data = await res.json();
                        if (data.text) {
                            document.getElementById('user-input').value = data.text;
                            await sendMessage(true);
                        } else {
                            addMsg('[mic] no speech heard', 'think');
                        }
                    } catch (err) {
                        addMsg('[mic error: ' + err.message + ']', 'dhoni');
                    }
                    btn.textContent = 'MIC';
                    btn.disabled = false;
                    fetch('/orb/state', { method: 'POST', headers: {'Content-Type': 'application/json'},
                                          body: JSON.stringify({ state: 'idle' }) }).catch(() => {});
                    micRec = null;
                };
                btn.textContent = 'STOP';
                fetch('/listen', { method: 'POST', headers: { 'X-Warm': '1' } }).catch(() => {});
                fetch('/orb/state', { method: 'POST', headers: {'Content-Type': 'application/json'},
                                      body: JSON.stringify({ state: 'listening' }) }).catch(() => {});
                micRec.start();
            } catch (err) {
                addMsg('[mic] ' + err.message + ' - allow the microphone on first use', 'dhoni');
                btn.textContent = 'MIC';
                btn.disabled = false;
            }
        }

        async function screenPeek() {
            const btn = document.getElementById('screen-btn');
            btn.disabled = true;
            btn.textContent = 'CAPTURING...';
            const think = addMsg('capturing your screen locally (never leaves this laptop)...', 'think');
            try {
                const res = await fetch('/screen', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ question: '' })
                });
                const data = await res.json();
                think.remove();
                addMsg('[screen] ' + (data.response || JSON.stringify(data)), 'dhoni');
            } catch (err) {
                think.remove();
                addMsg('[screen error: ' + err.message + ']', 'dhoni');
            }
            btn.textContent = 'SCREEN';
            btn.disabled = false;
        }

        async function newChat() {
            try { await fetch('/chat/reset', { method: 'POST' }); } catch (e) {}
            chatBox.innerHTML = '';
            addMsg('Fresh conversation started. What is next, boss?', 'dhoni');
        }

        async function pollStatus() {
            const set = (id, txt, cls) => {
                const el = document.getElementById(id);
                el.textContent = txt;
                el.className = 'val' + (cls ? ' ' + cls : '');
            };
            try {
                const res = await fetch('/status');
                const s = await res.json();
                set('st-gw', s.gateway, s.gateway === 'online' ? '' : 'off');
                set('st-ol', s.ollama, s.ollama === 'online' ? '' : 'off');
                set('st-model', (s.ollama_models || []).map(m => m.replace(':latest', '')).join(', ') || '-');
                set('st-warm', s.ollama_warmup ? 'warming' : 'ready', s.ollama_warmup ? 'warn' : '');
                set('st-vault', s.vault && s.vault.dir_exists ? s.vault.notes + ' notes' : 'MISSING',
                    s.vault && s.vault.dir_exists ? '' : 'off');
                set('st-queue', s.scheduler ? s.scheduler.pending + ' pending' : '-');
                const hb = s.last_heartbeat ? (s.last_heartbeat.ts || '').slice(11, 19) : 'never';
                set('st-hb', hb);
            } catch (e) {
                set('st-gw', 'OFFLINE', 'off');
            }
        }

        async function loadSkills() {
            try {
                const res = await fetch('/skills');
                const data = await res.json();
                const list = data.skills || data || [];
                document.getElementById('skills').innerHTML = list.map(sk =>
                    `<div class="skill"><b>${esc(sk.name || '?')}</b><span>${esc(sk.safety || '')} - ${esc(sk.description || '')}</span></div>`
                ).join('') || 'none';
            } catch (e) {
                document.getElementById('skills').textContent = 'unavailable';
            }
        }

        function tickClock() {
            document.getElementById('clock').textContent = new Date().toLocaleTimeString('en-GB');
        }

        tickClock();
        let lastOrbRelaunch = 0;
        async function pollOrbState() {
            try {
                const s = await (await fetch('/orb/state')).json();
                const st = s.state || 'idle';
                document.body.className = 'st-' + st;
                document.documentElement.style.setProperty('--beat',
                    (0.03 + 0.07 * (s.level || 0)).toFixed(3));
                const cap = { thinking: 'DHONI IS THINKING...', listening: 'LISTENING...',
                              speaking: 'SPEAKING', capturing: 'CAPTURING SCREEN - LOCAL VISION ONLY',
                              alert: 'ALERT' };
                const el = document.getElementById('orb-state');
                if (el) el.textContent = (s.alive === false)
                    ? 'ORB OFFLINE - RELAUNCHING...'
                    : (cap[st] || '');
                if (s.alive === false && Date.now() - lastOrbRelaunch > 15000) {
                    lastOrbRelaunch = Date.now();
                    fetch('/orb/relaunch', { method: 'POST' }).catch(() => {});
                }
            } catch (e) {}
        }

        setInterval(tickClock, 1000);
        loadHistory();
        loadSkills();
        pollStatus();
        setInterval(pollStatus, 10000);
        pollOrbState();
        setInterval(pollOrbState, 500);
        document.getElementById('user-input').focus();
    </script>
</body>
</html>
"""

def setup_dashboard():
    os.makedirs(STATIC_DIR, exist_ok=True)
    with open(os.path.join(STATIC_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(HTML_CONTENT)

if __name__ == "__main__":
    setup_dashboard()
    print("Dashboard HTML created.")
