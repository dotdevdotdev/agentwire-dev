"""Tests for posture resolution (#729) and its configurable default.

Posture is the ONLY session axis, and every spawn shares one default regardless
of kind/topology: ``session.default_posture`` in config.yaml, bypass unless set.
Precedence: --posture, then the project's .agentwire.yml, then that default.
"""

from argparse import Namespace

import pytest
import yaml

from agentwire.config import load_config
from agentwire.config_cli import EDITABLE_KEYS
from agentwire.core import _resolve_posture_from_args, _resolve_posture_or_config
from agentwire.project_config import (
    ProjectConfig,
    load_project_config,
    save_project_config,
)


def _args(posture=None, **kw):
    return Namespace(posture=posture, bare=False, prompted=False, **kw)


@pytest.fixture
def set_default(_isolate_agentwire_home):
    """Write ``session.default_posture`` into this test's isolated config.yaml."""
    def write(value):
        (_isolate_agentwire_home / "config.yaml").write_text(
            yaml.safe_dump({"session": {"default_posture": value}})
        )
    return write


class TestResolvePostureFromArgs:
    def test_default_is_bypass(self):
        assert _resolve_posture_from_args(_args()) == ("bypass", None)

    def test_invalid_posture_errors(self):
        posture, err = _resolve_posture_from_args(_args("restricted"))
        assert posture is None
        assert err is not None


class TestConfiguredDefault:
    def test_applies_only_when_nothing_else_chose(self, set_default):
        set_default("auto")
        assert _resolve_posture_from_args(_args()) == ("auto", None)
        assert _resolve_posture_from_args(_args("bypass")) == ("bypass", None)
        assert _resolve_posture_or_config(_args(), None) == ("auto", None)
        assert _resolve_posture_or_config(_args(), ProjectConfig()) == ("auto", None)
        assert _resolve_posture_or_config(_args(), ProjectConfig(posture="prompted")) == ("prompted", None)

    def test_project_file_without_posture_inherits_it(self, set_default, tmp_path):
        """A project that never chose a posture must not be read, or saved, as bypass."""
        set_default("auto")
        assert save_project_config(ProjectConfig(voice="v"), tmp_path)
        assert "posture" not in yaml.safe_load((tmp_path / ".agentwire.yml").read_text())
        assert _resolve_posture_or_config(_args(), load_project_config(tmp_path)) == ("auto", None)

    def test_invalid_value_raises_instead_of_falling_back_to_bypass(self, set_default):
        accepted = []
        for value in ("atuo", "bare", "", True, None):
            set_default(value)
            try:
                load_config()
            except ValueError as e:
                assert "session.default_posture" in str(e)
            else:
                accepted.append(value)
        assert not accepted, accepted

    def test_agents_cannot_change_it_through_config_set(self):
        assert "session.default_posture" not in EDITABLE_KEYS
