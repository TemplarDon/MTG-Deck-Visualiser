package carddb

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"

	"mtgviz/libs/go-contracts/carddbapi"
	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-platform"
)

// Oracle ids and printing ids from fixtures/cards-mini.sql.
const (
	solRingID       = "6ad8011d-3471-4369-9d68-b264cc027487"
	fireIceID       = "ae92942b-919c-4ea9-b693-85fcef765d5a"
	startFireID     = "48ba332b-36ce-4f1d-893c-a9ef77ffd482"
	delverID        = "edd531b9-f615-4399-8c8c-1c5e18c4acbf"
	boltID          = "4457ed35-7c10-48c8-9776-456485fdf070"
	familiarID      = "a7dc2e62-1c50-4ed7-b71f-2d782a447a5e"
	ovenID          = "8fa0fe02-2452-4386-8e0c-165757b0f0a3"
	mayhemID        = "4709f11c-aef8-45ac-b2bf-e640c568dfac"
	korvoldPrint    = "607c1793-8e5a-4ebf-87c6-7f9c99bbd29a"
	korvoldOracleID = "9ae669dd-7e60-4649-b96e-35da28be641a"
	unknownCardID   = "00000000-0000-0000-0000-000000000000"
)

// testEnv opens the test database and builds the real handler. It skips when TEST_DATABASE_URL is unset.
func testEnv(t *testing.T) (http.Handler, *pgxpool.Pool) {
	t.Helper()
	dsn := os.Getenv("TEST_DATABASE_URL")
	if dsn == "" {
		t.Skip("TEST_DATABASE_URL is not set")
	}
	pool, err := platform.NewPool(context.Background(), dsn)
	if err != nil {
		t.Fatalf("open test database: %v", err)
	}
	t.Cleanup(pool.Close)
	return Handler(NewStore(pool)), pool
}

