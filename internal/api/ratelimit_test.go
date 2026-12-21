package api

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"docpilot/internal/client"
)

func TestRateLimiterAllowAndReset(t *testing.T) {
	now := time.Date(2026, 12, 21, 12, 0, 0, 0, time.UTC)
	rl := NewRateLimiter(2, time.Minute)
	rl.now = func() time.Time { return now }

	if ok, _ := rl.Allow("1.2.3.4"); !ok {
		t.Fatal("expected 1st request to be allowed")
	}
	if ok, _ := rl.Allow("1.2.3.4"); !ok {
		t.Fatal("expected 2nd request to be allowed")
	}

	ok, retryAfter := rl.Allow("1.2.3.4")
	if ok {
		t.Fatal("expected 3rd request to be blocked")
	}
	if retryAfter != time.Minute {
		t.Fatalf("expected retryAfter=1m, got %v", retryAfter)
	}

	// Different IP has an independent bucket.
	if ok, _ := rl.Allow("5.6.7.8"); !ok {
		t.Fatal("expected different IP to be allowed")
	}

	// Advance past the window; counter resets.
	now = now.Add(time.Minute)
	if ok, _ := rl.Allow("1.2.3.4"); !ok {
		t.Fatal("expected request after window reset to be allowed")
	}
}

func TestClientIPExtraction(t *testing.T) {
	req := httptest.NewRequest(http.MethodGet, "/", nil)
	req.RemoteAddr = "10.0.0.1:12345"
	if got := ClientIP(req); got != "10.0.0.1" {
		t.Fatalf("expected 10.0.0.1, got %q", got)
	}

	req.Header.Set("X-Real-IP", "203.0.113.9")
	if got := ClientIP(req); got != "203.0.113.9" {
		t.Fatalf("expected 203.0.113.9, got %q", got)
	}

	req.Header.Set("X-Forwarded-For", "198.51.100.2, 10.0.0.1")
	if got := ClientIP(req); got != "198.51.100.2" {
		t.Fatalf("expected 198.51.100.2, got %q", got)
	}
}

func TestRateLimiterMiddlewareReturns429(t *testing.T) {
	rl := NewRateLimiter(1, time.Minute)
	handler := rl.Middleware(func(w http.ResponseWriter, _ *http.Request) {
		w.WriteHeader(http.StatusOK)
	})

	req1 := httptest.NewRequest(http.MethodGet, "/documents", nil)
	req1.RemoteAddr = "192.0.2.10:5000"
	rec1 := httptest.NewRecorder()
	handler(rec1, req1)
	if rec1.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d", rec1.Code)
	}

	req2 := httptest.NewRequest(http.MethodGet, "/documents", nil)
	req2.RemoteAddr = "192.0.2.10:5001"
	rec2 := httptest.NewRecorder()
	handler(rec2, req2)
	if rec2.Code != http.StatusTooManyRequests {
		t.Fatalf("expected 429, got %d", rec2.Code)
	}
	if rec2.Header().Get("Retry-After") == "" {
		t.Fatal("expected Retry-After header to be set")
	}

	var body map[string]string
	if err := json.Unmarshal(rec2.Body.Bytes(), &body); err != nil {
		t.Fatalf("unmarshal 429 body: %v", err)
	}
	if body["detail"] != "rate limit exceeded" {
		t.Fatalf("unexpected detail: %q", body["detail"])
	}
}

func TestServerAuthRateLimitAndHealthzExempt(t *testing.T) {
	rag := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"status":"ok"}`))
	}))
	defer rag.Close()

	srv := NewServer(client.New(rag.URL))

	for i := range authRateLimit {
		req := httptest.NewRequest(http.MethodPost, "/auth/login", strings.NewReader(`{"email":"a@b.com","password":"secret"}`))
		req.RemoteAddr = "198.51.100.42:1234"
		rec := httptest.NewRecorder()
		srv.ServeHTTP(rec, req)
		if rec.Code != http.StatusOK {
			t.Fatalf("request %d: expected 200, got %d", i+1, rec.Code)
		}
	}

	// Next login from the same IP should be rate limited.
	blockedReq := httptest.NewRequest(http.MethodPost, "/auth/login", strings.NewReader(`{"email":"a@b.com","password":"secret"}`))
	blockedReq.RemoteAddr = "198.51.100.42:1234"
	blockedRec := httptest.NewRecorder()
	srv.ServeHTTP(blockedRec, blockedReq)
	if blockedRec.Code != http.StatusTooManyRequests {
		t.Fatalf("expected 429 after %d auth requests, got %d", authRateLimit, blockedRec.Code)
	}

	// /healthz remains unaffected.
	healthReq := httptest.NewRequest(http.MethodGet, "/healthz", nil)
	healthReq.RemoteAddr = "198.51.100.42:1234"
	healthRec := httptest.NewRecorder()
	srv.ServeHTTP(healthRec, healthReq)
	if healthRec.Code != http.StatusOK {
		t.Fatalf("expected /healthz 200, got %d", healthRec.Code)
	}
}
