"""Two-replica scenarios against hm-mr-api-a / -b (shared PostgreSQL + Redis) and the Mailpit STARTTLS sink.
Synthetic accounts only. Run inside a tester container with its own IP: python scenarios.py <scenario> [args].
Prints one PASS/FAIL line per check; exit code 1 if any check failed."""

import json
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

A, B, C = "http://hm-mr-api-a:8000", "http://hm-mr-api-b:8000", "http://hm-mr-api-c:8000"
MAILPIT = "http://mailpit:8025"
PW, PW2 = "Synthetic-Pass-2026!", "Synthetic-Reset-2026!"
failed = 0


def check(name, ok, detail=""):
    global failed
    failed += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  [{detail}]" if detail else ""), flush=True)


def call(base, method, path, body=None, token=None, raw=None, ctype=None):
    data, headers = None, {}
    if body is not None:
        data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
    if raw is not None:
        data, headers["Content-Type"] = raw, ctype
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def jbody(b):
    try:
        return json.loads(b)
    except ValueError:
        return {}


def mails_to(addr):
    q = urllib.parse.quote(f"to:{addr}")
    with urllib.request.urlopen(f"{MAILPIT}/api/v1/search?query={q}", timeout=10) as r:
        return json.loads(r.read()).get("messages", [])


def wait_mail(addr, count, timeout=20, word=""):
    end = time.time() + timeout
    while time.time() < end:
        m = [x for x in mails_to(addr) if word in x.get("Subject", "").lower()]
        if len(m) >= count:
            return m
        time.sleep(0.5)
    return [x for x in mails_to(addr) if word in x.get("Subject", "").lower()]


def token_of(msg):
    with urllib.request.urlopen(f"{MAILPIT}/api/v1/message/{msg['ID']}", timeout=10) as r:
        text = json.loads(r.read())["Text"]
    m = re.search(r"#token=([A-Za-z0-9_\-]+)", text)
    return m.group(1) if m else None


def login(base, email, pw):
    s, _, b = call(base, "POST", "/api/v1/auth/login", {"email": email, "password": pw})
    return s, jbody(b)


