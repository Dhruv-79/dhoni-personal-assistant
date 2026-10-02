import json
from brain.tool_executor import run_safe_command
from memory.memory_manager import search_vault, get_fact

def handle_mcp_request(request_json):
    try:
        req = json.loads(request_json)
        action = req.get("action")
        params = req.get("params", {})
        
        if action == "tool":
            result = run_safe_command(params.get("name"), params.get("args"))
            return json.dumps({"status": "success", "result": result})
        elif action == "search_vault":
            result = search_vault(params.get("query", ""))
            return json.dumps({"status": "success", "result": result})
        elif action == "get_fact":
            result = get_fact(params.get("key", ""))
            return json.dumps({"status": "success", "result": result})
        else:
            return json.dumps({"status": "error", "message": f"Unknown action: {action}"})
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})

if __name__ == "__main__":
    req = json.dumps({"action": "tool", "params": {"name": "disk_space"}})
    print("MCP Response:", handle_mcp_request(req))
