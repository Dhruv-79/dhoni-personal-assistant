import sys
from brain.rag_engine import answer_with_vault, query_llm
from memory.memory_manager import set_fact, get_fact

def start_cli():
    print("==================================================")
    print("DHONI - Local Personal Assistant (EMPEROR-79)")
    print("Type 'exit' to quit, 'remember <key> <value>' to save fact.")
    print("==================================================")
    
    while True:
        try:
            user_input = input("\nYou > ").strip()
            if not user_input:
                continue
            if user_input.lower() in ["exit", "quit"]:
                print("DHONI > Goodbye!")
                break
            
            if user_input.lower().startswith("remember "):
                parts = user_input[9:].split(" ", 1)
                if len(parts) == 2:
                    k, v = parts[0], parts[1]
                    set_fact("user_input", k, v)
                    print(f"DHONI > Remembered [{k}] = [{v}]")
                else:
                    print("DHONI > Usage: remember <key> <value>")
                continue
            
            if user_input.lower().startswith("recall "):
                k = user_input[7:].strip()
                res = get_fact(k)
                if res:
                    print(f"DHONI > [{k}] = {res['value']}")
                else:
                    print(f"DHONI > No memory found for '{k}'")
                continue
            
            # Default RAG conversational query
            response = answer_with_vault(user_input)
            print(f"\nDHONI > {response}")
            
        except KeyboardInterrupt:
            print("\nDHONI > Goodbye!")
            break

if __name__ == "__main__":
    start_cli()