def parallel(fns):
    out = [None] * len(fns)
    gate = threading.Barrier(len(fns))

    def run(i, f):
        gate.wait()
        out[i] = f()

    ts = [threading.Thread(target=run, args=(i, f)) for i, f in enumerate(fns)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return out


def pdf(text):
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        None,
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    lines = b"".join(b"(%s) Tj 0 -16 Td " % t.encode() for t in text)
    stream = b"BT /F1 12 Tf 72 720 Td " + lines + b"ET"
    objs[3] = b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


def multipart(fields, file_name, file_bytes):
    bnd = uuid.uuid4().hex
    parts = [
        f'--{bnd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()
    ]
    parts.append(
        f'--{bnd}\r\nContent-Disposition: form-data; name="file"; filename="{file_name}"\r\n'.encode()
        + b"Content-Type: application/pdf\r\n\r\n"
        + file_bytes
        + b"\r\n"
    )
    return b"".join(parts) + f"--{bnd}--\r\n".encode(), f"multipart/form-data; boundary={bnd}"


def sc_limit():
    """Sequential, alternating replicas: the 11th sign-in within 60 s is refused on either replica."""
    email = f"nobody-{uuid.uuid4().hex[:8]}@example.org"
    res = []
    for i in range(12):
        s, h, _ = call(
            A if i % 2 == 0 else B, "POST", "/api/v1/auth/login", {"email": email, "password": "wrong-password-12"}
        )
        res.append((s, h.get("retry-after")))
    codes = [s for s, _ in res]
    check("shared limit: first 10 alternating A/B answered (401)", codes[:10] == [401] * 10, str(codes))
    check("shared limit: 11th (A) and 12th (B) refused 429", codes[10:] == [429, 429], str(codes[10:]))
    ra = [int(r) for s, r in res[10:] if r]
    check("Retry-After present and within (0, 60]", len(ra) == 2 and all(0 < r <= 60 for r in ra), str(ra))
    time.sleep(max(ra) + 1)
    s, _, _ = call(B, "POST", "/api/v1/auth/login", {"email": email, "password": "wrong-password-12"})
    check("after Retry-After elapses a sign-in is admitted again", s == 401, str(s))


def sc_concurrent():
    """30 simultaneous sign-ins split over both replicas: exactly 10 admitted (atomic Lua script on shared Redis)."""
    email = f"nobody-{uuid.uuid4().hex[:8]}@example.org"
    out = parallel(
        [
            (
                lambda i=i: call(
                    A if i % 2 else B, "POST", "/api/v1/auth/login", {"email": email, "password": "wrong-password-12"}
                )[0]
            )
            for i in range(30)
        ]
    )
    check(
        "concurrent: exactly 10 of 30 admitted across replicas",
        out.count(401) == 10 and out.count(429) == 20,
        f"401={out.count(401)} 429={out.count(429)} other={[c for c in out if c not in (401, 429)]}",
    )


def sc_race():
    email = f"race-{uuid.uuid4().hex[:8]}@example.org"
    body = {"email": email, "password": PW, "full_name": "Race Synthetic"}
    out = parallel([(lambda i=i: call(A if i % 2 else B, "POST", "/api/v1/auth/register", body)[0]) for i in range(6)])
    check(
        "registration race over 2 replicas: one 201, rest 409, no 5xx",
        out.count(201) == 1 and out.count(409) == 5,
        str(sorted(out)),
    )


def sc_email(email):
    s, _, _ = call(A, "POST", "/api/v1/auth/register", {"email": email, "password": PW, "full_name": "Mail Synthetic"})
    check("register on A", s == 201, str(s))
    s, b = login(B, email, PW)
    check(
        "sign-in before verification refused on B (403 email_not_verified)",
        s == 403 and b.get("error", {}).get("code") == "email_not_verified",
        f"{s} {b}",
    )
    m = wait_mail(email, 1)
    check("verification mail delivered over STARTTLS (sink requires STARTTLS)", len(m) == 1, str(len(m)))
    tok = token_of(m[0]) if m else None
    check("link carries the token in the URL fragment", bool(tok))
    s, _, _ = call(B, "POST", "/api/v1/auth/verify-email/confirm", {"token": tok})
    check("confirm on B", s == 200, str(s))
    s, _, b = call(A, "POST", "/api/v1/auth/verify-email/confirm", {"token": tok})
    check("replay on A refused 400 invalid_or_expired_link", s == 400 and b"invalid_or_expired_link" in b, str(s))
    s, b = login(A, email, PW)
    check("sign-in after verification on A", s == 200 and "access_token" in b, str(s))
    print("TOKENS", tok)


def sc_reset(email):
    s, b = login(A, email, PW)
    old = b.get("access_token")
    check("session before reset", s == 200 and bool(old), str(s))
    s1, _, b1 = call(B, "POST", "/api/v1/auth/password-reset/request", {"email": email})
    ghost = f"ghost-{uuid.uuid4().hex[:8]}@example.org"
    s2, _, b2 = call(A, "POST", "/api/v1/auth/password-reset/request", {"email": ghost})
    check(
        "reset request: identical 202 answer for existing and unknown address",
        s1 == s2 == 202 and b1 == b2,
        f"{s1} {s2}",
    )
    m = wait_mail(email, 1, word="reset")
    resets = [x for x in m if "reset" in x.get("Subject", "").lower() or "password" in x.get("Subject", "").lower()]
    check("reset mail delivered", len(resets) >= 1, str([x.get("Subject") for x in m]))
    tok = token_of(resets[0]) if resets else None
    s, _, _ = call(A, "POST", "/api/v1/auth/password-reset/confirm", {"token": tok, "new_password": PW2})
    check("reset confirm on A", s == 200, str(s))
    s, _, _ = call(B, "GET", "/api/v1/users/me", token=old)
    check("old session revoked after reset (checked on the other replica)", s == 401, str(s))
    check("old password refused", login(B, email, PW)[0] == 401)
    check("new password accepted", login(B, email, PW2)[0] == 200)
    s, _, _ = call(
        B, "POST", "/api/v1/auth/password-reset/confirm", {"token": tok, "new_password": "Another-Synthetic-9!"}
    )
    check("reset token replay refused", s == 400, str(s))
    time.sleep(3)
    check("no mail sent to the unknown address", len(mails_to(ghost)) == 0)
    print("TOKENS", tok)


def sc_peraddr(email, n):
    """n reset requests for one address from this tester's IP; prints the answers (the host compares counts)."""
    out = [
        call(A if i % 2 else B, "POST", "/api/v1/auth/password-reset/request", {"email": email}) for i in range(int(n))
    ]
    check(
        f"{n} requests all answered 202 with the same body",
        all(s == 202 for s, _, _ in out) and len({b for _, _, b in out}) == 1,
        str([s for s, _, _ in out]),
    )


def sc_count(email, subject_word, expected):
    time.sleep(4)
    n = len([m for m in mails_to(email) if subject_word in m.get("Subject", "").lower()])
    check(f"mails to the address with '{subject_word}' in the subject = {expected}", n == int(expected), str(n))


def sc_untrusted():
    email = f"untrusted-{uuid.uuid4().hex[:8]}@example.org"
    s, _, _ = call(
        C, "POST", "/api/v1/auth/register", {"email": email, "password": PW, "full_name": "Untrusted Synthetic"}
    )
    check("replica C (sink certificate not trusted): registration still 201", s == 201, str(s))
    s, _, _ = call(C, "POST", "/api/v1/auth/verify-email/request", {"email": email})
    check("replica C: resend request still 202", s == 202, str(s))
    time.sleep(5)
    check("nothing delivered when the certificate cannot be verified", len(mails_to(email)) == 0)


def sc_login_ok(email, base_name):
    base = {"a": A, "b": B}[base_name]
    s, _ = login(base, email, PW2)
    check(f"sign-in on {base_name} answered without a server error", s in (200, 401, 429), str(s))


def sc_upload(email):
    s, b = login(A, email, PW2)
    tok = b.get("access_token")
    s, _, _ = call(A, "PATCH", "/api/v1/users/me", {"patient_profile": {"consent_ai_processing": True}}, token=tok)
    check("AI-processing consent granted by the synthetic patient", s == 200, str(s))
    lines = [f"Synthetic guideline line {i}: hydrate regularly and record resting heart rate." for i in range(40)]
    body, ctype = multipart(
        {"title": "Synthetic lease test", "category": "guideline", "visibility": "private"}, "lease.pdf", pdf(lines)
    )
    s, _, b = call(A, "POST", "/api/v1/documents/upload", raw=body, ctype=ctype, token=tok)
    check("upload on A", s in (201, 202), f"{s} {b[:200]!r}")
    doc = jbody(b).get("id")
    for _ in range(60):
        st = jbody(call(B, "GET", f"/api/v1/documents/{doc}/status", token=tok)[2]).get("status")
        if st in ("completed", "failed"):
            break
        time.sleep(1)
    check("processed to completed (status read on B)", st == "completed", str(st))
    print("DOC", doc)


if __name__ == "__main__":
    import urllib.parse

    globals()["sc_" + sys.argv[1]](*sys.argv[2:])
    sys.exit(1 if failed else 0)
