from __future__ import annotations

import importlib.util
from unittest.mock import patch

import pytest


@pytest.mark.skipif(not importlib.util.find_spec('mcp'), reason='MCP SDK is not installed')
@pytest.mark.integration
class TestMCPEnvironment:
    def test_blocked_wakeup_socket_reports_actionable_error(self):
        from knot.mcp_server import check_asyncio_support

        with patch('socket.socketpair', side_effect=PermissionError('Denied')):
            with pytest.raises(RuntimeError, match='outside the restrictive sandbox'):
                check_asyncio_support()
