"""Tests for setup.py (interactive wizard)."""

import json
import subprocess
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from github import GithubException

import setup


# ── fixtures ──────────────────────────────────────────────────────────


def _make_contributor(login: str, contributions: int):
    return types.SimpleNamespace(login=login, contributions=contributions)


def _make_repo(name: str, contributors: list | None = None):
    repo = MagicMock()
    repo.name = name
    if contributors is not None:
        repo.get_contributors.return_value = contributors
    return repo


# ── parse_selection tests ─────────────────────────────────────────────


class TestParseSelection:
    def test_all_returns_all_indices(self):
        assert setup.parse_selection("all", 5) == [0, 1, 2, 3, 4]

    def test_all_case_insensitive(self):
        assert setup.parse_selection("ALL", 3) == [0, 1, 2]
        assert setup.parse_selection("  All  ", 3) == [0, 1, 2]

    def test_single_number(self):
        assert setup.parse_selection("3", 5) == [2]

    def test_comma_separated(self):
        assert setup.parse_selection("1,3,5", 5) == [0, 2, 4]

    def test_comma_separated_with_spaces(self):
        assert setup.parse_selection(" 1 , 3 , 5 ", 5) == [0, 2, 4]

    def test_deduplicates(self):
        assert setup.parse_selection("2,2,3", 5) == [1, 2]

    def test_sorts_result(self):
        assert setup.parse_selection("5,1,3", 5) == [0, 2, 4]

    def test_out_of_range_raises(self):
        with pytest.raises(ValueError, match="out of range"):
            setup.parse_selection("6", 5)

    def test_zero_raises(self):
        with pytest.raises(ValueError, match="out of range"):
            setup.parse_selection("0", 5)

    def test_negative_raises(self):
        with pytest.raises(ValueError):
            setup.parse_selection("-1", 5)

    def test_empty_raises(self):
        with pytest.raises(ValueError, match="No contributors selected"):
            setup.parse_selection("", 5)

    def test_non_numeric_raises(self):
        with pytest.raises(ValueError):
            setup.parse_selection("abc", 5)


# ── write_config tests ───────────────────────────────────────────────


