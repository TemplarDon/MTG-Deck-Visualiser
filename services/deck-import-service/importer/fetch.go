package importer

import (
	"context"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"net"
	"net/http"
	"strings"
	"time"
)

// DefaultBaseURL is the live Archidekt site. Tests point BaseURL at an httptest server.
const DefaultBaseURL = "https://archidekt.com"

// maxResponseBytes caps how much of an Archidekt response is read. A bigger reply is a fetch_failed.
const maxResponseBytes = 10 << 20 // 10 MB

// Fetcher reads one deck from the Archidekt API. Every attempt is written to Cache when it is set.
type Fetcher struct {
	BaseURL string
	HTTP    *http.Client
	Cache   *Cache // optional; nil means no cache rows are written
}

// NewFetcher returns a Fetcher with a 10 second timeout and no retries.
func NewFetcher(baseURL string, cache *Cache) *Fetcher {
	return &Fetcher{
		BaseURL: strings.TrimRight(baseURL, "/"),
		HTTP:    &http.Client{Timeout: 10 * time.Second},
		Cache:   cache,
	}
}

// Fetch does one GET for the deck and returns the response body.
// Failures come back as *ImportError: deck_not_public (404), fetch_timeout, or fetch_failed.
// A 200 body is returned as is; MapArchidekt checks it.
func (f *Fetcher) Fetch(ctx context.Context, deckID string) ([]byte, error) {
	apiURL := f.BaseURL + "/api/decks/" + deckID + "/"
	body, status, err := f.get(ctx, apiURL)
	f.Cache.Record(ctx, apiURL, "archidekt", status, body)
	if err != nil {
		return nil, err
	}
	if status == http.StatusNotFound {
		return nil, &ImportError{Code: CodeDeckNotPublic, Message: notPublicMessage}
	}
	if status != http.StatusOK {
		return nil, fetchFailed(status)
	}
	return body, nil
}

// get performs the request. It returns the status (0 when no response arrived), the body,
// and an *ImportError for timeouts and network errors.
func (f *Fetcher) get(ctx context.Context, apiURL string) ([]byte, int, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, apiURL, nil)
	if err != nil {
		return nil, 0, fetchFailed(0)
	}
	req.Header.Set("User-Agent", "MTGDeckVisualiser/0.1")
	req.Header.Set("Accept", "application/json")
	resp, err := f.HTTP.Do(req)
	if err != nil {
		return nil, 0, networkError(err)
	}
	defer resp.Body.Close()
	// Read one byte past the cap so an oversized reply can be told apart from one that fits exactly.
	body, err := io.ReadAll(io.LimitReader(resp.Body, maxResponseBytes+1))
	if err != nil {
		return nil, 0, networkError(err)
	}
	if len(body) > maxResponseBytes {
		return nil, resp.StatusCode, &ImportError{Code: CodeFetchFailed,
			Message: "The deck data from Archidekt is too large to import."}
	}
	return body, resp.StatusCode, nil
}

// networkError maps a transport error to fetch_timeout or fetch_failed.
func networkError(err error) error {
	var netErr net.Error
	if errors.Is(err, context.DeadlineExceeded) || (errors.As(err, &netErr) && netErr.Timeout()) {
		return &ImportError{Code: CodeFetchTimeout,
			Message: "Archidekt didn't answer within 10 seconds. Try again in a moment."}
	}
	slog.Warn("archidekt request failed", "err", err)
	return fetchFailed(0)
}

func fetchFailed(status int) error {
	return &ImportError{Code: CodeFetchFailed,
		Message: fmt.Sprintf("Couldn't read the deck from Archidekt (HTTP %d).", status)}
}
