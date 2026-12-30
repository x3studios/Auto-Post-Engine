"""Optional local text drafting. The user reviews every suggestion."""
import json
import http.client


def draft(model, brief):
    if not model.strip() or not brief.strip():
        raise ValueError("Enter an installed model and a topic.")
    client = http.client.HTTPConnection("127.0.0.1", 11434, timeout=90)
    prompt = ("Write a concise video title, a one-sentence description and up to five hashtags. "
              "Use only facts in this brief, in its language. Return a JSON object with string "
              "fields title, description, tags. Separate tags with spaces. Brief: " + brief)
    try:
        client.request("POST", "/api/generate", json.dumps(dict(
            model=model.strip(), prompt=prompt, format="json", stream=False)),
            {"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("Check that the selected model is installed in Ollama.")
        result = json.loads(json.loads(response.read(256*1024))["response"])
        fields = [result[k] for k in ("title","description","tags")]
        if any(not isinstance(value,str) or not value.strip() for value in fields):
            raise ValueError("The model returned incomplete text.")
        return tuple(" ".join(value.split()) for value in fields)
    finally:
        client.close()
