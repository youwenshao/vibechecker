import json

import httpx
from vibechecker_media.deepseek import DeepSeek, Usage


def test_cleanup_falls_back_for_only_the_paragraph_that_changes_meaning():
    def request(req):
        payload = json.loads(req.content)
        assert payload["response_format"] == {"type": "json_object"}
        assert payload["thinking"] == {"type": "disabled"}
        assert payload["model"] == "deepseek-flash"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": json.dumps(
                                {"paragraphs": ["The current is 1 mA.", "Use 50 ohms."]}
                            )
                        },
                    }
                ],
                "usage": {
                    "prompt_cache_hit_tokens": 2,
                    "prompt_cache_miss_tokens": 12,
                    "completion_tokens": 8,
                },
            },
        )

    with httpx.Client(transport=httpx.MockTransport(request)) as client:
        raw = ["The current is, um, 1 mA", "Use 15 ohms"]
        clean, usage = DeepSeek(client, "fixture").cleanup(raw)
    assert clean == ["The current is 1 mA.", raw[1]]
    assert usage == Usage(input_hit=2, input_miss=12, output=8)
