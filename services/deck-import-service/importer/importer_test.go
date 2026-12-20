package importer

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"mtgviz/libs/go-contracts/commonapi"
)

// fixtureDir is where the Archidekt replay files live, relative to this package.
const fixtureDir = "../../../fixtures/archidekt"

const publicDeckID = "29094880"

// readFixture returns the bytes of one file in fixtures/archidekt.
func readFixture(t *testing.T, name string) []byte {
	t.Helper()
	b, err := os.ReadFile(filepath.Join(fixtureDir, name))
	if err != nil {
		t.Fatalf("read fixture %s: %v", name, err)
	}
	return b
}

// replay is one canned answer for the fake Archidekt API.
type replay struct {
	body   []byte
	status int
	delay  time.Duration
}

// fakeArchidekt serves /api/decks/{id}/ from a table. Unknown ids get a 404.
func fakeArchidekt(t *testing.T, answers map[string]replay) *httptest.Server {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		id := strings.TrimSuffix(strings.TrimPrefix(r.URL.Path, "/api/decks/"), "/")
		a, ok := answers[id]
		if !ok {
			w.WriteHeader(http.StatusNotFound)
			_, _ = w.Write([]byte(`{"error": "Not found"}`))
			return
		}
		if a.delay > 0 {
			select {
			case <-r.Context().Done():
				return
			case <-time.After(a.delay):
			}
		}
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(a.status)
		_, _ = w.Write(a.body)
	}))
	t.Cleanup(srv.Close)
	return srv
}

// standardAnswers maps deck ids to the fixtures used across the tests.
func standardAnswers(t *testing.T) map[string]replay {
	return map[string]replay{
		publicDeckID: {body: readFixture(t, "deck-public.json"), status: 200},
		"111":        {body: readFixture(t, "deck-with-maybe.json"), status: 200},
		"222":        {body: readFixture(t, "deck-no-commander.json"), status: 200},
		"333":        {body: readFixture(t, "deck-private.json"), status: 200},
		"444":        {body: readFixture(t, "not-found.json"), status: 404},
		"555":        {body: []byte(`{"detail":"boom"}`), status: 500},
		"666":        {body: readFixture(t, "deck-public.json"), status: 200, delay: 2 * time.Second},
	}
}

// asImportError returns the *ImportError inside err, or fails the test.
func asImportError(t *testing.T, err error) *ImportError {
	t.Helper()
	var ie *ImportError
	if !errors.As(err, &ie) {
		t.Fatalf("want *ImportError, got %v", err)
	}
	return ie
}

func TestParseDeckURLValid(t *testing.T) {
	cases := []string{
		"https://archidekt.com/decks/29094880",
		"http://archidekt.com/decks/29094880",
		"archidekt.com/decks/29094880",
		"www.archidekt.com/decks/29094880",
		"https://www.archidekt.com/decks/29094880/",
		"https://archidekt.com/decks/29094880/korvold-land-sacrifice",
		"https://archidekt.com/decks/29094880/korvold-land-sacrifice/",
		"https://archidekt.com/decks/29094880?utm=x",
		"https://archidekt.com/decks/29094880#cards",
		"  https://archidekt.com/decks/29094880  ",
		"\thttps://archidekt.com/decks/29094880\n",
		"https://archidekt.com/decks/29094880/korvold/?view=1#top",
		"HTTPS://ARCHIDEKT.COM/decks/29094880",
		"archidekt.com/decks/29094880/",
	}
	for _, raw := range cases {
		site, id, err := ParseDeckURL(raw)
		if err != nil {
			t.Errorf("%q: unexpected error %v", raw, err)
			continue
		}
		if site != "archidekt" || id != publicDeckID {
			t.Errorf("%q: got site %q id %q", raw, site, id)
		}
	}
}

