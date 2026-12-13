"""Database, privacy, orders and texts."""
import time

import config
import texts
from sessions import Sessions, make_payload, parse_payload


def test_payload():
    assert parse_payload(make_payload("poster", 42, "abc")) == ("poster", 42, "abc")
    for bad in ("", "poster", "poster:42", "car:42:abc", "poster:x:abc", "poster:-1:abc", "poster:42:", "poster:42:a:b", "poster:²:a"):
        assert parse_payload(bad) is None


def test_payment_life(store):
    assert store.record_payment("c1", 7, "poster", 150, "p")
    assert not store.record_payment("c1", 7, "poster", 150, "p")
    assert [p["charge_id"] for p in store.undelivered()] == ["c1"]
    assert store.mark_delivered("c1") and not store.undelivered()
    assert store.mark_refunded("c1") and not store.mark_refunded("c1")
    assert not store.mark_delivered("c1")
    assert store.payment("c1")["status"] == "refunded"


def test_orders_belong_to_one_user_and_expire(alice):
    s = Sessions(ttl=100)
    o = s.new_order(s.add(5, alice), "poster")
    payload = make_payload("poster", 5, o.oid)
    assert s.check_order(payload, 5)[0] is o
    assert s.check_order(payload, 6)[0] is None
    assert s.check_order(make_payload("poster", 5, "other"), 5)[0] is None
    o.created -= 101
    assert s.check_order(payload, 5)[0] is None
    s.cleanup()
    assert not s._orders


def test_upload_limit(monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOADS_PER_HOUR", 2)
    s = Sessions()
    assert [s.allow_upload(1) for _ in range(3)] == [True, True, False] and s.allow_upload(2)


def test_consent_version(store, monkeypatch):
    assert not store.has_consent(1)
    store.give_consent(1)
    assert store.has_consent(1)
    monkeypatch.setattr(config, "CONSENT_VERSION", config.CONSENT_VERSION + 1)
    assert not store.has_consent(1)                      # a new privacy text needs a new consent


def test_database_file_has_no_plain_user_id(store, tmp_path):
    uid = 987654321012
    store.give_consent(uid)
    rows = store._all("SELECT * FROM users")
    assert len(rows) == 1 and str(uid) not in "|".join(map(str, tuple(rows[0])))


def test_delete_user_data(store):
    store.give_consent(1)
    store.give_consent(2)
    store.record_payment("c", 1, "poster", 150, "p")
    store.delete_user_data(1)
    assert not store.has_consent(1) and store.has_consent(2)
    assert store.payments_of(1)                          # tax law asks for payment records


def test_inactive_users_are_forgotten(store):
    store.give_consent(1)
    store.give_consent(2)
    store._run("UPDATE users SET last_seen=? WHERE user_key=?", int(time.time()) - 400 * 86400, store.key(1))
    assert store.forget_inactive(365) == 1
    assert not store.has_consent(1) and store.has_consent(2)


def test_texts():
    for t in (texts.start(), texts.CONSENT, texts.privacy(), texts.terms(), texts.impressum(), texts.PAYSUPPORT):
        assert 0 < len(t) < 4096                         # the Telegram limit
