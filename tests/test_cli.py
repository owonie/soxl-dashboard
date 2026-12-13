import pandas as pd
import pytest

from soxl_dash import cli
from tests.data.fakes import FakeSource, NoSleep, month_bars
from tests.data.test_audit import SPLIT, build

SECRET = "TOPSECRET-value-123"
NOW = pd.Timestamp("2026-04-01 12:00", tz="UTC")


def write_settings(tmp_path, data_dir):
    p = tmp_path / "settings.toml"
    p.write_text(
        f'[general]\nsymbols = ["SOXL", "SOXS"]\ndata_dir = "{data_dir}"\nhistory_start = "2016-01-01"\n'
        f"[alpaca]\nrequests_per_minute = 120\nsip_delay_minutes = 16\nrefetch_days = 3\nmax_retries = 5\n"
        f'[audit]\n[[audit.expected_reverse_splits]]\nsymbol = "SOXS"\ndate = "{SPLIT}"\nratio = 20\n'
    )
    return p


class Capture:
    def __init__(self):
        self.lines: list[str] = []

    def __call__(self, text=""):
        self.lines.append(str(text))

    @property
    def text(self):
        return "\n".join(self.lines)


def run_cli(argv, tmp_path, data_dir=None, env=None, env_text=None, factory=None, now=NOW):
    out, err = Capture(), Capture()
    env_path = tmp_path / ".env"
    if env_text is not None:
        env_path.write_text(env_text)
    code = cli.main(
        argv,
        settings_path=write_settings(tmp_path, data_dir or (tmp_path / "data")),
        env_path=env_path,
        gates_dir=tmp_path / "gates",
        source_factory=factory or (lambda cred, settings: FakeSource()),
        now=now,
        environ=env or {},
        out=out,
        err=err,
        sleep=NoSleep(),
    )
    return code, out, err


# ---- audit -------------------------------------------------------------------

def test_audit_runs_without_keys_and_writes_gate_file(tmp_path):
    build(tmp_path / "data")
    code, out, err = run_cli(["audit"], tmp_path)
    assert code == 0, err.text + out.text
    files = list((tmp_path / "gates").glob("gate1-*.md"))
    assert [f.name for f in files] == ["gate1-2026-04-01.md"]
    md = files[0].read_text()
    assert "봉인 구간(2026-01~2026-12) 포함" in md
    assert "거래일 누락" in out.text and "통과" in out.text


def test_audit_failure_returns_nonzero_and_still_writes_report(tmp_path):
    build(tmp_path / "data", anti=False)
    code, out, err = run_cli(["audit"], tmp_path)
    assert code == 1
    assert (tmp_path / "gates" / "gate1-2026-04-01.md").exists()
    assert "실패" in out.text


def test_audit_without_data_explains(tmp_path):
    code, out, err = run_cli(["audit"], tmp_path)
    assert code == 1 and "backfill" in err.text


# ---- 설정과 키 ------------------------------------------------------------------

def test_missing_settings_points_to_example(tmp_path):
    out, err = Capture(), Capture()
    code = cli.main(["audit"], settings_path=tmp_path / "nope.toml", env_path=tmp_path / ".env", environ={},
                    out=out, err=err, now=NOW)
    assert code == 1 and "settings.example.toml" in err.text


@pytest.mark.parametrize("cmd", [["backfill", "--start", "2026-09-01"], ["update"]])
def test_network_commands_require_keys_and_name_only_variables(tmp_path, cmd):
    code, out, err = run_cli(cmd, tmp_path, env_text="APCA_API_KEY_ID=onlyid\n")
    assert code == 1
    assert "APCA_API_SECRET_KEY" in err.text
    assert "onlyid" not in err.text + out.text


def test_backfill_runs_with_keys_and_never_prints_them(tmp_path):
    env = {"APCA_API_KEY_ID": "kid-xyz", "APCA_API_SECRET_KEY": SECRET}
    src = FakeSource(bars={"SOXL": month_bars(0, ["2026-10-15"]), "SOXS": month_bars(9, ["2026-10-15"])})
    code, out, err = run_cli(["backfill", "--start", "2026-10-01"], tmp_path, env=env, factory=lambda c, s: src)
    assert code == 0, err.text
    assert SECRET not in out.text + err.text and "kid-xyz" not in out.text + err.text
    assert "SOXL" in out.text


def test_unexpected_error_message_does_not_leak_secret(tmp_path):
    env = {"APCA_API_KEY_ID": "kid-xyz", "APCA_API_SECRET_KEY": SECRET}

    def factory(cred, settings):
        raise RuntimeError(f"auth failed for {SECRET}")

    code, out, err = run_cli(["update"], tmp_path, env=env, factory=factory)
    assert code == 1
    assert SECRET not in out.text + err.text
    assert "RuntimeError" in err.text


def test_update_without_history_asks_for_backfill(tmp_path):
    env = {"APCA_API_KEY_ID": "a", "APCA_API_SECRET_KEY": "b"}
    code, out, err = run_cli(["update"], tmp_path, env=env)
    assert code == 1 and "backfill" in err.text


def test_unknown_command_exits_nonzero(tmp_path):
    with pytest.raises(SystemExit) as ei:
        run_cli(["build-stats"], tmp_path)
    assert ei.value.code != 0
