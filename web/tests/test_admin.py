"""Test web/admin.

run with::

   poetry run pytest web/tests/test_admin.py \
       --cov --cov-append --cov-branch --cov-report=term-missing --disable-warnings


   poetry run pytest web/tests/test_admin.py::test_online \
       --cov --cov-append --cov-branch  --cov-report=term-missing --disable-warnings


"""

from flask import url_for
from pytest import fixture

from web.extensions import db
from web.model import Task
from web.web import admin as admin_module

from .conftest import check_url, create_demo_task

# test homepage


def test_online(client_fixture: fixture) -> None:
    check_url(client_fixture, "/admin")

    # test with message
    page = check_url(client_fixture, "/admin?message=nice message", True)
    assert "nice message" in page


def test_get_installed_version_reads_project_version(tmp_path) -> None:
    pyproject = tmp_path / "pyproject.toml"
    pyproject.write_text('[project]\nversion = "9.9.9"\n', encoding="utf8")

    assert admin_module.get_installed_version(pyproject) == "9.9.9"


def test_pause(client_fixture: fixture) -> None:
    page = check_url(client_fixture, url_for("admin_bp.pause_scheduler"), True, method="post")
    assert "Failed to pause scheduler. Scheduler offline." in page


def test_resume(client_fixture: fixture) -> None:
    page = check_url(client_fixture, url_for("admin_bp.resume_scheduler"), True, method="post")
    assert "Failed to resume scheduler. Scheduler offline." in page


def test_kill(client_fixture: fixture) -> None:
    check_url(client_fixture, url_for("admin_bp.kill_scheduler"), True, method="post")


def test_reload_jobs(client_fixture: fixture) -> None:
    page = check_url(client_fixture, url_for("admin_bp.reschedule_tasks"), True, method="post")

    assert "Failed to remove jobs from scheduler. Scheduler offline." in page

    # add an enabled task and try again
    p_id, t_id = create_demo_task(db.session, 2021)
    Task.query.get(t_id).enabled = 1
    db.session.commit()

    page = check_url(client_fixture, url_for("admin_bp.reschedule_tasks"), True, method="post")

    assert "Failed to remove jobs from scheduler. Scheduler offline." in page


def test_reset_tasks(client_fixture: fixture) -> None:
    check_url(client_fixture, url_for("admin_bp.reset_tasks"), True, method="post")
