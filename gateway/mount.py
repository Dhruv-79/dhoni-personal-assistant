import os
from gateway.dashboard import setup_dashboard
from fastapi.staticfiles import StaticFiles

def mount_dashboard(app):
    setup_dashboard()
    static_dir = r"D:\DHONI\gateway\static"
    if os.path.exists(static_dir):
        app.mount("/dashboard", StaticFiles(directory=static_dir, html=True), name="dashboard")

if __name__ == "__main__":
    setup_dashboard()
    print("Dashboard mounted successfully.")
