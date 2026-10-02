import requests

def test_ollama():
    url = "http://127.0.0.1:11434/api/generate"
    payload = {
        "model": "qwen2.5:1.5b",
        "prompt": "Say hello to DHONI",
        "stream": False
    }
    try:
        res = requests.post(url, json=payload, timeout=10)
        print("Status:", res.status_code)
        print("Response:", res.json().get("response"))
    except Exception as e:
        print("Error:", e)

if __name__ == "__main__":
    test_ollama()
