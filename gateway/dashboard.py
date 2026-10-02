import os

STATIC_DIR = r"D:\DHONI\gateway\static"

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>DHONI - Local Assistant</title>
    <style>
        body { font-family: Arial, sans-serif; background: #0A1418; color: #d7f4f8; margin: 0; padding: 20px; }
        .container { max-width: 800px; margin: auto; background: #0F1E24; padding: 20px; border-radius: 8px; box-shadow: 0 0 18px rgba(34, 211, 238, 0.25); border: 1px solid #155E6B; }
        h1 { color: #22D3EE; text-align: center; text-shadow: 0 0 10px rgba(34, 211, 238, 0.6); }
        #chat-box { height: 400px; border: 1px solid #155E6B; overflow-y: scroll; padding: 10px; margin-bottom: 10px; background: #0A1418; border-radius: 4px; }
        .message { margin-bottom: 10px; padding: 8px; border-radius: 4px; }
        .user { background: #164E63; text-align: right; }
        .dhoni { background: #0E7490; color: white; }
        .input-group { display: flex; gap: 10px; }
        input[type="text"] { flex: 1; padding: 10px; border: 1px solid #155E6B; background: #0A1418; color: #fff; border-radius: 4px; }
        input[type="text"]:focus { outline: none; border-color: #22D3EE; box-shadow: 0 0 6px rgba(34, 211, 238, 0.5); }
        button { padding: 10px 20px; background: #0891B2; color: white; border: none; border-radius: 4px; cursor: pointer; }
        button:hover { background: #22D3EE; color: #06121a; }
    </style>
</head>
<body>
    <div class="container">
        <h1>DHONI</h1>
        <div id="chat-box"></div>
        <div class="input-group">
            <input type="text" id="user-input" placeholder="Ask DHONI anything..." onkeydown="if(event.key==='Enter') sendMessage()">
            <button onclick="sendMessage()">Send</button>
        </div>
    </div>

    <script>
        async function sendMessage() {
            const input = document.getElementById('user-input');
            const chatBox = document.getElementById('chat-box');
            const text = input.value.trim();
            if (!text) return;

            chatBox.innerHTML += `<div class="message user"><b>You:</b> ${text}</div>`;
            input.value = '';
            chatBox.scrollTop = chatBox.scrollHeight;

            try {
                const res = await fetch('/chat', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ prompt: text })
                });
                const data = await res.json();
                const reply = (data.response || JSON.stringify(data));
                chatBox.innerHTML += `<div class="message dhoni"><b>DHONI:</b> ${reply}</div>`;
            } catch (err) {
                chatBox.innerHTML += `<div class="message dhoni"><b>DHONI:</b> [Error: ${err.message}]</div>`;
            }
            chatBox.scrollTop = chatBox.scrollHeight;
        }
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
