"""OpenAI API client for chatbot."""
from __future__ import annotations

import json
import logging
import socket
from urllib import request as url_request
from urllib import error as url_error


logger = logging.getLogger(__name__)


class OpenAIClientError(Exception):
    """Raised when OpenAI request fails."""
    pass


class OpenAIClient:
    """Client for OpenAI Chat Completions API."""

    OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"

    def __init__(self, api_key: str, model: str, timeout: int):
        """
        Initialize OpenAI client.
        
        Args:
            api_key: OpenAI API key
            model: Model name (e.g., 'gpt-4o')
            timeout: Request timeout in seconds
        """
        if not api_key:
            raise ValueError("OpenAI API key is required")
        
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def chat(self, *, messages, temperature=0.2, max_tokens=500, response_format=None):
        """
        Make a chat completion request.
        
        Args:
            messages: List of message dicts with 'role' and 'content'
            temperature: Sampling temperature (0-2)
            max_tokens: Maximum tokens to generate
            response_format: Optional format dict (e.g., {"type": "json_object"})
            
        Returns:
            str: Assistant's response content
            
        Raises:
            OpenAIClientError: If the request fails
        """
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

        if response_format:
            payload["response_format"] = response_format

        req = url_request.Request(
            url=self.OPENAI_API_URL,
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
                return data["choices"][0]["message"]["content"]
                
        except url_error.HTTPError as e:
            logger.error("OpenAI HTTP error: %s - %s", e.code, e.reason)
            raise OpenAIClientError(f"OpenAI API returned error: {e.code}")
            
        except url_error.URLError as e:
            logger.error("OpenAI URL error: %s", e.reason)
            raise OpenAIClientError("Failed to connect to OpenAI API")
            
        except socket.timeout:
            logger.error("OpenAI request timeout after %s seconds", self.timeout)
            raise OpenAIClientError("OpenAI request timed out")
            
        except (KeyError, json.JSONDecodeError) as e:
            logger.error("Invalid OpenAI response format: %s", e)
            raise OpenAIClientError("Invalid response from OpenAI API")
