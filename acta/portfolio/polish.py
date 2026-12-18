"""Single, explicitly approved request. Do not follow redirects or log responses."""
import http.client
import json
import os

from .privacy import findings


def suggest(request: dict, previous: dict) -> dict:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise ValueError("Set ANTHROPIC_API_KEY for optional external editing")
    client = http.client.HTTPSConnection("api.anthropic.com", timeout=60)
    try:
        client.request("POST", "/v1/messages", body=json.dumps(request, ensure_ascii=False).encode(),
                       headers={"content-type": "application/json", "anthropic-version": "2023-06-01",
                                "x-api-key": key})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("Request failed")
        result = json.loads(response.read(65536))
        proposal = json.loads(result["content"][0]["text"])
        if not isinstance(proposal, dict) or proposal.keys() != previous.keys() or findings(proposal, []):
            raise ValueError("Invalid proposal")
        return proposal
    except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, IndexError, RecursionError):
        raise ValueError("External editing failed or returned invalid content. Nothing saved.") from None
    finally:
        client.close()
