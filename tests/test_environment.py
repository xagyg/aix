"""OS and shell detection, and that the model is told about them."""

from aix import environment
from aix.environment import Environment, detect
from aix.model.claude import system_prompt


def test_detects_this_machine():
    env = environment.current()
    assert env is environment.current()  # detected once
    assert env.os_name and env.machine and env.shell
    assert env.for_model() in system_prompt()


def test_windows_gets_cmd(monkeypatch):
    monkeypatch.setenv("COMSPEC", r"C:\Windows\system32\cmd.exe")
    env = detect(system="Windows", os_kind="nt")
    assert env.os_name.startswith("Windows") and env.shell == "cmd.exe"
    assert "not ls, cat, cp, mv, rm" in env.for_model()


def test_linux_and_macos_get_sh():
    for system, prefix in (("Linux", "Linux"), ("Darwin", "macOS")):
        env = detect(system=system, os_kind="posix")
        assert env.os_name.startswith(prefix) and env.shell == "/bin/sh"
        assert "POSIX shell" in env.for_model()


def test_banner_and_prompt_text():
    env = Environment("Linux 6.8 (Ubuntu 24.04)", "x86_64", "/bin/sh")
    assert env.summary() == "Linux 6.8 (Ubuntu 24.04) on x86_64, shell /bin/sh"
    assert env.for_model().startswith("Environment: Linux 6.8 (Ubuntu 24.04) (x86_64). The shell tool runs /bin/sh")
