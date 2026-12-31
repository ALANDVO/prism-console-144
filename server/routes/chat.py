"""Chat completions endpoint with streaming SSE support."""

import time
from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
import asyncio
import json
import random
import uuid
import httpx

from server.database import get_session
from server.models import (
    ChatCompletionRequest, ChatCompletionResponse, 
    ChatCompletionChoice, ChatMessage, ChatCompletionUsage,
    Provider, APIKey
)
from server.services.health_check import health_check_service


router = APIRouter(prefix="/v1", tags=["chat"])


async def stream_chat_completion_chunks(request: ChatCompletionRequest, session: AsyncSession):
    """Yield SSE chunks for a streaming chat completion."""
    # Find healthy providers with enabled API keys
    stmt = select(Provider, APIKey).join(APIKey).where(
        Provider.is_enabled == True,
        Provider.health_status == "healthy",
        APIKey.is_enabled == True,
        APIKey.health_status == "healthy"
    )
    
    result = await session.execute(stmt)
    providers_keys = result.all()
    
    # Apply routing strategy selection
    selected_provider = None
    selected_api_key = None
    
    if providers_keys:
        # Determine routing strategy from provider (first one that sets it)
        strategy: str = "round_robin"
        for prov, key in providers_keys:
            if prov.routing_strategy in ("round_robin", "random", "priority"):
                strategy = prov.routing_strategy
                break

        # Apply the selected strategy
        if strategy == "round_robin":
            selected_provider, selected_api_key = providers_keys[0]
        elif strategy == "random":
            selected_provider, selected_api_key = random.choice(providers_keys)
        elif strategy == "priority":
            priority_entries = [(p, k) for p, k in providers_keys if p.routing_strategy == "priority"]
            if priority_entries:
                selected_provider, selected_api_key = priority_entries[0]
            else:
                selected_provider, selected_api_key = providers_keys[0]
        else:
            selected_provider, selected_api_key = providers_keys[0]
    
    if not (selected_provider and selected_api_key):
        # No healthy providers - send error event and finish
        error_event = {"event": "error", "data": '{"message": "No healthy providers configured"}'}
        yield f"data: {json.dumps(error_event)}\n\n"
        yield "event: done\ndata: {}\n\n"
        return
    
    # Build a mock response text
    response_text = f"Response from {selected_provider.display_name} (model: {request.model}): Mock response to your message"
    
    # SSE: send role delta first
    role_event = {"event": "metadata", "data": '{"is_final": false}'}
    yield f"data: {json.dumps(role_event)}\n\n"
    
    # Send content in chunks (simulating token-by-token generation)
    words = response_text.split()
    for i, word in enumerate(words):
        # Simulate some latency between chunks
        await asyncio.sleep(0.05)
        chunk_data = {"index": 0, "delta": {"role": "assistant", "content": word + " "}}
        chunk_event = {"event": "chunk", "data": json.dumps(chunk_data)}
        yield f"data: {json.dumps(chunk_event)}\n\n"
    
    # Final choice with finish_reason
    final_choice = ChatCompletionChoice(
        index=0,
        message=ChatMessage(role="assistant", content=response_text),
        finish_reason="stop"
    )
    
    final_event = {
        "event": "final_choice",
        "data": {
            "index": final_choice.index,
            "delta": {"role": "assistant", "content": final_choice.message.content or ""},
            "finish_reason": final_choice.finish_reason
        }
    }
    yield f"data: {json.dumps(final_event)}\n\n"
    
    # Usage
    usage_event = {
        "event": "usage",
        "data": {
            "prompt_tokens": len(str(request.messages)),
            "completion_tokens": len(response_text) // 4,
            "total_tokens": len(str(request.messages)) + len(response_text) // 4
        }
    }
    yield f"data: {json.dumps(usage_event)}\n\n"
    
    # Done marker
    yield "event: done\ndata: {}\n\n"


