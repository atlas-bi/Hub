import re
import sys
from pathlib import Path

import pytest
from flask import current_app, url_for
from pytest import fixture

from web import db
from web.model import Connection, ConnectionSftp, Project, ProjectParam, Task, TaskFile, TaskLog
from web.web.reveal import mask_connection_string

from .conftest import create_demo_task

sys.path.append(str(Path(__file__).parents[2]) + "/scripts")
from scripts.crypto import em_encrypt

FAKE_VALUE = "not-a-real-value"

STATE_CHANGING = {
    "admin_bp.reschedule_tasks",
    "admin_bp.reset_tasks",
    "admin_bp.pause_scheduler",
    "admin_bp.resume_scheduler",
    "admin_bp.kill_scheduler",
    "connection_bp.delete_connection",
    "connection_bp.delete_connection_sftp",
    "connection_bp.delete_connection_ssh",
    "connection_bp.delete_connection_smb",
    "connection_bp.delete_connection_ftp",
    "connection_bp.delete_connection_gpg",
    "connection_bp.delete_connection_database",
    "dashboard_bp.dash_orphans_delete",
    "dashboard_bp.dash_errored_run",
    "dashboard_bp.dash_scheduled_run",
    "dashboard_bp.dash_scheduled_disable",
    "project_bp.delete_project",
    "project_bp.disable_all_project_tasks",
    "project_bp.duplicate_project",
    "project_bp.enable_all_project_tasks",
    "project_bp.run_all_project_tasks",
    "task_bp.refresh_cache",
    "task_controls_bp.run_task",
    "task_controls_bp.schedule_task",
    "task_controls_bp.enable_task",
    "task_controls_bp.disable_task",
    "task_controls_bp.duplicate_task",
    "task_controls_bp.delete_task",
    "task_controls_bp.task_endretry",
    "task_controls_bp.reset_task",
    "task_files_bp.one_task_file_send_sftp",
    "task_files_bp.one_task_file_send_ftp",
    "task_files_bp.one_task_file_send_smb",
    "task_files_bp.one_task_file_send_email",
}


def _sftp_with_secrets() -> ConnectionSftp:
    key = current_app.config["PASS_KEY"]
    connection = Connection(name="Secret org")  # type: ignore[call-arg]
    db.session.add(connection)
    db.session.commit()
    sftp = ConnectionSftp(  # type: ignore[call-arg]
        connection_id=connection.id,
        name="Secret sftp",
        address="sftp.example",
        username="reader",
        password=em_encrypt("hunter2-secret", key),
        key=em_encrypt("PRIVATE-KEY-BODY", key),
    )
    db.session.add(sftp)
    db.session.commit()
    return sftp


def test_state_changing_routes_only_accept_post(client_fixture: fixture) -> None:
    app = current_app
    found = {
        rule.endpoint: rule.methods
        for rule in app.url_map.iter_rules()
        if rule.endpoint in STATE_CHANGING
    }
    assert set(found) == STATE_CHANGING
    for endpoint, methods in found.items():
        assert "GET" not in methods, endpoint
        assert "POST" in methods, endpoint


def test_get_on_state_changing_route_is_rejected(client_fixture: fixture) -> None:
    _, task_id = create_demo_task(db.session)
    response = client_fixture.get(url_for("task_controls_bp.delete_task", task_id=task_id))
    assert response.status_code == 405
    response = client_fixture.get(url_for("admin_bp.kill_scheduler"))
    assert response.status_code == 405


def test_post_without_csrf_token_is_rejected(client_fixture: fixture) -> None:
    _, task_id = create_demo_task(db.session)
    page = client_fixture.get(url_for("task_bp.one_task", task_id=task_id)).get_data(as_text=True)
    token = re.search(r'<meta name="csrf-token" content="([^"]+)"', page).group(1)  # type: ignore[union-attr]

    current_app.config["WTF_CSRF_ENABLED"] = True
    try:
        response = client_fixture.post(url_for("task_controls_bp.delete_task", task_id=task_id))
        assert response.status_code == 400

        response = client_fixture.post(
            url_for("task_controls_bp.delete_task", task_id=task_id),
            headers={"X-CSRFToken": token},
        )
        assert response.status_code == 302
    finally:
        current_app.config["WTF_CSRF_ENABLED"] = False


