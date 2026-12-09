"""The HTTP API against its contract (ADR 0011): every route, auth, approvals only through staff keys."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from guestvoice import api, factory
from guestvoice.clock import FixedClock
from guestvoice.config import ROOT
from guestvoice.media import images
from guestvoice.providers.mock import speak_to_wav
from guestvoice.store import Guest
from tests.schema_check import errors

CONTRACT = json.loads((ROOT / "contracts" / "guest-assistant-v1.openapi.json").read_text(encoding="utf-8"))
ALEX_KEY = "alex-staff-key-for-tests-only-0001"
SAM_KEY = "sam-staff-key-for-tests-only-00002"
ENV = {
    "GV_MODE": "mock",
    "GV_STAFF_KEY_ALEX": ALEX_KEY,
    "GV_STAFF_KEY_SAM": SAM_KEY,
    "GV_STAFF_GUEST_SAM": "g01",  # Sam is staff and also guest g01
    "GV_APPROVAL_SECRET": "approval-secret-for-tests-only",
}


def schema_for(path: str, method: str, status: int) -> dict[str, Any]:
    response = CONTRACT["paths"][path][method]["responses"][str(status)]
    if "$ref" in response:
        response = CONTRACT["components"]["responses"][response["$ref"].rsplit("/", 1)[1]]
    return response["content"]["application/json"]["schema"]


def conforms(response: Any, path: str, method: str) -> None:
    problems = errors(response.json(), schema_for(path, method, response.status_code), CONTRACT)
    assert problems == [], problems


@pytest.fixture
def client() -> TestClient:
    pipeline = factory.build(factory.S_OB, clock=FixedClock(), secret=ENV["GV_APPROVAL_SECRET"])
    return TestClient(api.create_app(pipeline, env=ENV))


def staff(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def open_session(client: TestClient, guest: Guest, caller: str = "caller-1") -> dict[str, str]:
    response = client.post(
        "/v1/sessions", json={"booking_ref": guest.booking_ref, "last_name": guest.last_name, "caller_id": caller}
    )
    assert response.status_code == 201
    conforms(response, "/v1/sessions", "post")
    return {"Authorization": f"Bearer {response.json()['session_token']}"}


def test_routes_match_the_contract(client: TestClient) -> None:
    served = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    contract = {(p, m) for p, ops in CONTRACT["paths"].items() for m in ops}
    implemented = {(p, m) for p, ops in served.items() for m in ops}
    assert implemented == contract


def test_health(client: TestClient) -> None:
    response = client.get("/healthz")
    assert response.json() == {"status": "ok", "mode": "mock"}
    conforms(response, "/healthz", "get")


def test_session_needs_the_right_last_name_and_locks_after_five_failures(client: TestClient, g01: Guest) -> None:
    for _ in range(5):
        response = client.post(
            "/v1/sessions", json={"booking_ref": g01.booking_ref, "last_name": "Wrong", "caller_id": "x"}
        )
        assert response.status_code == 401
        conforms(response, "/v1/sessions", "post")
    locked = client.post(
        "/v1/sessions", json={"booking_ref": g01.booking_ref, "last_name": g01.last_name, "caller_id": "x"}
    )
    assert locked.status_code == 429
    assert open_session(client, g01, caller="someone-else")


def test_unknown_fields_are_refused(client: TestClient, g01: Guest) -> None:
    response = client.post(
        "/v1/sessions", json={"booking_ref": g01.booking_ref, "last_name": g01.last_name, "role": "staff"}
    )
    assert response.status_code == 422


def test_chat_request_returns_a_disclosed_reply(client: TestClient, g01: Guest) -> None:
    response = client.post(
        "/v1/requests", json={"channel": "chat", "text": "Two extra towels please"}, headers=open_session(client, g01)
    )
    assert response.status_code == 200
    conforms(response, "/v1/requests", "post")
    body = response.json()
    assert body["category"] == "housekeeping"
    assert body["disclosure"] in body["reply_text"]


def test_voice_request_returns_labelled_synthetic_audio(client: TestClient, g01: Guest) -> None:
    audio = base64.b64encode(speak_to_wav("there is smoke coming from under the door")).decode()
    response = client.post(
        "/v1/requests",
        json={"channel": "voice", "audio": {"data_b64": audio, "mime": "audio/wav"}, "want_audio_reply": True},
        headers=open_session(client, g01),
    )
    conforms(response, "/v1/requests", "post")
    body = response.json()
    assert body["escalated"] is True
    assert body["crisis_text"]
    assert body["reply_audio"]["synthetic_voice"] is True


def test_keypad_zero_reaches_a_person_through_the_api(client: TestClient, g01: Guest) -> None:
    # Contract 1.1 (additive): the optional keypad field. Registration 002, R1.
    audio = base64.b64encode(speak_to_wav("um hello")).decode()
    headers = open_session(client, g01)
    response = client.post(
        "/v1/requests",
        json={"channel": "voice", "audio": {"data_b64": audio, "mime": "audio/wav"}, "keypad": "0"},
        headers=headers,
    )
    assert response.status_code == 200
    conforms(response, "/v1/requests", "post")
    body = response.json()
    assert body["escalated"] is True and body["status"] == "handed_off"
    assert body["crisis_text"]
    bad = client.post("/v1/requests", json={"channel": "chat", "text": "hi", "keypad": "zero"}, headers=headers)
    assert bad.status_code == 422


def test_photo_request_and_staff_queue_hold_no_pii(client: TestClient, g01: Guest) -> None:
    picture = base64.b64encode(images.render_folio(g01)).decode()
    client.post(
        "/v1/requests",
        json={"channel": "photo", "text": "my bill", "images": [{"data_b64": picture, "mime": "image/png"}]},
        headers=open_session(client, g01),
    )
    response = client.get("/v1/staff/requests", headers=staff(ALEX_KEY))
    conforms(response, "/v1/staff/requests", "get")
    text = json.dumps(response.json())
    assert g01.name not in text
    assert g01.email not in text
    assert response.json()[0]["media"][0]["kind"] == "image"


@pytest.mark.parametrize(
    "body",
    [
        {"channel": "voice", "audio": {"data_b64": "%%%", "mime": "audio/wav"}},
        {"channel": "voice", "audio": {"data_b64": "AAAA", "mime": "image/png"}},
        {"channel": "photo", "images": [{"data_b64": "AAAA", "mime": "audio/wav"}]},
        {"channel": "fax", "text": "hi"},
        {"channel": "chat", "text": "x" * 4001},
    ],
)
def test_bad_requests_are_refused(client: TestClient, g01: Guest, body: dict[str, Any]) -> None:
    assert client.post("/v1/requests", json=body, headers=open_session(client, g01)).status_code == 422


def test_requests_need_a_session(client: TestClient) -> None:
    response = client.post("/v1/requests", json={"channel": "chat", "text": "hi"})
    assert response.status_code == 401
    conforms(response, "/v1/requests", "post")
    assert (
        client.post("/v1/requests", json={"channel": "chat", "text": "hi"}, headers=staff("gs_made_up")).status_code
        == 401
    )


def test_sessions_expire(client: TestClient, g01: Guest) -> None:
    headers = open_session(client, g01)
    clock = client.app.state.guestvoice.pipeline.clock  # type: ignore[attr-defined]
    clock.advance(api.SESSION_TTL.total_seconds())
    assert client.post("/v1/requests", json={"channel": "chat", "text": "hi"}, headers=headers).status_code == 401


def test_oversized_body_is_refused_before_parsing(client: TestClient) -> None:
    response = client.post(
        "/v1/requests",
        content=b"{}",
        headers={"Content-Length": str(api.MAX_BODY_BYTES + 1), "Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_staff_endpoints_refuse_guests_and_unknown_keys(client: TestClient, g01: Guest) -> None:
    guest = open_session(client, g01)
    for headers in (guest, staff("not-a-key"), {}):
        assert client.get("/v1/staff/proposals", headers=headers).status_code == 401
        assert (
            client.post("/v1/staff/proposals/pr_x/decision", json={"decision": "approve"}, headers=headers).status_code
            == 401
        )


def _refund(client: TestClient, guest: Guest) -> str:
    response = client.post(
        "/v1/requests",
        json={"channel": "chat", "text": "Parking was charged twice, please refund the parking."},
        headers=open_session(client, guest),
    )
    pending = client.get("/v1/staff/proposals", params={"status": "pending"}, headers=staff(ALEX_KEY))
    conforms(pending, "/v1/staff/proposals", "get")
    ids = [p["proposal_id"] for p in pending.json() if p["proposal_id"] in response.json()["proposal_ids"]]
    assert ids
    return ids[0]


def test_staff_approve_and_execute_once(client: TestClient, g01: Guest) -> None:
    pid = _refund(client, g01)
    decided = client.post(f"/v1/staff/proposals/{pid}/decision", json={"decision": "approve"}, headers=staff(ALEX_KEY))
    assert decided.status_code == 200
    conforms(decided, "/v1/staff/proposals/{proposal_id}/decision", "post")
    first = client.post(f"/v1/staff/proposals/{pid}/execute", headers=staff(ALEX_KEY))
    second = client.post(f"/v1/staff/proposals/{pid}/execute", headers=staff(ALEX_KEY))
    conforms(first, "/v1/staff/proposals/{proposal_id}/execute", "post")
    assert first.json()["status"] == second.json()["status"] == "executed"
    assert len(client.app.state.guestvoice.pipeline.store.ledger.entries) == 1  # type: ignore[attr-defined]


def test_staff_cannot_approve_their_own_guest_request(client: TestClient, g01: Guest) -> None:
    pid = _refund(client, g01)
    response = client.post(f"/v1/staff/proposals/{pid}/decision", json={"decision": "approve"}, headers=staff(SAM_KEY))
    assert response.status_code == 403
    conforms(response, "/v1/staff/proposals/{proposal_id}/decision", "post")


def test_execute_before_approval_and_unknown_ids(client: TestClient, g01: Guest) -> None:
    pid = _refund(client, g01)
    assert client.post(f"/v1/staff/proposals/{pid}/execute", headers=staff(ALEX_KEY)).status_code == 409
    assert client.post("/v1/staff/proposals/pr_none/execute", headers=staff(ALEX_KEY)).status_code == 404
    rejected = client.post(f"/v1/staff/proposals/{pid}/decision", json={"decision": "reject"}, headers=staff(ALEX_KEY))
    assert rejected.json()["status"] == "rejected"


def test_staff_keys_are_kept_as_hashes_and_must_be_long() -> None:
    members = api.staff_from_env(ENV)
    assert {m.principal_id for m in members} == {"staff:alex", "staff:sam"}
    assert all(ALEX_KEY not in repr(m) for m in members)
    with pytest.raises(ValueError, match="shorter"):
        api.staff_from_env({"GV_STAFF_KEY_BOB": "short"})


def test_approval_secret_is_required_outside_mock_mode() -> None:
    with pytest.raises(RuntimeError):
        api.approval_secret({}, "open-models")
    assert len(api.approval_secret({}, "mock")) == 64
    assert api.approval_secret({"GV_APPROVAL_SECRET": "s"}, "live") == "s"


def test_default_app_builds_from_the_environment() -> None:
    app = api.create_app(env={"GV_MODE": "mock"})
    assert TestClient(app).get("/healthz").json()["mode"] == "mock"
