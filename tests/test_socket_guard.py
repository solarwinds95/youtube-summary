"""確認 pytest-socket 真的擋住推論主機，測試不會偷偷打真實模型。

2026-12-04 盲審發現：addopts 的白名單曾包含 192.168.88.3，
於是突變測試改壞程式時仍會真的連上推論主機，測試隔離形同虛設。

守的突變：把 192.168.88.3 加回 allow-hosts → 這條紅。
"""

import socket

import pytest
import pytest_socket


def test_inference_host_is_blocked():
    """192.168.88.3:1234 必須被擋下，不能讓測試打到真實模型。"""
    with pytest.raises(pytest_socket.SocketConnectBlockedError):
        socket.create_connection(("192.168.88.3", 1234), timeout=2)
