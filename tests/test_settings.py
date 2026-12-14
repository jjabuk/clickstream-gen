from datetime import date
from pathlib import Path

import pytest

from clickstream_gen.__main__ import main
from clickstream_gen.config import GeneratorConfig
from clickstream_gen.files import write_days
from clickstream_gen.settings import load_settings, parse_settings

REPO = Path(__file__).parent.parent


def test_the_shipped_file_is_valid() -> None:
    """Only valid: it is there to be edited, so its values are not pinned."""
    settings = load_settings(REPO / "clickstream.yaml")
    assert settings.first is not None and settings.last is not None


def test_missing_keys_keep_their_defaults() -> None:
    settings = parse_settings({"duplicate_rate": 0.05})
    assert settings.config.duplicate_rate == 0.05
    assert settings.config.late_rate == GeneratorConfig.late_rate
    assert settings.first is None and settings.last is None
    assert parse_settings(None).config == GeneratorConfig()


def test_yaml_types_become_the_field_types(tmp_path: Path) -> None:
    path = tmp_path / "s.yaml"
    path.write_text(
        "from: 2026-02-01\nto: 2026-02-03\nlate_rate: 0\nutm_start: 2026-01-15\n"
        "utm_campaigns: [a, b]\n"
    )
    settings = load_settings(path)
    assert settings.first == date(2026, 2, 1) and settings.last == date(2026, 2, 3)
    assert settings.config.late_rate == 0.0 and isinstance(settings.config.late_rate, float)
    assert settings.config.utm_start == date(2026, 1, 15)
    assert settings.config.utm_campaigns == ("a", "b")


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"duplicate_rat": 0.1}, "unknown settings: duplicate_rat"),
        ({"bot_sessions_per_day": 1.5}, "bot_sessions_per_day must be int"),
        ({"bot_sessions_per_day": True}, "bot_sessions_per_day must be int"),
        ({"late_rate": "high"}, "late_rate must be float"),
        ({"utm_start": "soon"}, "utm_start must be a date"),
        ({"utm_campaigns": [1, 2]}, "utm_campaigns must be a list of strings"),
        ({"from": "2026-02-30"}, "from must be a date"),
        ({"late_rate": 1.5}, "late_rate must be within"),
    ],
)
def test_a_wrong_setting_is_an_error(data: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_settings(data)


def test_the_error_names_the_file(tmp_path: Path) -> None:
    path = tmp_path / "s.yaml"
    path.write_text("seeed: 1\n")
    with pytest.raises(ValueError, match=r"s\.yaml: unknown settings: seeed"):
        load_settings(path)


def test_flags_win_over_the_file(tmp_path: Path) -> None:
    path = tmp_path / "s.yaml"
    path.write_text("from: 2026-02-01\nto: 2026-02-28\nseed: 1\nbot_sessions_per_day: 0\n")
    out = tmp_path / "out"
    main(["--config", str(path), "--to", "2026-02-01", "--seed", "2", "--out", str(out)])
    assert [p.name for p in (out / "clickstream").iterdir()] == ["dt=2026-02-01"]

    same = tmp_path / "same"
    config = GeneratorConfig(seed=2, bot_sessions_per_day=0)
    write_days(config, date(2026, 2, 1), date(2026, 2, 1), same)
    events = "clickstream/dt=2026-02-01/events.jsonl"
    assert (out / events).read_bytes() == (same / events).read_bytes()


def test_a_range_is_required(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main(["--out", str(tmp_path)])