func TestParseDeckURLRejected(t *testing.T) {
	cases := []struct {
		raw      string
		wantCode string
		wantSite string
	}{
		{"moxfield.com/decks/abc", CodeUnsupportedSite, "moxfield"},
		{"https://edhrec.com/deckpreview/x", CodeUnsupportedSite, "edhrec"},
		{"tappedout.net/mtg-decks/x/", CodeUnsupportedSite, "tappedout"},
		{"deckstats.net/decks/1/x", CodeUnsupportedSite, "deckstats"},
		{"https://mtggoldfish.com/deck/1", CodeUnsupportedSite, "mtggoldfish"},
		{"https://example.com/decks/1", CodeUnsupportedSite, "other"},
		{"archidekt.com/search/decks", CodeInvalidURL, ""},
		{"archidekt.com/decks/abc", CodeInvalidURL, ""},
		{"not a url", CodeInvalidURL, ""},
		{"", CodeInvalidURL, ""},
		{"ftp://archidekt.com/decks/1", CodeInvalidURL, ""},
	}
	for _, c := range cases {
		_, _, err := ParseDeckURL(c.raw)
		ie := asImportError(t, err)
		if ie.Code != c.wantCode || ie.Site != c.wantSite {
			t.Errorf("%q: got code %q site %q, want %q %q", c.raw, ie.Code, ie.Site, c.wantCode, c.wantSite)
		}
	}
}

func TestParseDeckURLMessages(t *testing.T) {
	_, _, err := ParseDeckURL("moxfield.com/decks/abc")
	if got := asImportError(t, err).Message; got != "Moxfield links aren't supported yet. Only Archidekt links work in this version." {
		t.Errorf("moxfield message: %q", got)
	}
	_, _, err = ParseDeckURL("https://edhrec.com/deckpreview/x")
	if got := asImportError(t, err).Message; got != "EDHREC links can't be imported. Open the deck on Archidekt and paste that link." {
		t.Errorf("edhrec message: %q", got)
	}
	_, _, err = ParseDeckURL("tappedout.net/mtg-decks/x/")
	if got := asImportError(t, err).Message; got != "TappedOut links aren't supported yet. Only Archidekt links work in this version." {
		t.Errorf("tappedout message: %q", got)
	}
	_, _, err = ParseDeckURL("https://example.com/decks/1")
	if got := asImportError(t, err).Message; got != "Only Archidekt deck links work in this version, like https://archidekt.com/decks/123456." {
		t.Errorf("other message: %q", got)
	}
	_, _, err = ParseDeckURL("archidekt.com/search/decks")
	if got := asImportError(t, err).Message; got != "That Archidekt link isn't a deck page. Open the deck and copy its address." {
		t.Errorf("deck page message: %q", got)
	}
}

func TestMapPublicDeck(t *testing.T) {
	deck, err := MapArchidekt(readFixture(t, "deck-public.json"), "https://archidekt.com/decks/29094880")
	if err != nil {
		t.Fatal(err)
	}
	if deck.Source != commonapi.Archidekt || deck.SourceUrl != "https://archidekt.com/decks/29094880" {
		t.Errorf("source fields: %q %q", deck.Source, deck.SourceUrl)
	}
	if deck.SourceDeckId == nil || *deck.SourceDeckId != publicDeckID {
		t.Errorf("source_deck_id: %v", deck.SourceDeckId)
	}
	if deck.Name != "Korvold Land Sacrifice" {
		t.Errorf("name: %q", deck.Name)
	}
	if deck.EdhBracket != nil {
		t.Errorf("edh_bracket should be null, got %d", *deck.EdhBracket)
	}
	var commanders []commonapi.CardRef
	total := 0
	for _, c := range deck.Cards {
		if c.Board == commonapi.BoardMaybe {
			t.Errorf("unexpected maybe card %q", c.Name)
		}
		if c.ScryfallId == nil || c.OracleId == nil {
			t.Errorf("card %q missing scryfall_id or oracle_id", c.Name)
		}
		if c.Board == commonapi.BoardCommander {
			commanders = append(commanders, c)
		}
		if c.Board == commonapi.BoardCommander || c.Board == commonapi.BoardMain {
			total += c.Qty
		}
	}
	if len(commanders) != 1 {
		t.Fatalf("want 1 commander, got %d", len(commanders))
	}
	if commanders[0].Name != "Korvold, Fae-Cursed King" || *commanders[0].OracleId != "9ae669dd-7e60-4649-b96e-35da28be641a" {
		t.Errorf("commander: %q %q", commanders[0].Name, *commanders[0].OracleId)
	}
	if total != 100 {
		t.Errorf("commander + main quantities: got %d, want 100", total)
	}
}

func TestMapDeckWithMaybe(t *testing.T) {
	deck, err := MapArchidekt(readFixture(t, "deck-with-maybe.json"), "u")
	if err != nil {
		t.Fatal(err)
	}
	maybe, total := 0, 0
	for _, c := range deck.Cards {
		switch c.Board {
		case commonapi.BoardMaybe:
			maybe++
		case commonapi.BoardCommander, commonapi.BoardMain:
			total += c.Qty
		}
	}
	if maybe != 2 {
		t.Errorf("maybe cards: got %d, want 2", maybe)
	}
	if total != 98 {
		t.Errorf("commander + main quantities: got %d, want 98", total)
	}
}