class TestWriteConfig:
    def test_writes_valid_json(self, tmp_path):
        config = {
            "org": "acme",
            "users": ["alice", "bob"],
            "output_dir": "acme-contributions",
            "max_reviews": 200,
            "max_issues": 200,
            "max_authored_prs": 50,
            "concurrency": 4,
        }
        path = tmp_path / "persona-config.json"
        result = setup.write_config(path, config)

        assert result == path
        assert path.exists()
        loaded = json.loads(path.read_text())
        assert loaded == config

    def test_overwrites_existing(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text('{"old": true}')

        setup.write_config(path, {"org": "new"})
        loaded = json.loads(path.read_text())
        assert loaded == {"org": "new"}


# ── prompt_with_default tests ────────────────────────────────────────


class TestPromptWithDefault:
    def test_returns_default_on_empty_input(self):
        with patch("builtins.input", return_value=""):
            result = setup.prompt_with_default("Max repos", 50, int)
        assert result == 50

    def test_returns_user_value(self):
        with patch("builtins.input", return_value="100"):
            result = setup.prompt_with_default("Max repos", 50, int)
        assert result == 100

    def test_string_default(self):
        with patch("builtins.input", return_value=""):
            result = setup.prompt_with_default("Dir", "my-dir")
        assert result == "my-dir"

    def test_string_override(self):
        with patch("builtins.input", return_value="other-dir"):
            result = setup.prompt_with_default("Dir", "my-dir")
        assert result == "other-dir"


# ── prompt_token tests ───────────────────────────────────────────────


class TestPromptToken:
    def test_reads_from_env(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_from_env")
        assert setup.prompt_token() == "ghp_from_env"

    def test_prompts_when_env_missing(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        with patch("setup.getpass.getpass", return_value="ghp_typed"):
            assert setup.prompt_token() == "ghp_typed"

    def test_exits_on_empty_input(self, monkeypatch):
        monkeypatch.delenv("GITHUB_TOKEN", raising=False)
        with patch("setup.getpass.getpass", return_value=""):
            with pytest.raises(SystemExit):
                setup.prompt_token()


# ── infer_remote_info tests ───────────────────────────────────────────


class TestInferRemoteInfo:
    def test_ssh_url(self):
        with patch("setup.subprocess.check_output",
                    return_value="git@github.com:acme-corp/some-repo.git\n"):
            assert setup.infer_remote_info() == ("acme-corp", "some-repo")

    def test_https_url(self):
        with patch("setup.subprocess.check_output",
                    return_value="https://github.com/my-org/repo.git\n"):
            assert setup.infer_remote_info() == ("my-org", "repo")

    def test_https_url_no_dotgit(self):
        with patch("setup.subprocess.check_output",
                    return_value="https://github.com/my-org/repo\n"):
            assert setup.infer_remote_info() == ("my-org", "repo")

    def test_returns_none_pair_on_git_failure(self):
        with patch("setup.subprocess.check_output",
                    side_effect=subprocess.CalledProcessError(1, "git")):
            assert setup.infer_remote_info() == (None, None)

    def test_returns_none_pair_when_git_not_found(self):
        with patch("setup.subprocess.check_output",
                    side_effect=FileNotFoundError):
            assert setup.infer_remote_info() == (None, None)

    def test_returns_none_pair_on_unparseable_url(self):
        with patch("setup.subprocess.check_output",
                    return_value="https://gitlab.com/foo/bar.git\n"):
            assert setup.infer_remote_info() == (None, None)


# ── discover_top_contributors tests ──────────────────────────────────


class TestDiscoverTopContributors:
    def _mock_github(self, repo_map: dict[str, list]):
        """Create a mock Github where get_repo returns repos with contributors.

        *repo_map* maps "org/repo" full names to contributor lists.
        """
        g = MagicMock()

        def _get_repo(full_name):
            repo = MagicMock()
            repo.name = full_name.split("/")[-1]
            repo.get_contributors.return_value = repo_map[full_name]
            return repo

        g.get_repo.side_effect = _get_repo
        return g

    def test_aggregates_across_repos(self):
        g = self._mock_github({
            "testorg/repo1": [
                _make_contributor("alice", 50),
                _make_contributor("bob", 30),
            ],
            "testorg/repo2": [
                _make_contributor("alice", 20),
                _make_contributor("carol", 40),
            ],
        })

        result = setup.discover_top_contributors(
            g, "testorg", ["repo1", "repo2"], top=10
        )

        result_dict = dict(result)
        assert result_dict["alice"] == 70
        assert result_dict["bob"] == 30
        assert result_dict["carol"] == 40

    def test_respects_top_limit(self):
        contributors = [
            _make_contributor(f"user{i}", 100 - i) for i in range(20)
        ]
        g = self._mock_github({"testorg/repo1": contributors})

        result = setup.discover_top_contributors(
            g, "testorg", ["repo1"], top=3
        )

        assert len(result) == 3

    def test_skips_forbidden_repos(self):
        g = MagicMock()

        def _get_repo(full_name):
            if full_name == "testorg/private":
                raise GithubException(403, {}, headers={})
            repo = MagicMock()
            repo.get_contributors.return_value = [
                _make_contributor("alice", 10)
            ]
            return repo

        g.get_repo.side_effect = _get_repo

        result = setup.discover_top_contributors(
            g, "testorg", ["public", "private"], top=10
        )

        assert dict(result) == {"alice": 10}

    def test_returns_sorted_by_count(self):
        g = self._mock_github({
            "testorg/repo1": [
                _make_contributor("low", 5),
                _make_contributor("high", 100),
                _make_contributor("mid", 50),
            ],
        })

        result = setup.discover_top_contributors(
            g, "testorg", ["repo1"], top=10
        )

        logins = [login for login, _ in result]
        assert logins == ["high", "mid", "low"]


# ── run_wizard / main integration tests ──────────────────────────────


class TestRunWizard:
    def test_produces_expected_config(self, tmp_path, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
        monkeypatch.chdir(tmp_path)

        contributors = [("alice", 100), ("bob", 50), ("carol", 30)]

        input_values = [
            "testorg",          # org (no git-inferred default)
            "my-repo",          # additional repos (no default repo)
            "1,3",              # select contributors
            "",                 # max_reviews (default 0 = all)
            "100",              # max_issues
            "",                 # max_authored_prs (default 0 = all)
            "",                 # concurrency (default 4)
            "",                 # output_dir (default testorg-contributions)
        ]

        with (
            patch("setup.Github"),
            patch.object(setup, "infer_remote_info", return_value=(None, None)),
            patch.object(
                setup, "discover_top_contributors", return_value=contributors
            ),
            patch("builtins.input", side_effect=input_values),
        ):
            config = setup.run_wizard()

        assert config["org"] == "testorg"
        assert config["users"] == ["alice", "carol"]
        assert config["max_reviews"] == 0
        assert config["max_issues"] == 100
        assert config["max_authored_prs"] == 0
        assert config["concurrency"] == 4
        assert config["output_dir"] == "testorg-contributions"

    def test_uses_inferred_org_and_repo(self, tmp_path, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
        monkeypatch.chdir(tmp_path)

        contributors = [("alice", 100)]

        input_values = [
            "",             # org -- accept inferred default "inferred-org"
            "extra-repo",   # additional repos
            "all",          # select contributors
            "",             # max_reviews
            "",             # max_issues
            "",             # max_authored_prs
            "",             # concurrency
            "",             # output_dir
        ]

        with (
            patch("setup.Github"),
            patch.object(
                setup, "infer_remote_info",
                return_value=("inferred-org", "my-repo"),
            ),
            patch.object(
                setup, "discover_top_contributors", return_value=contributors
            ) as mock_discover,
            patch("builtins.input", side_effect=input_values),
        ):
            config = setup.run_wizard()

        assert config["org"] == "inferred-org"
        assert config["output_dir"] == "inferred-org-contributions"
        call_repos = mock_discover.call_args[0][2]
        assert call_repos == ["my-repo", "extra-repo"]

    def test_inferred_repo_used_when_no_extra(self, tmp_path, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
        monkeypatch.chdir(tmp_path)

        contributors = [("alice", 100)]

        input_values = [
            "",         # org -- accept default
            "",         # additional repos -- none
            "all",      # select contributors
            "",         # max_reviews
            "",         # max_issues
            "",         # max_authored_prs
            "",         # concurrency
            "",         # output_dir
        ]

        with (
            patch("setup.Github"),
            patch.object(
                setup, "infer_remote_info",
                return_value=("my-org", "my-repo"),
            ),
            patch.object(
                setup, "discover_top_contributors", return_value=contributors
            ) as mock_discover,
            patch("builtins.input", side_effect=input_values),
        ):
            config = setup.run_wizard()

        call_repos = mock_discover.call_args[0][2]
        assert call_repos == ["my-repo"]
        assert config["org"] == "my-org"

    def test_main_writes_config_file(self, tmp_path, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")
        monkeypatch.chdir(tmp_path)

        contributors = [("alice", 100)]

        input_values = [
            "testorg",      # org
            "some-repo",    # additional repos (no inferred repo)
            "all",          # select contributors
            "",             # max_reviews
            "",             # max_issues
            "",             # max_authored_prs
            "",             # concurrency
            "",             # output_dir
        ]

        with (
            patch("setup.Github"),
            patch.object(setup, "infer_remote_info", return_value=(None, None)),
            patch.object(
                setup, "discover_top_contributors", return_value=contributors
            ),
            patch("builtins.input", side_effect=input_values),
        ):
            setup.main()

        config_path = tmp_path / "persona-config.json"
        assert config_path.exists()
        loaded = json.loads(config_path.read_text())
        assert loaded["org"] == "testorg"
        assert loaded["users"] == ["alice"]

    def test_exits_when_no_contributors(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")

        with (
            patch("setup.Github"),
            patch.object(setup, "infer_remote_info", return_value=(None, None)),
            patch.object(
                setup, "discover_top_contributors", return_value=[]
            ),
            patch("builtins.input", side_effect=["testorg", "repo1", ""]),
            pytest.raises(SystemExit),
        ):
            setup.run_wizard()

    def test_exits_when_org_empty(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")

        with (
            patch.object(setup, "infer_remote_info", return_value=(None, None)),
            patch("builtins.input", return_value=""),
            pytest.raises(SystemExit),
        ):
            setup.run_wizard()

    def test_exits_when_no_repos(self, monkeypatch):
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test")

        input_values = [
            "testorg",  # org
            "",         # additional repos -- none, and no inferred repo
        ]

        with (
            patch.object(setup, "infer_remote_info", return_value=(None, None)),
            patch("builtins.input", side_effect=input_values),
            pytest.raises(SystemExit),
        ):
            setup.run_wizard()