def test_connection_page_does_not_contain_secrets(client_fixture: fixture) -> None:
    sftp = _sftp_with_secrets()
    page = client_fixture.get(
        url_for("connection_bp.one_connection", connection_id=sftp.connection_id)
    )
    html = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "hunter2-secret" not in html
    assert "PRIVATE-KEY-BODY" not in html
    assert url_for("reveal_bp.reveal", kind="sftp", item_id=sftp.id, field="password") in html


def test_reveal_returns_secret_without_caching_and_logs_it(client_fixture: fixture) -> None:
    sftp = _sftp_with_secrets()
    response = client_fixture.post(
        url_for("reveal_bp.reveal", kind="sftp", item_id=sftp.id, field="password"),
        data={"action": "reveal"},
    )
    assert response.status_code == 200
    assert response.get_json() == {"value": "hunter2-secret"}
    assert response.headers["Cache-Control"] == "no-store"

    response = client_fixture.post(
        url_for("reveal_bp.reveal", kind="sftp", item_id=sftp.id, field="key"),
        data={"action": "copy"},
    )
    assert response.get_json() == {"value": "PRIVATE-KEY-BODY"}

    messages = [log.message for log in TaskLog.query.filter_by(status_id=7).all()]
    assert any("Revealed password for SFTP connection Secret sftp" in m for m in messages)
    assert any("Copied key for SFTP connection Secret sftp" in m for m in messages)
    assert not any("hunter2-secret" in m or "PRIVATE-KEY-BODY" in m for m in messages)


@pytest.mark.parametrize(
    ("kind", "field", "action", "status"),
    [
        ("sftp", "username", "reveal", 404),
        ("nope", "password", "reveal", 404),
        ("sftp", "password", "print", 400),
    ],
)
def test_reveal_rejects_unknown_requests(
    client_fixture: fixture, kind: str, field: str, action: str, status: int
) -> None:
    sftp = _sftp_with_secrets()
    response = client_fixture.post(f"/secret/{kind}/{sftp.id}/{field}", data={"action": action})
    assert response.status_code == status


def test_reveal_requires_post_and_an_existing_item(client_fixture: fixture) -> None:
    sftp = _sftp_with_secrets()
    url = url_for("reveal_bp.reveal", kind="sftp", item_id=sftp.id, field="password")
    assert client_fixture.get(url).status_code == 405
    missing = url_for("reveal_bp.reveal", kind="sftp", item_id=999999, field="password")
    assert client_fixture.post(missing).status_code == 404


def test_project_page_masks_sensitive_parameters(client_fixture: fixture) -> None:
    project_id, _ = create_demo_task(db.session)
    key = current_app.config["PASS_KEY"]
    sensitive = ProjectParam(  # type: ignore[call-arg]
        key="api_token",
        value=em_encrypt("token-value-123", key),
        sensitive=1,
        project_id=project_id,
    )
    plain = ProjectParam(  # type: ignore[call-arg]
        key="env", value=em_encrypt("prod-value", key), sensitive=0, project_id=project_id
    )
    db.session.add_all([sensitive, plain])
    db.session.commit()

    html = client_fixture.get(url_for("project_bp.one_project", project_id=project_id)).get_data(
        as_text=True
    )
    assert "token-value-123" not in html
    assert "prod-value" in html

    response = client_fixture.post(
        url_for("reveal_bp.reveal", kind="project_param", item_id=sensitive.id, field="value")
    )
    assert response.get_json() == {"value": "token-value-123"}


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        (
            f"host=db dbname=x user=reader password={FAKE_VALUE}",
            "host=db dbname=x user=reader password=********",
        ),
        (
            f"SERVER=db;DATABASE=x;UID=u;PWD={FAKE_VALUE};Encrypt=yes",
            "SERVER=db;DATABASE=x;UID=u;PWD=********;Encrypt=yes",
        ),
        (f"postgresql://reader:{FAKE_VALUE}@db:5432/x", "postgresql://reader:********@db:5432/x"),
        ("host=db user=reader", "host=db user=reader"),
        ("", ""),
    ],
)
def test_mask_connection_string(raw: str, masked: str) -> None:
    assert mask_connection_string(raw) == masked


