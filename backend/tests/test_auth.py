"""Accounts: register, login, logout, and that users only see their own styles."""
import pytest
from fastapi.testclient import TestClient

from app.core import db, security
from app.main import app


def _client(email: str, password: str = "password123") -> TestClient:
    """A fresh browser-like client that is registered and logged in."""
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return c


@pytest.fixture(scope="module")
def alice() -> TestClient:
    return _client("alice@test.dev")


@pytest.fixture(scope="module")
def bob() -> TestClient:
    return _client("bob@test.dev")


@pytest.fixture(scope="module")
def alice_style(alice, style) -> str:
    """The shared test style, owned by Alice."""
    user = db.find_user_by_email("alice@test.dev")
    db.add_style(style.style_id, str(user["_id"]), style.name)
    return style.style_id


def test_password_is_hashed():
    h = security.hash_password("secret-pass")
    assert h != "secret-pass" and h.startswith("$2")
    assert security.verify_password("secret-pass", h)
    assert not security.verify_password("wrong-pass", h)


def test_token_roundtrip_and_tamper():
    token = security.create_token("abc123")
    assert security.read_token(token) == "abc123"
    assert security.read_token(token[:-2] + "xx") is None  # signature no longer matches
    assert security.read_token("not.a.token") is None


def test_register_login_me_logout():
    c = TestClient(app)
    r = c.post("/api/auth/register", json={"email": "  Carol@Test.dev ", "password": "password123"})
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "carol@test.dev" and body["access_token"]
    assert "password" not in str(body)
    assert c.get("/api/auth/me").json()["email"] == "carol@test.dev"

    assert c.post("/api/auth/logout").status_code == 204
    assert c.get("/api/auth/me").status_code == 401

    assert c.post("/api/auth/login", json={"email": "carol@test.dev", "password": "nope-nope"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "nobody@test.dev", "password": "password123"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "CAROL@test.dev", "password": "password123"}).status_code == 200
    assert c.get("/api/auth/me").status_code == 200


def test_register_rules():
    c = TestClient(app)
    assert c.post("/api/auth/register", json={"email": "dave@test.dev", "password": "short"}).status_code == 422
    assert c.post("/api/auth/register", json={"email": "not-an-email", "password": "password123"}).status_code == 422
    assert c.post("/api/auth/register", json={"email": "dave@test.dev", "password": "password123"}).status_code == 201
    r = c.post("/api/auth/register", json={"email": "DAVE@test.dev", "password": "password123"})
    assert r.status_code == 409


def test_bearer_header_works_without_cookie():
    token = TestClient(app).post("/api/auth/register",
                                 json={"email": "erin@test.dev", "password": "password123"}).json()["access_token"]
    c = TestClient(app)  # no cookie
    assert c.get("/api/styles").status_code == 401
    assert c.get("/api/styles", headers={"Authorization": f"Bearer {token}"}).status_code == 200


def test_logged_out_is_rejected(alice_style):
    c = TestClient(app)
    assert c.get("/api/styles").status_code == 401
    assert c.get(f"/api/styles/{alice_style}").status_code == 401
    assert c.post("/api/generate/preview", json={"style_id": alice_style, "text": "hi"}).status_code == 401
    assert c.get("/api/template").status_code == 200  # the blank template stays public
    assert c.get("/api/health").status_code == 200


def test_users_only_see_their_own_styles(alice, bob, alice_style):
    assert [s["style_id"] for s in alice.get("/api/styles").json()] == [alice_style]
    assert alice.get(f"/api/styles/{alice_style}").status_code == 200
    r = alice.post("/api/generate/preview", json={"style_id": alice_style, "text": "mine"})
    assert r.status_code == 200

    # To Bob, Alice's style doesn't exist.
    assert bob.get("/api/styles").json() == []
    assert bob.get(f"/api/styles/{alice_style}").status_code == 404
    glyph = alice.get(f"/api/styles/{alice_style}").json()["glyphs"][0]["file"]
    assert alice.get(f"/api/styles/{alice_style}/glyphs/{glyph}").status_code == 200
    assert bob.get(f"/api/styles/{alice_style}/glyphs/{glyph}").status_code == 404
    assert bob.post("/api/generate", json={"style_id": alice_style, "text": "steal"}).status_code == 404
    assert bob.post(f"/api/styles/{alice_style}/train").status_code == 404
    assert bob.delete(f"/api/styles/{alice_style}").status_code == 404
    assert alice.get(f"/api/styles/{alice_style}").status_code == 200  # still there


def test_claim_unowned_styles(style):
    from claim_styles import claim_unowned
    TestClient(app).post("/api/auth/register", json={"email": "frank@test.dev", "password": "password123"})
    db.remove_style(style.style_id)  # pretend it was made before accounts existed
    assert style.style_id in claim_unowned("frank@test.dev")
    frank = db.find_user_by_email("frank@test.dev")
    assert db.owns_style(str(frank["_id"]), style.style_id)
    assert claim_unowned("frank@test.dev") == []  # nothing left to claim
    with pytest.raises(SystemExit):
        claim_unowned("ghost@test.dev")