func TestMapDeckNoCommander(t *testing.T) {
	deck, err := MapArchidekt(readFixture(t, "deck-no-commander.json"), "u")
	if err != nil {
		t.Fatal(err)
	}
	for _, c := range deck.Cards {
		if c.Board == commonapi.BoardCommander {
			t.Errorf("unexpected commander %q", c.Name)
		}
	}
}

func TestMapPrivateDeck(t *testing.T) {
	_, err := MapArchidekt(readFixture(t, "deck-private.json"), "u")
	if ie := asImportError(t, err); ie.Code != CodeDeckNotPublic {
		t.Errorf("code %q, want deck_not_public", ie.Code)
	}
}

func TestMapBadJSON(t *testing.T) {
	_, err := MapArchidekt([]byte(`{"detail":"Not found."}`), "u")
	if ie := asImportError(t, err); ie.Code != CodeFetchFailed {
		t.Errorf("code %q, want fetch_failed", ie.Code)
	}
}

func TestFetchNotFoundIsNotPublic(t *testing.T) {
	srv := fakeArchidekt(t, standardAnswers(t))
	f := NewFetcher(srv.URL, nil)
	_, err := f.Fetch(context.Background(), "444")
	if ie := asImportError(t, err); ie.Code != CodeDeckNotPublic {
		t.Errorf("code %q, want deck_not_public", ie.Code)
	}
}

func TestFetchServerErrorIsFetchFailed(t *testing.T) {
	srv := fakeArchidekt(t, standardAnswers(t))
	f := NewFetcher(srv.URL, nil)
	_, err := f.Fetch(context.Background(), "555")
	ie := asImportError(t, err)
	if ie.Code != CodeFetchFailed || ie.Message != "Couldn't read the deck from Archidekt (HTTP 500)." {
		t.Errorf("got %q %q", ie.Code, ie.Message)
	}
}

func TestFetchOversizedResponseIsFetchFailed(t *testing.T) {
	oversized := bytes.Repeat([]byte(" "), maxResponseBytes+1)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write(oversized)
	}))
	defer srv.Close()
	f := NewFetcher(srv.URL, nil)
	_, err := f.Fetch(context.Background(), publicDeckID)
	if ie := asImportError(t, err); ie.Code != CodeFetchFailed {
		t.Errorf("code %q, want fetch_failed", ie.Code)
	}
}

func TestFetchTimeout(t *testing.T) {
	srv := fakeArchidekt(t, standardAnswers(t))
	f := NewFetcher(srv.URL, nil)
	f.HTTP.Timeout = 200 * time.Millisecond
	_, err := f.Fetch(context.Background(), "666")
	if ie := asImportError(t, err); ie.Code != CodeFetchTimeout {
		t.Errorf("code %q, want fetch_timeout", ie.Code)
	}
}

func TestFetchSendsHeaders(t *testing.T) {
	var ua, accept string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		ua = r.Header.Get("User-Agent")
		accept = r.Header.Get("Accept")
		_, _ = w.Write(readFixture(t, "deck-public.json"))
	}))
	defer srv.Close()
	f := NewFetcher(srv.URL+"/", nil)
	if _, err := f.Fetch(context.Background(), publicDeckID); err != nil {
		t.Fatal(err)
	}
	if ua != "MTGDeckVisualiser/0.1" || accept != "application/json" {
		t.Errorf("headers: user-agent %q accept %q", ua, accept)
	}
}

// testPool returns a pool on TEST_DATABASE_URL, or skips the test when it is unset.
func testPool(t *testing.T) *pgxpool.Pool {
	t.Helper()
	dsn := os.Getenv("TEST_DATABASE_URL")
	if dsn == "" {
		t.Skip("TEST_DATABASE_URL not set; skipping database part")
	}
	pool, err := pgxpool.New(context.Background(), dsn)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(pool.Close)
	return pool
}

func countCacheRows(t *testing.T, pool *pgxpool.Pool) int {
	t.Helper()
	var n int
	if err := pool.QueryRow(context.Background(), `SELECT count(*) FROM importer.fetch_cache`).Scan(&n); err != nil {
		t.Fatal(err)
	}
	return n
}

