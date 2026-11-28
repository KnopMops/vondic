package api

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"testing"

	"vondic/webrtc/internal/config"
	"vondic/webrtc/internal/db"
	"vondic/webrtc/internal/notify"
	"vondic/webrtc/internal/socket"
)

func setupTestRouter() *Router {
	cfg := &config.Config{
		Port:               5000,
		SecretKey:          "test-secret",
		ProxySecret:        "test-secret",
		CORSAllowedOrigins: []string{"http://localhost:3000", "http://127.0.0.1:3000", "https://vondic.ru"},
	}

	repo := &db.Repository{}
	notifier := &notify.Notifier{}
	sm := socket.NewServerManager(repo, notifier)
	return NewRouter(cfg, repo, sm)
}

func TestHealthEndpoints(t *testing.T) {
	rt := setupTestRouter()

	endpoints := []string{"/", "/health", "/healthz"}
	for _, ep := range endpoints {
		req := httptest.NewRequest(http.MethodGet, ep, nil)
		rec := httptest.NewRecorder()

		rt.GetHandler().ServeHTTP(rec, req)

		if rec.Code != http.StatusOK {
			t.Fatalf("Endpoint %s returned status %d, expected 200", ep, rec.Code)
		}
	}
}

func TestUnauthorizedExternalAccessBlocked(t *testing.T) {
	rt := setupTestRouter()

	// External request from unknown origin with no secret key
	req := httptest.NewRequest(http.MethodGet, "/internal/voice-channels/active", nil)
	req.Header.Set("Origin", "https://evil-site.com")
	rec := httptest.NewRecorder()

	rt.GetHandler().ServeHTTP(rec, req)

	if rec.Code != http.StatusForbidden {
		t.Fatalf("Expected 403 Forbidden for unauthorized external request, got: %d", rec.Code)
	}
}

func TestInternalRequiresSecret(t *testing.T) {
	rt := setupTestRouter()

	// Origin подделывается, а Bearer проверяется лишь на наличие — для /internal/* не годятся.
	cases := []map[string]string{
		{"Origin": "https://vondic.ru"},
		{"Authorization": "Bearer anything"},
		{"X-Vondic-Proxy-Secret": "wrong-secret"},
	}
	for _, headers := range cases {
		req := httptest.NewRequest(http.MethodPost, "/internal/emit", bytes.NewReader([]byte(`{"event":"x"}`)))
		for k, v := range headers {
			req.Header.Set(k, v)
		}
		rec := httptest.NewRecorder()
		rt.GetHandler().ServeHTTP(rec, req)
		if rec.Code != http.StatusForbidden {
			t.Fatalf("Expected 403 for /internal/emit with %v, got: %d", headers, rec.Code)
		}
	}
}

func TestInternalVoiceChannelsActive(t *testing.T) {
	rt := setupTestRouter()

	req := httptest.NewRequest(http.MethodGet, "/internal/voice-channels/active", nil)
	req.Header.Set("X-Vondic-Proxy-Secret", "test-secret")
	rec := httptest.NewRecorder()

	rt.GetHandler().ServeHTTP(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("Expected 200 OK, got: %d", rec.Code)
	}

	var resp map[string]interface{}
	if err := json.NewDecoder(rec.Body).Decode(&resp); err != nil {
		t.Fatalf("Failed to decode JSON: %v", err)
	}

	if _, ok := resp["channels"]; !ok {
		t.Fatalf("Expected 'channels' key in response")
	}
}

func TestInternalCallsActive(t *testing.T) {
	rt := setupTestRouter()

	req := httptest.NewRequest(http.MethodGet, "/internal/calls/active", nil)
	req.Header.Set("X-Vondic-Proxy-Secret", "test-secret")
	rec := httptest.NewRecorder()

	rt.GetHandler().ServeHTTP(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("Expected 200 OK, got: %d", rec.Code)
	}

	var resp map[string]interface{}
	if err := json.NewDecoder(rec.Body).Decode(&resp); err != nil {
		t.Fatalf("Failed to decode JSON: %v", err)
	}

	if _, ok := resp["calls"]; !ok {
		t.Fatalf("Expected 'calls' key in response")
	}
}

func TestInternalEmitEndpoint(t *testing.T) {
	rt := setupTestRouter()

	body := map[string]interface{}{
		"event": "test_event",
		"payload": map[string]string{
			"hello": "world",
		},
	}
	bodyBytes, _ := json.Marshal(body)

	req := httptest.NewRequest(http.MethodPost, "/internal/emit", bytes.NewReader(bodyBytes))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Vondic-Proxy-Secret", "test-secret")
	rec := httptest.NewRecorder()

	rt.GetHandler().ServeHTTP(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("Expected 200 OK, got: %d", rec.Code)
	}

	var resp map[string]interface{}
	if err := json.NewDecoder(rec.Body).Decode(&resp); err != nil {
		t.Fatalf("Failed to decode JSON: %v", err)
	}

	if resp["status"] != "emitted" {
		t.Fatalf("Expected status 'emitted', got %v", resp["status"])
	}
}
