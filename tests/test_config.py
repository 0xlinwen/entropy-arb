"""Config loading: example file, validation, CLI-selected markets.

Run:  python3 -m pytest tests/  (or  python3 tests/test_config.py)
"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from entropy_arb.config import ConfigError, load_config  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
EXAMPLE = os.path.join(ROOT, "config.example.yaml")
NO_ENV = os.path.join(tempfile.gettempdir(), "entropy-arb-no-such.env")


def write_tmp(text: str) -> str:
    f = tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False)
    f.write(text)
    f.close()
    return f.name


MINIMAL = """
thresholds:
  midline_bps: 5.0
  upper_bps: 4.0
  lower_bps: 3.0
"""


def load(yaml_text: str, symbol="SNDK", hedge="lighter-rh",
         overrides=None):
    return load_config(write_tmp(yaml_text), NO_ENV,
                       symbol=symbol, hedge_venue=hedge, overrides=overrides)


def test_example_config_loads():
    cfg = load_config(EXAMPLE, NO_ENV,
                      symbol="SNDK", hedge_venue="lighter-rh")
    assert cfg.symbol == "SNDK"
    assert cfg.entropy.kind == "hl" and cfg.entropy.hl_dex == "io"
    assert cfg.hedge_venue == "lighter-rh"
    assert cfg.hedge.kind == "lighter"
    assert cfg.hedge.lighter_profile.chain_id == 466324
    assert cfg.entropy.symbol == "SNDK" and cfg.hedge.symbol == "SNDK"
    assert cfg.recorder_enabled and cfg.recorder_csv
    assert cfg.recorder_rotate == "none"
    assert cfg.dashboard and cfg.log_file


def test_recorder_rotate_default_and_daily():
    assert load(MINIMAL).recorder_rotate == "none"
    cfg = load(MINIMAL + "\nrecorder:\n  rotate: daily\n")
    assert cfg.recorder_rotate == "daily"


def test_recorder_rotate_invalid_rejected():
    expect_error(MINIMAL + "\nrecorder:\n  rotate: hourly\n",
                 "recorder.rotate must be 'none' or 'daily'")


def test_minimal_defaults():
    cfg = load(MINIMAL, hedge="lighter")
    assert cfg.midline_bps == 5.0 and cfg.upper_bps == 4.0 and cfg.lower_bps == 3.0
    assert cfg.hedge.label == "LIGHTER"
    assert cfg.hedge.lighter_profile.chain_id == 304
    assert cfg.take_fraction == 0.5          # defaults kick in
    assert cfg.recorder_enabled is True


def test_tradexyz_hedge():
    cfg = load(MINIMAL, hedge="tradexyz")
    assert cfg.hedge.kind == "hl" and cfg.hedge.hl_dex == "xyz"
    assert cfg.hedge.label == "XYZ"


def expect_error(yaml_text: str, needle: str, **kw):
    try:
        load(yaml_text, **kw)
    except ConfigError as e:
        assert needle in str(e), f"{needle!r} not in {e}"
        return
    raise AssertionError(f"expected ConfigError containing {needle!r}")


def test_unknown_key_rejected():
    expect_error(MINIMAL + "\nthresholdz:\n  x: 1\n",
                 "unknown config key 'thresholdz'")
    expect_error(MINIMAL + "\nsizing:\n  take_fractionn: 0.5\n",
                 "sizing.take_fractionn")


def test_markets_no_longer_config_keys():
    # symbol / hedge_venue moved to --symbol / --hedge: leftovers in the
    # YAML must fail loudly, not silently override the flags
    expect_error("symbol: SNDK\n" + MINIMAL, "unknown config key 'symbol'")
    expect_error("hedge_venue: tradexyz\n" + MINIMAL,
                 "unknown config key 'hedge_venue'")


def test_bad_cli_markets():
    expect_error(MINIMAL, "--hedge", hedge="binance")
    expect_error(MINIMAL, "--symbol", symbol="")


def test_missing_thresholds():
    expect_error("recorder:\n  enabled: true\n", "thresholds.")


def test_nonpositive_band():
    expect_error("thresholds:\n"
                 "  midline_bps: 5\n  upper_bps: 0\n  lower_bps: 3\n",
                 "must be > 0")


def test_nonfinite_numbers_rejected():
    for raw in (".nan", ".inf", "-.inf"):
        expect_error("thresholds:\n"
                     "  midline_bps: 5\n"
                     f"  upper_bps: {raw}\n"
                     "  lower_bps: 3\n",
                     "must be a finite number")
    expect_error(MINIMAL + "\nentropy:\n  taker_fee_bps: .inf\n",
                 "must be a finite number")


def test_negative_fee_rejected():
    expect_error(MINIMAL + "\nentropy:\n  taker_fee_bps: -1\n",
                 "entropy.taker_fee_bps must be >= 0")
    expect_error(MINIMAL + "\nhedge:\n  taker_fee_bps: -0.5\n",
                 "hedge.taker_fee_bps must be >= 0")


def test_nonpositive_position_cap_rejected():
    expect_error(MINIMAL + "\nentropy:\n  max_position_usd: 0\n",
                 "entropy.max_position_usd must be > 0")
    expect_error(MINIMAL + "\nhedge:\n  max_position_usd: -5\n",
                 "hedge.max_position_usd must be > 0")


def test_nonpositive_staleness_rejected():
    expect_error(MINIMAL + "\nexecution:\n  staleness_sec: 0\n",
                 "execution.staleness_sec must be > 0")


def test_min_notional_exceeds_max_rejected():
    expect_error(MINIMAL + "\nsizing:\n"
                 "  max_order_notional_usd: 10\n"
                 "  min_order_notional_usd: 100\n",
                 "must not exceed max_order_notional_usd")


def test_set_overrides_by_schema_type():
    cfg = load(MINIMAL, overrides=[
        "thresholds.midline_bps=6",
        "thresholds.upper_bps=7.5",
        "entropy.taker_fee_bps=2",
        "entropy.max_orders_per_min=60",
        "recorder.enabled=false",
        "recorder.rotate=daily",
        "logging.level=debug",
    ])
    assert cfg.midline_bps == 6.0 and cfg.upper_bps == 7.5
    assert cfg.entropy.fee_bps == 2.0
    assert cfg.entropy.orders_per_min == 60
    assert cfg.recorder_enabled is False
    assert cfg.recorder_rotate == "daily"
    assert cfg.log_level == "DEBUG"


def test_set_multiple_stacked_last_wins():
    cfg = load(MINIMAL, overrides=["thresholds.upper_bps=7",
                                   "thresholds.upper_bps=9"])
    assert cfg.upper_bps == 9.0


def test_set_unknown_key_rejected():
    for item in ("thresholdz.upper_bps=8", "thresholds.upper_bpz=8"):
        expect_error(MINIMAL, item, overrides=[item])


def test_set_type_errors_rejected():
    for item in ("thresholds.upper_bps=abc",
                 "thresholds.upper_bps=nan",
                 "execution.max_consecutive_errors=1.5",
                 "recorder.enabled=yes"):
        expect_error(MINIMAL, item, overrides=[item])


def test_set_format_errors_rejected():
    for item in ("thresholds.upper_bps", "thresholds=8", "a.b.c=8", "=8"):
        expect_error(MINIMAL, item, overrides=[item])


def test_set_override_bounds_rejected():
    expect_error(MINIMAL, "must be > 0",
                 overrides=["thresholds.upper_bps=0"])
    expect_error(MINIMAL, "entropy.max_position_usd must be > 0",
                 overrides=["entropy.max_position_usd=0"])


def test_main_set_flag_parses_repeatedly():
    from main import build_parser
    args = build_parser().parse_args(
        ["--symbol", "SNDK", "--hedge", "lighter-rh",
         "--set", "thresholds.upper_bps=8",
         "--set", "recorder.enabled=false"])
    assert args.overrides == ["thresholds.upper_bps=8",
                              "recorder.enabled=false"]


def test_main_set_reaches_config_load():
    # an out-of-range override must fail in config loading (exit 2), before
    # any engine or venue is started
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "main.py"), "--record-only",
         "--symbol", "SNDK", "--hedge", "lighter-rh",
         "--config", write_tmp(MINIMAL), "--env-file", NO_ENV,
         "--set", "thresholds.upper_bps=0"],
        capture_output=True, text=True, cwd=ROOT)
    assert proc.returncode == 2, proc.stderr
    assert "must be > 0" in proc.stderr


def test_invalid_env_int_rejected():
    os.environ["LIGHTER_ACCOUNT_INDEX"] = "abc"
    try:
        expect_error(MINIMAL, "LIGHTER_ACCOUNT_INDEX must be an integer",
                     hedge="lighter")
    finally:
        del os.environ["LIGHTER_ACCOUNT_INDEX"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"{name:40s} OK")