func TestHandlerPublicDeck(t *testing.T) {
	pool := testPool(t)
	srv := fakeArchidekt(t, standardAnswers(t))
	h := NewServer(NewFetcher(srv.URL, NewCache(pool))).Handler()

	before := countCacheRows(t, pool)
	rec := postFetch(h, `{"url":"https://archidekt.com/decks/29094880"}`)
	if rec.Code != http.StatusOK {
		t.Fatalf("status %d: %s", rec.Code, rec.Body.String())
	}
	var deck commonapi.NormalisedDeck
	if err := json.Unmarshal(rec.Body.Bytes(), &deck); err != nil {
		t.Fatalf("response is not a NormalisedDeck: %v", err)
	}
	if len(deck.Cards) == 0 {
		t.Error("no cards in response")
	}
	if after := countCacheRows(t, pool); after-before != 1 {
		t.Errorf("fetch_cache rows added: %d, want 1", after-before)
	}
}

func TestHandlerMoxfieldIsUnsupported(t *testing.T) {
	h := NewServer(NewFetcher("http://127.0.0.1:1", nil)).Handler()
	rec := postFetch(h, `{"url":"https://www.moxfield.com/decks/abc"}`)
	if rec.Code != http.StatusUnprocessableEntity {
		t.Fatalf("status %d", rec.Code)
	}
	var body commonapi.Error
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatal(err)
	}
	if body.Error.Code != CodeUnsupportedSite || body.Error.Site == nil || *body.Error.Site != "moxfield" {
		t.Errorf("error body: %+v", body.Error)
	}
}

func TestHandlerPrivateDeckWritesCacheRow(t *testing.T) {
	pool := testPool(t)
	srv := fakeArchidekt(t, standardAnswers(t))
	h := NewServer(NewFetcher(srv.URL, NewCache(pool))).Handler()

	before := countCacheRows(t, pool)
	rec := postFetch(h, `{"url":"https://archidekt.com/decks/333"}`)
	if rec.Code != http.StatusUnprocessableEntity || !strings.Contains(rec.Body.String(), CodeDeckNotPublic) {
		t.Fatalf("status %d body %s", rec.Code, rec.Body.String())
	}
	if after := countCacheRows(t, pool); after-before != 1 {
		t.Errorf("fetch_cache rows added: %d, want 1", after-before)
	}
}

func TestHealthAndSources(t *testing.T) {
	h := NewServer(NewFetcher("http://127.0.0.1:1", nil)).Handler()

	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/health", nil))
	if rec.Code != http.StatusOK || !strings.Contains(rec.Body.String(), `"status":"ok"`) {
		t.Errorf("health: %d %s", rec.Code, rec.Body.String())
	}

	rec = httptest.NewRecorder()
	h.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/sources", nil))
	var out struct {
		Sources []struct {
			ID     string `json:"id"`
			Status string `json:"status"`
		} `json:"sources"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &out); err != nil {
		t.Fatal(err)
	}
	want := map[string]string{
		"archidekt": "supported", "moxfield": "coming_later", "tappedout": "coming_later",
		"deckstats": "coming_later", "mtggoldfish": "coming_later", "edhrec": "coming_later",
	}
	if len(out.Sources) != len(want) {
		t.Fatalf("sources: %d", len(out.Sources))
	}
	for _, s := range out.Sources {
		if want[s.ID] != s.Status {
			t.Errorf("%s: status %s, want %s", s.ID, s.Status, want[s.ID])
		}
	}
}

// postFetch sends one POST /fetch to the handler and returns the recorded response.
func postFetch(h http.Handler, body string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(http.MethodPost, "/fetch", bytes.NewBufferString(body))
	req.Header.Set("Content-Type", "application/json")
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

// Regression: a real deck (archidekt.com/decks/22821129) puts 18 cards in Sideboard, Maybeboard and an
// excluded "Expensive" category. Only the primary (first) category decides, and Sideboard never counts.
func TestMapArchidektPrimaryCategoryDecides(t *testing.T) {
	deck, err := MapArchidekt(readFixture(t, "deck-sideboard.json"), "u")
	if err != nil {
		t.Fatal(err)
	}
	inDeck, maybe := 0, 0
	for _, c := range deck.Cards {
		if c.Board == "maybe" {
			maybe += c.Qty
		} else {
			inDeck += c.Qty
		}
	}
	if inDeck != 100 || maybe != 18 {
		t.Fatalf("want 100 in deck and 18 maybe, got %d and %d", inDeck, maybe)
	}
}
