from sqlalchemy import select

from app.models import AuditLog
from app.services.knowledge.seed import CANDIDATES, seed_sources

K = "/api/v1/admin/knowledge"
TEXT = b"# Chapter 1\n\nThe tenth house governs career. Saturn here gives steady effort.\n\nThe seventh house is marriage.\n"


def _source(client, admin, licensed=True):
    s = client.post(f"{K}/sources", json={"title": "Test Text", "edition": "Test Ed. 2001"}, headers=admin).json()
    assert s["license_status"] == "unverified"
    if licensed:
        r = client.post(f"{K}/sources/{s['id']}/license", headers=admin, json={
            "license_status": "permitted", "license_basis": "Written permission from publisher",
            "license_evidence_ref": "contract-2026-001"})
        assert r.status_code == 200
    return s["id"]


def _upload(client, admin, sid, data=TEXT, name="a.txt"):
    return client.post(f"{K}/sources/{sid}/documents", headers=admin,
                       files={"file": (name, data)}, data={"title": "Doc", "default_topic": "career"})


def test_requires_admin(client, auth):
    assert client.get(f"{K}/sources", headers=auth).status_code == 403
    assert client.get(f"{K}/sources").status_code == 401


def test_seed_is_unverified_and_idempotent(client):
    with client.Session() as db:
        assert seed_sources(db) == len(CANDIDATES) and seed_sources(db) == 0


def test_license_gate(client, admin):
    sid = _source(client, admin, licensed=False)
    r = _upload(client, admin, sid)
    assert r.status_code == 409 and "license" in r.json()["detail"].lower()
    bad = client.post(f"{K}/sources/{sid}/license", headers=admin, json={"license_status": "permitted"})
    assert bad.status_code == 422  # needs basis + evidence
    with client.Session() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "source.create")) is not None


def test_ingest_and_dedupe(client, admin):
    sid = _source(client, admin)
    r = _upload(client, admin, sid)
    assert r.status_code == 201 and r.json()["chunk_count"] == 1
    assert _upload(client, admin, sid).status_code == 409
    chunks = client.get(f"{K}/chunks", headers=admin).json()
    c = chunks["items"][0]
    assert c["review_status"] == "pending" and c["topic"] == "career" and c["source_reference"] is None
    assert c["tags"]["planets"] == ["Saturn"] and c["tags"]["houses"] == [7, 10]
    assert _upload(client, admin, sid, b"", "e.txt").status_code == 422
    assert _upload(client, admin, sid, b"x", "e.exe").status_code == 422


def test_review_workflow(client, admin):
    sid = _source(client, admin)
    _upload(client, admin, sid)
    cid = client.get(f"{K}/chunks", headers=admin).json()["items"][0]["id"]
    R = f"{K}/chunks/{cid}/review"
    assert client.post(R, headers=admin, json={"status": "rejected"}).status_code == 422  # notes needed
    assert client.post(R, headers=admin, json={"status": "approved", "notes": "ok"}).json()["review_status"] == "approved"
    assert client.post(R, headers=admin, json={"status": "pending"}).status_code == 409  # illegal transition
    assert client.get(f"{K}/stats", headers=admin).json()["chunks_by_status"] == {"approved": 1}
    hist = client.get(f"{K}/chunks/{cid}/reviews", headers=admin).json()
    assert [(h["from_status"], h["to_status"]) for h in hist] == [("pending", "approved")]


def test_edit_resets_approval_and_versions(client, admin):
    sid = _source(client, admin)
    _upload(client, admin, sid)
    cid = client.get(f"{K}/chunks", headers=admin).json()["items"][0]["id"]
    client.post(f"{K}/chunks/{cid}/review", headers=admin, json={"status": "approved"})
    r = client.patch(f"{K}/chunks/{cid}", headers=admin, json={
        "interpretation": "Strong 10th lord supports career.", "source_reference": "as cited by editor"})
    assert r.json()["review_status"] == "pending" and r.json()["version"] == 2
    assert client.patch(f"{K}/chunks/{cid}", headers=admin, json={"topic": "bogus"}).status_code == 422
    assert client.patch(f"{K}/chunks/{cid}", headers=admin, json={}).json()["version"] == 2  # no-op


def test_conflicts_keep_both_and_dispute(client, admin):
    sid = _source(client, admin)
    _upload(client, admin, sid, b"Saturn in the tenth house is good.\n\nSaturn in the tenth house is bad.")
    ids = [c["id"] for c in client.get(f"{K}/chunks", headers=admin).json()["items"]]
    assert len(ids) == 1  # one block: split manually via second upload
    _upload(client, admin, sid, b"A different view: Saturn in the 10th house delays success.", "b.txt")
    ids = [c["id"] for c in client.get(f"{K}/chunks", headers=admin).json()["items"]]
    a, b = ids[0], ids[1]
    client.post(f"{K}/chunks/{a}/review", headers=admin, json={"status": "approved"})
    cf = client.post(f"{K}/conflicts", headers=admin, json={
        "chunk_a_id": a, "chunk_b_id": b, "description": "Traditions disagree on Saturn in 10th"})
    assert cf.status_code == 201
    assert client.get(f"{K}/chunks/{a}", headers=admin).json()["review_status"] == "disputed"
    assert client.get(f"{K}/chunks/{b}", headers=admin).json()["text"]  # both preserved
    assert client.post(f"{K}/conflicts", headers=admin, json={
        "chunk_a_id": a, "chunk_b_id": a, "description": "same chunk"}).status_code == 422
    cid = cf.json()["id"]
    assert client.post(f"{K}/conflicts/{cid}/resolve", headers=admin, json={"resolution": "Keep both, attribute each"}).json()["status"] == "resolved"
    assert client.post(f"{K}/conflicts/{cid}/resolve", headers=admin, json={"resolution": "again again"}).status_code == 409


def test_license_revoked_blocks_approval(client, admin):
    sid = _source(client, admin)
    _upload(client, admin, sid)
    cid = client.get(f"{K}/chunks", headers=admin).json()["items"][0]["id"]
    client.post(f"{K}/sources/{sid}/license", headers=admin, json={"license_status": "restricted"})
    assert client.post(f"{K}/chunks/{cid}/review", headers=admin, json={"status": "approved"}).status_code == 409
