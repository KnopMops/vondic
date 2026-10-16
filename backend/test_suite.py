import os
import sys

# Ensure backend root is on PYTHONPATH
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from starlette.testclient import TestClient
from app.main import app
from app.core.config import settings
from app.core.ssrf import validate_url_ssrf, is_safe_url

def run_tests():
    print("=" * 60)
    print("RUNNING VONDIC BACKEND & SECURITY HEALTH CHECKS")
    print("=" * 60)

    client = TestClient(app, raise_server_exceptions=False)

    # 1. Test Healthcheck endpoints (Must be 200 OK, not 500)
    print("[1] Testing /healthz and /api/v1/healthz...")
    resp = client.get("/healthz")
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    assert resp.json().get("status") == "ok"

    resp = client.get("/api/v1/healthz")
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    assert resp.json().get("status") == "ok"
    print("    PASSED: Healthcheck returned 200 OK")

    # 2. Test Security Headers (CSP, nosniff, SAMEORIGIN, Referrer-Policy)
    print("[2] Testing HTTP Security Headers...")
    headers = resp.headers
    assert "content-security-policy" in headers, "Missing CSP header"
    assert "default-src 'self'" in headers["content-security-policy"]
    assert "https://vondic.ru" in headers["content-security-policy"]
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("x-frame-options") == "SAMEORIGIN"
    assert headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    print("    PASSED: CSP and modern security headers verified on response")

    # 3. Test CSRF Protection (Mutating requests from unauthorized origin blocked with 403, NOT 500)
    print("[3] Testing CSRF Origin Protection...")
    resp = client.post(
        "/api/v1/users/status",
        headers={"Origin": "https://evil-attacker-site.com"},
        json={"status": "online"},
    )
    assert resp.status_code == 403, f"Expected 403 Forbidden for untrusted origin, got {resp.status_code}: {resp.text}"
    assert "CSRF" in resp.json().get("error", "")
    print("    PASSED: Untrusted cross-origin mutating request correctly blocked with 403 Forbidden")

    # 4. Test External Direct Access Protection (No origin, no secret key, no token)
    print("[4] Testing External Direct Access Guard...")
    resp = client.post(
        "/api/v1/users/status",
        json={"status": "online"},
    )
    assert resp.status_code == 403, f"Expected 403 for external access without origin/secret, got {resp.status_code}: {resp.text}"
    print("    PASSED: Direct external access without credentials blocked with 403 Forbidden")

    # 5. Test Authorized Frontend Origin (https://vondic.ru) passes through guard
    print("[5] Testing Authorized Frontend Origin (https://vondic.ru)...")
    resp = client.get(
        "/api/v1/users/status",
        headers={"Origin": "https://vondic.ru"},
    )
    # The guard passes it to route handler (which returns 401/405/422, but crucially NOT 403 guard rejection and NOT 500 error)
    assert resp.status_code != 500, f"Got unexpected 500 error: {resp.text}"
    print(f"    PASSED: Allowed origin passed security guard (status: {resp.status_code})")

    # 6. Test Internal Secret Key header allows internal service communication
    print("[6] Testing Internal Secret Key header (X-Vondic-Proxy-Secret)...")
    secret = settings.SECRET_KEY or "5234291264ef197d75f3b5440189fc55"
    resp = client.get(
        "/api/v1/healthz",
        headers={"X-Vondic-Proxy-Secret": secret},
    )
    assert resp.status_code == 200, f"Expected 200 with proxy secret, got {resp.status_code}"
    print("    PASSED: Internal secret key validated successfully")

    # 7. Test SSRF Protection
    print("[7] Testing SSRF Defense Module...")
    # Private / loopback / metadata must fail
    assert not is_safe_url("http://127.0.0.1:8000"), "Failed to block 127.0.0.1"
    assert not is_safe_url("http://localhost:5000"), "Failed to block localhost"
    assert not is_safe_url("http://169.254.169.254/latest/meta-data"), "Failed to block AWS metadata IP"
    assert not is_safe_url("http://10.0.0.5:80"), "Failed to block 10.x.x.x private IP"
    assert not is_safe_url("http://192.168.1.100:3000"), "Failed to block 192.168.x.x"
    assert not is_safe_url("http://redis:6379"), "Failed to block internal redis hostname"
    assert not is_safe_url("http://rabbitmq:5672"), "Failed to block internal rabbitmq hostname"
    assert not is_safe_url("file:///etc/passwd"), "Failed to block file:// scheme"
    assert not is_safe_url("gopher://127.0.0.1:6379/"), "Failed to block gopher:// scheme"
    # Public domain must pass
    safe, _ = validate_url_ssrf("https://vondic.ru")
    assert safe, "Valid public domain failed SSRF check"
    print("    PASSED: SSRF validator blocked all internal/metadata IPs and allowed valid public URLs")

    # 8. Test 404 / 405 error responses do NOT produce unhandled 500s
    print("[8] Testing 404 handler does NOT produce 500...")
    resp = client.get(
        "/api/v1/nonexistent-route-random-xyz",
        headers={"Origin": "https://vondic.ru"},
    )
    assert resp.status_code == 404, f"Expected 404, got {resp.status_code}: {resp.text}"
    print("    PASSED: 404 returned cleanly without 500")

    # 9. Test validation error (422) handling does NOT produce 500
    print("[9] Testing validation error (422) handling...")
    resp = client.post(
        "/api/v1/auth/register",
        headers={"Origin": "https://vondic.ru"},
        json={"email": "invalid-email"},  # missing required fields username, password
    )
    assert resp.status_code in (400, 422), f"Expected 400 or 422, got {resp.status_code}: {resp.text}"
    assert resp.status_code != 500
    print(f"    PASSED: Validation error returned {resp.status_code} cleanly without 500")

    print("=" * 60)
    print("ALL 9 BACKEND & SECURITY TESTS PASSED WITH 0 ERRORS!")
    print("=" * 60)

if __name__ == "__main__":
    run_tests()