// call sends one request through the handler and returns the recorder.
func call(t *testing.T, h http.Handler, method, path string, body any) *httptest.ResponseRecorder {
	t.Helper()
	var buf bytes.Buffer
	if body != nil {
		if err := json.NewEncoder(&buf).Encode(body); err != nil {
			t.Fatalf("encode body: %v", err)
		}
	}
	req := httptest.NewRequest(method, path, &buf)
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

// decode reads a JSON response into v and fails the test on a non-200 status unless want says otherwise.
func decode(t *testing.T, rec *httptest.ResponseRecorder, want int, v any) {
	t.Helper()
	if rec.Code != want {
		t.Fatalf("status %d, want %d: %s", rec.Code, want, rec.Body.String())
	}
	if v != nil {
		if err := json.Unmarshal(rec.Body.Bytes(), v); err != nil {
			t.Fatalf("decode %s: %v", rec.Body.String(), err)
		}
	}
}

func TestHealth(t *testing.T) {
	h, _ := testEnv(t)
	var got carddbapi.Health
	decode(t, call(t, h, http.MethodGet, "/health", nil), http.StatusOK, &got)
	if got.Status != carddbapi.Ok {
		t.Fatalf("status = %q, want ok", got.Status)
	}
}

func TestGetCardSolRing(t *testing.T) {
	h, _ := testEnv(t)
	var card commonapi.Card
	decode(t, call(t, h, http.MethodGet, "/cards/"+solRingID, nil), http.StatusOK, &card)
	if card.Name != "Sol Ring" {
		t.Fatalf("name = %q", card.Name)
	}
	if card.GameChanger {
		t.Error("game_changer = true, want false")
	}
	if !card.LegalCommander {
		t.Error("legal_commander = false, want true")
	}
	if card.OracleTags == nil || len(*card.OracleTags) == 0 {
		t.Error("oracle_tags is empty, want slugs")
	}
	if card.OracleTags != nil {
		tags := *card.OracleTags
		for i := 1; i < len(tags); i++ {
			if tags[i-1] > tags[i] {
				t.Errorf("oracle_tags not sorted: %v", tags)
				break
			}
		}
	}
}

func TestGetCardUnknownIs404(t *testing.T) {
	h, _ := testEnv(t)
	var body commonapi.Error
	decode(t, call(t, h, http.MethodGet, "/cards/"+unknownCardID, nil), http.StatusNotFound, &body)
	if body.Error.Code != "not_found" {
		t.Fatalf("code = %q, want not_found", body.Error.Code)
	}
}

func TestGetCardFacesForDoubleFacedCard(t *testing.T) {
	h, _ := testEnv(t)
	var card commonapi.Card
	decode(t, call(t, h, http.MethodGet, "/cards/"+delverID, nil), http.StatusOK, &card)
	if card.Faces == nil || len(*card.Faces) != 2 {
		t.Fatalf("faces = %v, want 2 faces", card.Faces)
	}
}

func TestResolve(t *testing.T) {
	h, _ := testEnv(t)
	refs := []commonapi.CardRef{
		{Qty: 1, Name: "Sol Ring", Board: commonapi.BoardMain},                                               // 0: exact_name
		{Qty: 1, Name: "fire", Board: commonapi.BoardMain},                                                   // 1: ambiguous
		{Qty: 1, Name: "insectile aberration", Board: commonapi.BoardMain},                                   // 2: face_name
		{Qty: 1, Name: "Lightning Bolt", Board: commonapi.BoardMain},                                         // 3: exact_name
		{Qty: 1, Name: "Sol Ring", Board: commonapi.BoardMain, Set: ptr("C21"), CollectorNumber: ptr("263")}, // 4: set_number
		{Qty: 1, Name: "Korvold", Board: commonapi.BoardMain, ScryfallId: ptr(korvoldPrint)},                 // 5: scryfall_id
		{Qty: 1, Name: "Sol Rnig", Board: commonapi.BoardMain},                                               // 6: not_found
	}
	var got struct {
		Results []commonapi.ResolvedRef `json:"results"`
	}
	decode(t, call(t, h, http.MethodPost, "/resolve", map[string]any{"refs": refs}), http.StatusOK, &got)
	if len(got.Results) != len(refs) {
		t.Fatalf("got %d results, want %d", len(got.Results), len(refs))
	}
	for i, r := range got.Results {
		if r.Index != i {
			t.Errorf("result %d has index %d: request order not kept", i, r.Index)
		}
	}

	r := got.Results[0]
	assertResolved(t, r, commonapi.ExactName, solRingID)
	if r.Name == nil || *r.Name != "Sol Ring" {
		t.Errorf("name = %v, want Sol Ring", r.Name)
	}

	r = got.Results[1]
	if r.Status != commonapi.ResolvedRefStatusAmbiguous {
		t.Fatalf("fire status = %s, want ambiguous", r.Status)
	}
	if r.Candidates == nil || len(*r.Candidates) != 2 {
		t.Fatalf("fire candidates = %v, want exactly 2", r.Candidates)
	}
	ids := map[string]bool{}
	for _, c := range *r.Candidates {
		ids[c.OracleId] = true
	}
	if !ids[fireIceID] || !ids[startFireID] {
		t.Errorf("fire candidates = %v, want Fire // Ice and Start // Fire", ids)
	}
	if (*r.Candidates)[0].Name > (*r.Candidates)[1].Name {
		t.Error("ambiguous candidates not sorted by name")
	}

	assertResolved(t, got.Results[2], commonapi.FaceName, delverID)
	assertResolved(t, got.Results[3], commonapi.ExactName, boltID)
	assertResolved(t, got.Results[4], commonapi.SetNumber, solRingID)
	assertResolved(t, got.Results[5], commonapi.ScryfallId, korvoldOracleID)

	r = got.Results[6]
	if r.Status != commonapi.ResolvedRefStatusNotFound {
		t.Fatalf("Sol Rnig status = %s, want not_found", r.Status)
	}
	if r.Candidates == nil {
		t.Fatal("Sol Rnig has no candidates")
	}
	found := false
	for _, c := range *r.Candidates {
		if c.OracleId == solRingID {
			found = true
		}
	}
	if !found {
		t.Errorf("Sol Rnig candidates %v do not include Sol Ring", *r.Candidates)
	}
}

func assertResolved(t *testing.T, r commonapi.ResolvedRef, by commonapi.ResolvedRefMatchedBy, oracleID string) {
	t.Helper()
	if r.Status != commonapi.ResolvedRefStatusResolved {
		t.Fatalf("result %d status = %s, want resolved", r.Index, r.Status)
	}
	if r.MatchedBy == nil || *r.MatchedBy != by {
		t.Errorf("result %d matched_by = %v, want %s", r.Index, r.MatchedBy, by)
	}
	if r.OracleId == nil || *r.OracleId != oracleID {
		t.Errorf("result %d oracle_id = %v, want %s", r.Index, r.OracleId, oracleID)
	}
	if r.Name == nil || *r.Name == "" {
		t.Errorf("result %d has no name", r.Index)
	}
}

func TestSearch(t *testing.T) {
	h, _ := testEnv(t)
	var got struct {
		Cards []commonapi.CardCandidate `json:"cards"`
	}
	decode(t, call(t, h, http.MethodGet, "/cards/search?q=sol&limit=5", nil), http.StatusOK, &got)
	if len(got.Cards) == 0 || got.Cards[0].Name != "Sol Ring" {
		t.Fatalf("search 'sol' first hit = %v, want Sol Ring first", got.Cards)
	}
	if len(got.Cards) > 5 {
		t.Errorf("got %d cards, limit was 5", len(got.Cards))
	}
	rec := call(t, h, http.MethodGet, "/cards/search?q=s", nil)
	if rec.Code != http.StatusBadRequest {
		t.Errorf("one-letter search status = %d, want 400", rec.Code)
	}
}

func TestPrinting(t *testing.T) {
	h, _ := testEnv(t)
	var p commonapi.Printing
	decode(t, call(t, h, http.MethodGet, "/printings/"+korvoldPrint, nil), http.StatusOK, &p)
	if p.Name != "Korvold, Fae-Cursed King" {
		t.Errorf("printing name = %q", p.Name)
	}
	rec := call(t, h, http.MethodGet, "/printings/"+unknownCardID, nil)
	decode(t, rec, http.StatusNotFound, nil)
}

func TestMatchCombos(t *testing.T) {
	h, _ := testEnv(t)
	type body struct {
		Combos []commonapi.Combo `json:"combos"`
	}
	ids := func(b body) []string {
		out := []string{}
		for _, c := range b.Combos {
			out = append(out, c.Id)
		}
		return out
	}

	var got body
	decode(t, call(t, h, http.MethodPost, "/combos/match",
		map[string]any{"oracle_ids": []string{familiarID, ovenID}}), http.StatusOK, &got)
	if l := ids(got); len(l) != 1 || l[0] != "fixture-1" {
		t.Fatalf("familiar + oven combos = %v, want [fixture-1]", l)
	}
	if got.Combos[0].CardCount != 2 {
		t.Errorf("fixture-1 card_count = %d, want 2", got.Combos[0].CardCount)
	}

	got = body{}
	decode(t, call(t, h, http.MethodPost, "/combos/match",
		map[string]any{"oracle_ids": []string{familiarID, ovenID, mayhemID}}), http.StatusOK, &got)
	if l := ids(got); len(l) != 2 || l[0] != "fixture-1" || l[1] != "fixture-3" {
		t.Fatalf("familiar + oven + mayhem combos = %v, want [fixture-1 fixture-3]", l)
	}

	got = body{}
	decode(t, call(t, h, http.MethodPost, "/combos/match",
		map[string]any{"oracle_ids": []string{familiarID}}), http.StatusOK, &got)
	if len(got.Combos) != 0 {
		t.Fatalf("familiar alone combos = %v, want none", ids(got))
	}
}

func TestBatchFindsAllAndMarksMissing(t *testing.T) {
	h, pool := testEnv(t)
	rows, err := pool.Query(context.Background(), `SELECT oracle_id FROM card.cards ORDER BY oracle_id LIMIT 100`)
	if err != nil {
		t.Fatal(err)
	}
	var ids []string
	for rows.Next() {
		var id string
		if err := rows.Scan(&id); err != nil {
			t.Fatal(err)
		}
		ids = append(ids, id)
	}
	rows.Close()
	if len(ids) < 100 {
		t.Fatalf("test database has %d cards, want at least 100", len(ids))
	}
	ids = append(ids, unknownCardID)

	body := map[string]any{"oracle_ids": ids}
	start := time.Now()
	rec := call(t, h, http.MethodPost, "/cards/batch", body)
	elapsed := time.Since(start)
	var got carddbapi.GetCardsBatch200JSONResponse
	decode(t, rec, http.StatusOK, &got)
	if len(got.Cards) != 100 {
		t.Errorf("found %d cards, want 100", len(got.Cards))
	}
	if len(got.Missing) != 1 || got.Missing[0] != unknownCardID {
		t.Errorf("missing = %v, want [%s]", got.Missing, unknownCardID)
	}
	if !testing.Short() && elapsed > 50*time.Millisecond {
		t.Errorf("batch of 101 ids took %s, want under 50ms", elapsed)
	}
}

func TestBatchRejectsTooManyIDs(t *testing.T) {
	h, _ := testEnv(t)
	ids := make([]string, maxIDs+1)
	for i := range ids {
		ids[i] = unknownCardID
	}
	decode(t, call(t, h, http.MethodPost, "/cards/batch", map[string]any{"oracle_ids": ids}), http.StatusBadRequest, nil)
}

func TestMetaVersions(t *testing.T) {
	h, _ := testEnv(t)
	var v struct {
		DataVersion string                  `json:"data_version"`
		Sources     []commonapi.DataVersion `json:"sources"`
	}
	decode(t, call(t, h, http.MethodGet, "/meta/versions", nil), http.StatusOK, &v)
	if len(v.Sources) != 5 {
		t.Fatalf("sources = %d, want 5", len(v.Sources))
	}
	if len(v.DataVersion) != 12 {
		t.Fatalf("data_version = %q, want 12 characters", v.DataVersion)
	}
}

func TestDataVersionEmptyIsNone(t *testing.T) {
	if got := dataVersion(nil); got != "none" {
		t.Fatalf("dataVersion(nil) = %q, want none", got)
	}
}
