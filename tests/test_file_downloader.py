"""Unit tests for FileDownloader."""

import hashlib
import os
import shutil
import pytest
import httpx
from app.services.file_downloader import FileDownloader, mask_access_token


@pytest.mark.asyncio
async def test_get_download_url(tmp_path):
    async def mock_handler(request: httpx.Request):
        if request.url.path == "/v1.0/robot/messageFiles/download":
            headers = request.headers
            assert headers["x-acs-dingtalk-access-token"] == "test_token"
            assert request.content is not None
            return httpx.Response(200, json={"downloadUrl": "https://download.example.com/file123"})
        return httpx.Response(404)

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        downloader = FileDownloader(
            output_dir=str(tmp_path),
            openapi_endpoint="https://mock.dingtalk.com",
            http_client=http_client,
        )

        url = await downloader.get_download_url(
            download_code="code_abc_123",
            robot_code="robot_xyz",
            access_token="test_token",
        )
        assert url == "https://download.example.com/file123"


@pytest.mark.asyncio
async def test_resolve_url_failure_raises(tmp_path):
    async def mock_handler(request: httpx.Request):
        return httpx.Response(400, json={"code": "invalidParameter.robotCode.downloadCode"})

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        downloader = FileDownloader(
            output_dir=str(tmp_path),
            openapi_endpoint="https://mock.dingtalk.com",
            http_client=http_client,
        )

        with pytest.raises(httpx.HTTPStatusError):
            await downloader.get_download_url(
                download_code="EXPIRED_CODE",
                robot_code="robot_xyz",
                access_token="test_token",
            )


def test_mask_access_token_variants():
    assert mask_access_token("abcdef1234XY") == "abcdef...XY"
    assert mask_access_token("") == "unavailable"
    assert mask_access_token(None) == "unavailable"
    assert mask_access_token("short") == "***"


@pytest.mark.asyncio
async def test_download_file_stream(tmp_path):
    test_content = b"Large chunk of binary data for stream testing" * 1000
    expected_sha256 = hashlib.sha256(test_content).hexdigest()
    expected_size = len(test_content)

    async def mock_handler(request: httpx.Request):
        if request.url == "https://download.example.com/stream-file":
            return httpx.Response(200, content=test_content)
        return httpx.Response(404)

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        downloader = FileDownloader(
            output_dir=str(tmp_path),
            http_client=http_client,
        )

        result = await downloader.download_file_stream("https://download.example.com/stream-file")
        assert result.sha256 == expected_sha256
        assert result.file_size == expected_size
        assert os.path.exists(result.temp_path)

        # The startup cleanup matches this name, so the shape is a contract.
        temp_name = os.path.basename(result.temp_path)
        assert temp_name.startswith("file_")
        assert temp_name.endswith(".tmp")

        with open(result.temp_path, "rb") as f:
            assert f.read() == test_content


@pytest.mark.asyncio
async def test_download_http_error_removes_temp_file(tmp_path):
    async def mock_handler(request: httpx.Request):
        return httpx.Response(500, text="boom")

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        downloader = FileDownloader(
            output_dir=str(tmp_path),
            http_client=http_client,
        )

        with pytest.raises(httpx.HTTPStatusError):
            await downloader.download_file_stream("https://download.example.com/broken")

    tmp_dir = tmp_path / ".tmp"
    assert tmp_dir.is_dir()
    assert list(tmp_dir.iterdir()) == []


@pytest.mark.asyncio
async def test_download_recreates_missing_tmp_dir(tmp_path):
    async def mock_handler(request: httpx.Request):
        return httpx.Response(200, content=b"recreated download")

    transport = httpx.MockTransport(mock_handler)
    async with httpx.AsyncClient(transport=transport) as http_client:
        downloader = FileDownloader(
            output_dir=str(tmp_path),
            http_client=http_client,
        )

        await downloader.download_file_stream("https://download.example.com/first")
        # Simulate a runtime removal of the whole temp directory.
        shutil.rmtree(tmp_path / ".tmp")

        result = await downloader.download_file_stream(
            "https://download.example.com/second"
        )

    assert os.path.exists(result.temp_path)
    assert (tmp_path / ".tmp").is_dir()
