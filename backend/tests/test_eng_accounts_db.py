"""0017 계정 칸·테이블의 제약. API 는 아직 없어 DB 가 막는 것만 봅니다."""
import psycopg
import pytest


@pytest.fixture
def conn(pg):
    with psycopg.connect(pg) as c:
        yield c
        c.rollback()


def user(conn, email="Accounts@example.test"):
    return conn.execute("INSERT INTO sa_users(email, name) VALUES (%s, '계정') RETURNING user_id", (email,)).fetchone()[0]


def blocked(conn, error, sql, *args):
    with pytest.raises(error), conn.transaction():
        conn.execute(sql, args)


def test_user_defaults_and_constraints(conn):
    uid = user(conn)
    assert conn.execute("SELECT password_hash, plan, plan_expires_at FROM sa_users WHERE user_id=%s",
                        (uid,)).fetchone() == (None, "free", None)
    check = psycopg.errors.CheckViolation
    blocked(conn, check, "UPDATE sa_users SET password_hash='plain' WHERE user_id=%s", uid)
    blocked(conn, check, "UPDATE sa_users SET plan='subscription' WHERE user_id=%s", uid)
    blocked(conn, check, "UPDATE sa_users SET plan_expires_at=now() WHERE user_id=%s", uid)
    conn.execute("""UPDATE sa_users SET password_hash='$argon2id$x', plan='subscription',
                    plan_expires_at=now() + interval '30 days' WHERE user_id=%s""", (uid,))


def test_email_is_optional_contact_but_unique_for_passwords(conn):
    user(conn, None)
    user(conn, None)
    first, second = user(conn), user(conn, "accounts@EXAMPLE.test")   # 구글·네이버가 같은 이메일을 줘도 가입됨
    sql = "UPDATE sa_users SET password_hash='$argon2id$x' WHERE user_id=%s"
    conn.execute(sql, (first,))
    blocked(conn, psycopg.errors.UniqueViolation, sql, second)
    blocked(conn, psycopg.errors.CheckViolation, "UPDATE sa_users SET email=NULL WHERE user_id=%s", first)


def test_identity_is_linked_once(conn):
    first, second = user(conn), user(conn, "other@example.test")
    sql = "INSERT INTO sa_user_identities(user_id, provider, provider_subject) VALUES (%s, %s, %s)"
    conn.execute(sql, (first, "naver", "1"))
    conn.execute(sql, (first, "github", "1"))
    unique = psycopg.errors.UniqueViolation
    blocked(conn, unique, sql, second, "naver", "1")
    blocked(conn, unique, sql, first, "naver", "2")
    blocked(conn, psycopg.errors.CheckViolation, sql, second, "kakao", "1")


def test_session_deletes_but_consent_does_not(conn):
    uid = user(conn)
    sql = "INSERT INTO sa_user_sessions(user_id, token_hash, expires_at) VALUES (%s, 'accounts-h', now())"
    conn.execute(sql, (uid,))
    blocked(conn, psycopg.errors.UniqueViolation, sql, uid)
    assert conn.execute("DELETE FROM sa_user_sessions WHERE user_id=%s", (uid,)).rowcount == 1
    for agreed in (True, False):
        conn.execute("INSERT INTO sa_user_consents(user_id, document_version, agreed) VALUES (%s, 'v1', %s)", (uid, agreed))
    blocked(conn, psycopg.errors.RaiseException, "UPDATE sa_user_consents SET agreed=true WHERE user_id=%s", uid)
    blocked(conn, psycopg.errors.RaiseException, "DELETE FROM sa_user_consents WHERE user_id=%s", uid)


def test_archived_agent_frees_a_place(conn):
    uid = user(conn)
    for name in "ABC":
        conn.execute("INSERT INTO sa_agents(owner_id, name) VALUES (%s, %s)", (uid, name))
    conn.execute("UPDATE sa_agents SET archived_at=now() WHERE owner_id=%s AND name='A'", (uid,))
    assert conn.execute("SELECT count(*) FROM sa_agents WHERE owner_id=%s AND archived_at IS NULL",
                        (uid,)).fetchone()[0] == 2