def test_duplicate_project_by_post(client_fixture: fixture) -> None:
    project_id, task_id = create_demo_task(db.session)
    db.session.add(ProjectParam(key="env", value="prod", sensitive=0, project_id=project_id))  # type: ignore[call-arg]
    db.session.commit()
    original = db.session.get(Project, project_id)

    response = client_fixture.post(url_for("project_bp.duplicate_project", project_id=project_id))

    copy = Project.query.filter_by(name=f"{original.name} - Duplicated").one()
    assert response.status_code == 302
    assert response.location.endswith(url_for("project_bp.one_project", project_id=copy.id))
    assert [p.key for p in ProjectParam.query.filter_by(project_id=copy.id)] == ["env"]
    copied_tasks = Task.query.filter_by(project_id=copy.id).all()
    assert len(copied_tasks) == 1
    assert copied_tasks[0].id != task_id
    assert copied_tasks[0].enabled == 0


def test_refresh_cache_by_post(client_fixture: fixture, monkeypatch: pytest.MonkeyPatch) -> None:
    _, task_id = create_demo_task(db.session)
    calls = []
    monkeypatch.setattr("web.web.task.submit_executor", lambda *args: calls.append(args))

    response = client_fixture.post(url_for("task_bp.refresh_cache", task_id=task_id))

    assert response.status_code == 302
    assert response.location.endswith(url_for("task_bp.one_task", task_id=task_id))
    assert calls == [("refresh_cache", str(task_id))]


class _RunnerResponse:
    def __init__(self, body: dict) -> None:
        self.body = body

    def json(self) -> dict:
        return self.body


SEND_ROUTES = [
    ("one_task_file_send_sftp", "/send_sftp/{job}/{file}", "SFTP server"),
    ("one_task_file_send_ftp", "/send_ftp/{task}/{job}/{file}", "FTP server"),
    ("one_task_file_send_smb", "/send_smb/{job}/{file}", "SMB server"),
    ("one_task_file_send_email", "/send_email/{task}/{job}/{file}", "email"),
]


def _task_file(task_id: int) -> TaskFile:
    task_file = TaskFile(name="patients.csv", task_id=task_id, job_id="run-42", size="1 KB")  # type: ignore[call-arg]
    db.session.add(task_file)
    db.session.commit()
    return task_file


@pytest.mark.parametrize(("endpoint", "runner_path", "destination"), SEND_ROUTES)
def test_send_file_by_post(
    client_fixture: fixture,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
    runner_path: str,
    destination: str,
) -> None:
    _, task_id = create_demo_task(db.session)
    task_file = _task_file(task_id)
    urls = []

    def runner_get(url: str, timeout: int) -> _RunnerResponse:
        urls.append(url)
        return _RunnerResponse({})

    monkeypatch.setattr("web.web.task_files.requests.get", runner_get)

    response = client_fixture.post(
        url_for(f"task_files_bp.{endpoint}", task_id=task_id, file_id=task_file.id)
    )

    assert response.status_code == 302
    expected = runner_path.format(task=task_id, job="run-42", file=task_file.id)
    assert urls == [current_app.config["RUNNER_HOST"] + expected]
    log = TaskLog.query.filter_by(task_id=task_id, status_id=7).order_by(TaskLog.id.desc()).first()
    assert f"Manually sending file to {destination}." in log.message
    assert log.error == 0


@pytest.mark.parametrize(("endpoint", "runner_path", "destination"), SEND_ROUTES)
def test_send_file_logs_runner_error(
    client_fixture: fixture,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
    runner_path: str,
    destination: str,
) -> None:
    _, task_id = create_demo_task(db.session)
    task_file = _task_file(task_id)
    monkeypatch.setattr(
        "web.web.task_files.requests.get",
        lambda url, timeout: _RunnerResponse({"error": "server refused"}),
    )

    client_fixture.post(
        url_for(f"task_files_bp.{endpoint}", task_id=task_id, file_id=task_file.id)
    )

    log = TaskLog.query.filter_by(task_id=task_id, status_id=7).order_by(TaskLog.id.desc()).first()
    assert f"Failed to manually sending file to {destination}." in log.message
    assert "server refused" in log.message
    assert log.error == 1
