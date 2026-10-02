import requests

NTFY_SERVER = "https://ntfy.sh"

def send_notification(topic, title, message, priority=3):
    url = f"{NTFY_SERVER}/{topic}"
    headers = {
        "Title": title,
        "Priority": str(priority),
        "Tags": "robot,dhoni"
    }
    try:
        res = requests.post(url, data=message.encode('utf-8'), headers=headers, timeout=10)
        return res.status_code == 200
    except Exception as e:
        print(f"Notification error: {e}")
        return False

if __name__ == "__main__":
    print("Ntfy bridge module ready.")
