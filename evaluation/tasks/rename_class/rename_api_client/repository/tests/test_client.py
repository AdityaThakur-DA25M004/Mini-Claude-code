from unittest.mock import patch, MagicMock
from client import HttpClient
from service import UserService


def test_get():
    c = HttpClient("https://example.com")
    result = c.get("/ping")
    assert "url" in result


def test_service_uses_client():
    with patch("service.HttpClient") as MockHttpClient:
        mock_instance = MagicMock()
        MockHttpClient.return_value = mock_instance
        svc = UserService()
        svc.get_user("123")
        mock_instance.get.assert_called_once_with("/users/123")
