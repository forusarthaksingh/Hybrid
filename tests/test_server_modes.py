"""
Unit tests for server boot modes (--test, --prod, and default production mode).
"""

import pytest
from app import parse_args, create_app
from config import Config, TestConfig


def test_default_mode_is_production():
    """Verify that when no flags are supplied, the mode defaults to production."""
    args = parse_args([])
    assert args.mode == "prod"
    assert args.port == 80


def test_prod_flag():
    """Verify that --prod and -p explicitly select production mode."""
    args_long = parse_args(["--prod"])
    assert args_long.mode == "prod"

    args_short = parse_args(["-p"])
    assert args_short.mode == "prod"


def test_test_flag():
    """Verify that --test and -t select testing mode."""
    args_long = parse_args(["--test"])
    assert args_long.mode == "test"

    args_short = parse_args(["-t"])
    assert args_short.mode == "test"


def test_custom_port_flag():
    """Verify that custom port arguments work with both modes."""
    args_prod = parse_args(["--prod", "--port", "8080"])
    assert args_prod.mode == "prod"
    assert args_prod.port == 8080

    args_test = parse_args(["--test", "--port", "5000"])
    assert args_test.mode == "test"
    assert args_test.port == 5000


def test_create_app_debug_flag():
    """Verify that create_app respects explicit debug=True and debug=False."""
    app_test = create_app(debug=True)
    assert app_test.config["DEBUG"] is True

    app_prod = create_app(debug=False)
    assert app_prod.config["DEBUG"] is False


def test_create_app_default_is_debug_disabled():
    """Verify that create_app() default instance has debug disabled."""
    app = create_app()
    assert app.config["DEBUG"] is False
