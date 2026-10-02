import os
import subprocess
import shutil

def run_safe_command(cmd_name, args=None):
    if cmd_name == "disk_space":
        total, used, free = shutil.disk_usage("D:\\")
        return {
            "total_gb": round(total / (1024**3), 2),
            "free_gb": round(free / (1024**3), 2)
        }
    elif cmd_name == "list_vault":
        vault_dir = r"D:\dhoni-data\vault"
        if not os.path.exists(vault_dir):
            return []
        return os.listdir(vault_dir)
    elif cmd_name == "system_time":
        return {"time": subprocess.getoutput("time /t")}
    else:
        return {"error": f"Unknown tool: {cmd_name}"}

if __name__ == "__main__":
    print("Tool executor test:", run_safe_command("disk_space"))
