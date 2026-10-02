import os
import yaml

IDENTITY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "identity.yaml")
_cache = None


def load_identity():
    global _cache
    if _cache is None:
        with open(IDENTITY_PATH, encoding="utf-8") as f:
            _cache = yaml.safe_load(f)
    return _cache


def identity_block():
    """Flattened identity text for the system prompt (built fresh each call, cheap)."""
    i = load_identity()
    o = i.get("owner", {})
    caps = "\n".join(f"  - {c}" for c in i.get("capabilities", []))
    limits = "\n".join(f"  - {c}" for c in i.get("limits", []))
    rules = "\n".join(f"  - {r}" for r in i.get("identity_rules", []))
    p = i.get("personality", {})
    return (
        "Identity (authoritative, from identity.yaml):\n"
        f"- Name: {i.get('name')} (full form: {i.get('full_form')})\n"
        f"- What you are: {i.get('tagline')}\n"
        f"- Owner: {o.get('name')} | Device: {o.get('device')} | OS: {o.get('os')}\n"
        f"- Language: {p.get('language')} | Style: {p.get('style')}\n"
        f"- Capabilities:\n{caps}\n"
        f"- Limits (be honest about these):\n{limits}\n"
        f"- Identity rules:\n{rules}"
    )


if __name__ == "__main__":
    print(identity_block())
