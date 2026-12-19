package api

import (
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestGuard(t *testing.T) {
	ok := http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) { w.WriteHeader(http.StatusOK) })
	cases := []struct {
		name, method, host, origin, contentType string
		want                                    int
	}{
		{"read from the web app", "GET", "hub-api-server:8000", "", "", 200},
		{"read on this computer", "GET", "127.0.0.1:8000", "", "", 200},
		{"rebound name", "GET", "evil.example", "", "", 403},
		{"write from the app", "POST", "localhost:8000", "http://localhost:3000", "application/json; charset=utf-8", 200},
		{"write from another site", "POST", "localhost:8000", "https://evil.example", "application/json", 403},
		{"opaque origin", "POST", "localhost:8000", "null", "application/json", 403},
		{"plain text write", "POST", "localhost:8000", "", "text/plain", 415},
		{"bodiless write", "DELETE", "localhost:8000", "", "", 415},
	}
	for _, c := range cases {
		req := httptest.NewRequest(c.method, "/api/v1/decks", nil)
		req.Host = c.host
		if c.origin != "" {
			req.Header.Set("Origin", c.origin)
		}
		if c.contentType != "" {
			req.Header.Set("Content-Type", c.contentType)
		}
		rec := httptest.NewRecorder()
		Guard(ok).ServeHTTP(rec, req)
		if rec.Code != c.want {
			t.Errorf("%s: status %d, want %d", c.name, rec.Code, c.want)
		}
	}
}