@router.post("/chat/completions")
async def chat_completions(request: ChatCompletionRequest, session: AsyncSession = Depends(get_session)):
    """OpenAI-compatible chat completions endpoint with provider routing."""
    # Check if tables exist first
    try:
        await session.execute(text("SELECT 1 FROM providers LIMIT 1"))
    except Exception:
        # Tables don't exist yet, return mock response
        response_text = f"Mock response to: {request.messages[-1].content if request.messages else 'empty'} (Database not initialized)"
        return {
            "object": "chat.completion",
            "id": f"chatcmpl-{uuid.uuid4().hex[:29]}",
            "created": int(time.time()),
            "model": request.model,
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": response_text
                    },
                    "finish_reason": "stop"
                }
            ],
            "usage": {
                "prompt_tokens": len(str(request.messages)),
                "completion_tokens": len(response_text) // 4,
                "total_tokens": len(str(request.messages)) + len(response_text) // 4
            },
            "headers": {}
        }
    
    # If streaming, use SSE response
    if request.stream:
        return StreamingResponse(
            stream_chat_completion_chunks(request, session),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        )
    
    # Non-streaming path
    # Find healthy providers with enabled API keys
    # Select based on provider routing_strategy if set
    stmt = select(Provider, APIKey).join(APIKey).where(
        Provider.is_enabled == True,
        Provider.health_status == "healthy",
        APIKey.is_enabled == True,
        APIKey.health_status == "healthy"
    )
    
    result = await session.execute(stmt)
    providers_keys = result.all()
    
    # Apply routing strategy selection
    selected_provider = None
    selected_api_key = None
    
    if providers_keys:
        # Determine routing strategy from provider (first one that sets it)
        strategy: str = "round_robin"
        for prov, key in providers_keys:
            if prov.routing_strategy in ("round_robin", "random", "priority"):
                strategy = prov.routing_strategy
                break

        # Apply the selected strategy
        if strategy == "round_robin":
            # Select first available; index tracking can be added per-session later
            selected_provider, selected_api_key = providers_keys[0]
        elif strategy == "random":
            selected_provider, selected_api_key = random.choice(providers_keys)
        elif strategy == "priority":
            # Prefer providers with priority strategy; fall back to first available
            priority_entries = [(p, k) for p, k in providers_keys if p.routing_strategy == "priority"]
            if priority_entries:
                selected_provider, selected_api_key = priority_entries[0]
            else:
                selected_provider, selected_api_key = providers_keys[0]
        else:
            # No strategy set; default to first available
            selected_provider, selected_api_key = providers_keys[0]
    
    if selected_provider and selected_api_key:
        response_text = f"Response from {selected_provider.display_name} (model: {request.model}): Mock response to your message"
    else:
        response_text = f"Mock response to: {request.messages[-1].content if request.messages else 'empty'} (No healthy providers configured)"

    # Include custom headers from API key if configured (for OpenAI-compatible providers like OpenCode Go)
    response_headers = {}
    if selected_api_key and selected_api_key.headers:
        try:
            response_headers = json.loads(selected_api_key.headers)
        except (json.JSONDecodeError, TypeError):
            response_headers = {}

    # Decrypt the API key and construct request headers
    from server.services.encryption import encryption_service
    try:
        api_key_plaintext = encryption_service.decrypt(selected_api_key.key_ciphertext)
    except Exception:
        api_key_plaintext = ""

    request_headers = {"Authorization": f"Bearer {api_key_plaintext}"}
    # Merge custom headers from API key
    if isinstance(response_headers, dict):
        request_headers.update(response_headers)

    # Make request to provider
    provider_url = str(selected_provider.base_url).rstrip("/")
    chat_endpoint = f"{provider_url}/v1/chat/completions"

    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            provider_response = await client.post(
                chat_endpoint,
                json={"model": request.model, "messages": request.messages},
                headers=request_headers,
            )
            provider_response.raise_for_status()
            return provider_response.json()
        except httpx.HTTPError as e:
            # Return mock response on error (provider unavailable, etc.)
            return {
                "object": "chat.completion",
                "id": f"chatcmpl-{uuid.uuid4().hex[:29]}",
                "created": int(time.time()),
                "model": request.model,
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": response_text
                        },
                        "finish_reason": "stop"
                    }
                ],
                "usage": {
                    "prompt_tokens": len(str(request.messages)),
                    "completion_tokens": len(response_text) // 4,
                    "total_tokens": len(str(request.messages)) + len(response_text) // 4
                },
                "error": str(e),
            }
    

