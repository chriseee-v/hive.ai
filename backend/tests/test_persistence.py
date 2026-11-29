import asyncio
from unittest.mock import AsyncMock, patch
import pytest
from fastapi import HTTPException
from app.persistence import owned_context, verify_identity

def test_missing_identity_is_denied():
    with pytest.raises(HTTPException) as error:
        asyncio.run(verify_identity(""))
    assert error.value.status_code == 401

def test_context_only_reads_owned_thread_and_account_memory():
    read = AsyncMock(side_effect=[[{"id": "thread-a"}], [{"role": "user", "content": "This chat"}], [{"content": "Account preference"}]])
    with patch("app.persistence.rows", read):
        context = asyncio.run(owned_context("token", "account-a", "thread-a"))
    assert "This chat" in context and "Account preference" in context
    assert read.call_args_list[0].args[2]["user_id"] == "eq.account-a"
    assert read.call_args_list[1].args[2]["thread_id"] == "eq.thread-a"
    assert read.call_args_list[2].args[2]["user_id"] == "eq.account-a"

def test_unknown_thread_is_denied_before_memory_read():
    read = AsyncMock(return_value=[])
    with patch("app.persistence.rows", read), pytest.raises(HTTPException) as error:
        asyncio.run(owned_context("token", "account-a", "thread-b"))
    assert error.value.status_code == 404
    assert read.await_count == 1