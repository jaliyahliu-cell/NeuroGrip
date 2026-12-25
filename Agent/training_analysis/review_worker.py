"""Return only validated choices or a safe error code on stdout."""
import json
import sys
from .brief_review import generate

def main():
    from decision.model_choice import failure_reason
    try:
        from config import llm
    except Exception:
        return {"error":"initialization"}
    try:
        # Retries are set on ChatDeepSeek in config, never on the completion request.
        return generate(json.load(sys.stdin),llm.bind(timeout=40))
    except (ValueError,KeyError,AttributeError):
        return {"error":"invalid_reply"}
    except TypeError:
        return {"error":"parameters"}
    except Exception as exc:
        return {"error":failure_reason(exc)}

if __name__ == "__main__":
    print(json.dumps(main()))
