from __future__ import annotations

import json
import socket
from urllib import request as url_request
from urllib import error as url_error


class OpenAIClient:

    def __init__(self, api_key: str, model: str, timeout: int):
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def chat(self, *, messages, temperature=0.2, max_tokens=500, response_format=None):

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        if response_format:
            payload["response_format"] = response_format

        req = url_request.Request(
            url="https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )

        try:
            with url_request.urlopen(req, timeout=self.timeout) as response:
                data = json.loads(response.read().decode())
        except (url_error.HTTPError, url_error.URLError, socket.timeout):
            raise Exception("OpenAI request failed")

        return data["choices"][0]["message"]["content"]
