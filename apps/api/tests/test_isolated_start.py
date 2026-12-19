import subprocess

import pytest

from scripts import isolated_check as isolated

BIND = 'could not bind IPv4 address "127.0.0.1": Permission denied\ncould not create any TCP/IP sockets'


@pytest.mark.parametrize("fault, attempts", [("recover", 2), ("busy", 3), ("other", 1), ("alive", 1)])
def test_retry_only_failed_local_binds(monkeypatch, tmp_path, fault, attempts):
    data = tmp_path / "data"
    data.mkdir()
    logs = []

    def start(cmd, **kwargs):
        assert cmd[:3] == ["example", "start", "-l"]
        logs.append(cmd[-1])
        if fault == "recover" and len(logs) == 2:
            return
        cmd[-1].write_text("invalid settings" if fault == "other" else BIND, encoding="utf8")
        if fault == "alive":
            (data / "postmaster.pid").write_text("111")
        raise subprocess.CalledProcessError(1, cmd)

    monkeypatch.setattr(isolated, "free_port", iter([55001, 55002, 55003]).__next__)
    monkeypatch.setattr(isolated.subprocess, "run", start)
    if fault == "recover":
        assert isolated._start_postgres(["example"], data, {}) == 55002
    else:
        with pytest.raises(subprocess.CalledProcessError):
            isolated._start_postgres(["example"], data, {})
    assert len(set(logs)) == len(logs) == attempts
    conf = (data / "postgresql.conf").read_text()
    assert conf.count("listen_addresses = '127.0.0.1'") == attempts
    assert f"port = {55000 + attempts}" in conf
