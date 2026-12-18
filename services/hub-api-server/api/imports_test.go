package api

import (
	"fmt"
	"net/http"
	"strings"
	"testing"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// TestImportHappyPath: a deck with a commander imports ready, confirms with an intent, and the analysis gets the right cards.
func TestImportHappyPath(t *testing.T) {
	h := newHarness(t)
	status, imp := h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("POST /imports = %d, want 201", status)
	}
	if imp.Status != publicapi.ImportStatusReady {
		t.Fatalf("status = %s, want ready", imp.Status)
	}
	p := imp.Preview
	if p == nil {
		t.Fatal("preview is missing")
	}
	check := func(name string, got, want any) {
		t.Helper()
		if fmt.Sprint(got) != fmt.Sprint(want) {
			t.Errorf("preview.%s = %v, want %v", name, got, want)
		}
	}
	check("deck_name", p.DeckName, "Test Deck")
	check("card_count", p.CardCount, 99)
	check("line_count", *p.LineCount, 99)
	check("matched_count", p.MatchedCount, 99)
	check("maybe_count", p.MaybeCount, 0)
	check("color_identity", p.ColorIdentity, []string{"W", "U"})
	check("off_color_count", p.OffColorCount, 1)
	check("two_card_combos", p.TwoCardCombos, 1)
	check("edh_bracket", *p.EdhBracket, 3)
	if len(p.GameChangers) != 1 || p.GameChangers[0].Name != mainName(7) {
		t.Errorf("game_changers = %+v, want one card named %q", p.GameChangers, mainName(7))
	}
	if len(p.Commanders) != 1 || p.Commanders[0].Name != "Test Commander" {
		t.Errorf("commanders = %+v, want Test Commander", p.Commanders)
	}
	if imp.PendingChoices == nil || imp.PendingChoices.NeedsCommander || len(imp.PendingChoices.Unresolved) != 0 {
		t.Errorf("pending_choices = %+v, want nothing open", imp.PendingChoices)
	}

	status, done := h.answer(imp.Id, map[string]any{"intent": map[string]any{"target_bracket": 3}})
	if status != http.StatusOK {
		t.Fatalf("answers = %d, want 200", status)
	}
	if done.Status != publicapi.ImportStatusDone || done.DeckId == nil {
		t.Fatalf("import = status %s deck %v, want done with a deck", done.Status, done.DeckId)
	}

	versionID := h.scalar(`SELECT current_version_id FROM app.decks WHERE id = $1`, *done.DeckId)
	req := h.analysis.lastAnalyse
	if req.DeckVersionId != versionID {
		t.Errorf("analysis deck_version_id = %d, want %d", req.DeckVersionId, versionID)
	}
	if req.Intent.TargetBracket == nil || *req.Intent.TargetBracket != 3 {
		t.Errorf("analysis intent = %+v, want target_bracket 3", req.Intent)
	}
	if req.Settings.ExtraTurnThreshold != 2 {
		t.Errorf("analysis extra_turn_threshold = %d, want 2", req.Settings.ExtraTurnThreshold)
	}
	commanders, mains := 0, 0
	for _, c := range req.Cards {
		switch c.Board {
		case commonapi.BoardCommander:
			commanders++
			if c.OracleId != "cmdr-1" || c.Qty != 1 {
				t.Errorf("commander card = %+v, want cmdr-1 x1", c)
			}
		case commonapi.BoardMain:
			mains++
		}
	}
	if len(req.Cards) != 99 || commanders != 1 || mains != 98 {
		t.Errorf("analysis got %d cards (%d commander, %d main), want 99 (1, 98)", len(req.Cards), commanders, mains)
	}
}

// TestImportNeedsCommander: a deck with no commander needs input, offers the legendary creatures, and is done once one is picked.
func TestImportNeedsCommander(t *testing.T) {
	h := newHarness(t)
	h.importer.deck = fixtureDeck("No Commander Deck", false)
	status, imp := h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("POST /imports = %d, want 201", status)
	}
	if imp.Status != publicapi.ImportStatusNeedsInput {
		t.Fatalf("status = %s, want needs_input", imp.Status)
	}
	pc := imp.PendingChoices
	if pc == nil || !pc.NeedsCommander {
		t.Fatalf("pending_choices = %+v, want needs_commander", pc)
	}
	found := false
	for _, c := range pc.CommanderCandidates {
		found = found || c.OracleId == "main-000"
	}
	if !found {
		t.Errorf("commander_candidates = %+v, want main-000", pc.CommanderCandidates)
	}

	// A card that isn't in the deck can't be the commander.
	if status, _ := h.answer(imp.Id, map[string]any{"commander_oracle_ids": []string{"cmdr-1"}}); status != http.StatusUnprocessableEntity {
		t.Errorf("answer with a card outside the deck = %d, want 422", status)
	}

	status, done := h.answer(imp.Id, map[string]any{"commander_oracle_ids": []string{"main-000"}})
	if status != http.StatusOK {
		t.Fatalf("answers = %d, want 200", status)
	}
	if done.Status != publicapi.ImportStatusDone || done.DeckId == nil {
		t.Fatalf("import = %s, want done with a deck", done.Status)
	}
	if got := len(h.analysis.lastAnalyse.Cards); got != 98 {
		t.Errorf("analysis got %d cards, want 98", got)
	}
	if h.analysis.lastAnalyse.Cards[0].Board != commonapi.BoardCommander {
		t.Errorf("first analysed card board = %s, want commander", h.analysis.lastAnalyse.Cards[0].Board)
	}
}

// TestImportAmbiguousCardPick: an ambiguous card needs a pick; picking one saves the deck with it.
func TestImportAmbiguousCardPick(t *testing.T) {
	h := newHarness(t)
	h.carddb.ambiguous[mainName(10)] = []string{"main-010", "alt-010"}
	status, imp := h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("POST /imports = %d, want 201", status)
	}
	if imp.Status != publicapi.ImportStatusNeedsInput {
		t.Fatalf("status = %s, want needs_input", imp.Status)
	}
	if imp.PendingChoices == nil || len(imp.PendingChoices.Unresolved) != 1 {
		t.Fatalf("pending_choices = %+v, want one unresolved card", imp.PendingChoices)
	}
	u := imp.PendingChoices.Unresolved[0]
	wantIndex := indexOfCard(t, h.importer.deck, mainName(10))
	if u.Index != wantIndex || u.Status != publicapi.UnresolvedCardStatusAmbiguous || len(u.Candidates) != 2 {
		t.Errorf("unresolved = %+v, want index %d, ambiguous, 2 candidates", u, wantIndex)
	}

	status, done := h.answer(imp.Id, map[string]any{
		"picks": []map[string]any{{"index": wantIndex, "oracle_id": "main-010"}},
	})
	if status != http.StatusOK {
		t.Fatalf("answers = %d, want 200", status)
	}
	if done.Status != publicapi.ImportStatusDone {
		t.Fatalf("status = %s, want done", done.Status)
	}
	if got := len(h.analysis.lastAnalyse.Cards); got != 99 {
		t.Errorf("analysis got %d cards, want 99 (the picked card is kept)", got)
	}
}

// TestImportAmbiguousCardDropped: a pick of null leaves the card out of the saved deck.
func TestImportAmbiguousCardDropped(t *testing.T) {
	h := newHarness(t)
	h.carddb.ambiguous[mainName(10)] = []string{"main-010", "alt-010"}
	status, imp := h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("POST /imports = %d, want 201", status)
	}
	wantIndex := indexOfCard(t, h.importer.deck, mainName(10))

	status, done := h.answer(imp.Id, map[string]any{
		"picks": []map[string]any{{"index": wantIndex, "oracle_id": nil}},
	})
	if status != http.StatusOK {
		t.Fatalf("answers = %d, want 200", status)
	}
	if done.Status != publicapi.ImportStatusDone {
		t.Fatalf("status = %s, want done", done.Status)
	}
	if got := len(h.analysis.lastAnalyse.Cards); got != 98 {
		t.Errorf("analysis got %d cards, want 98 (one dropped)", got)
	}
}

// TestImportUnsupportedSite: the importer's 422 comes back as 422 with the same code and site.
func TestImportUnsupportedSite(t *testing.T) {
	h := newHarness(t)
	var failure commonapi.Error
	failure.Error.Code = "unsupported_site"
	failure.Error.Message = "Moxfield links aren't supported yet."
	site := "moxfield"
	failure.Error.Site = &site
	h.importer.failWith = &failure

	status, body := h.call(http.MethodPost, "/api/v1/imports", map[string]string{"url": "https://www.moxfield.com/decks/abc"})
	if status != http.StatusUnprocessableEntity {
		t.Fatalf("POST /imports = %d, want 422", status)
	}
	var reply struct {
		Error struct {
			Code    string `json:"code"`
			Message string `json:"message"`
			Site    string `json:"site"`
		} `json:"error"`
	}
	decode(t, body, &reply)
	if reply.Error.Code != "unsupported_site" || reply.Error.Site != "moxfield" {
		t.Errorf("error = %+v, want unsupported_site for moxfield", reply.Error)
	}
}

// TestImportImporterDown: with the importer stopped, the import answers 503 and names the importer.
func TestImportImporterDown(t *testing.T) {
	h := newHarness(t)
	h.importer.srv.Close()

	status, body := h.call(http.MethodPost, "/api/v1/imports", map[string]string{"url": archidektURL})
	if status != http.StatusServiceUnavailable {
		t.Fatalf("POST /imports = %d, want 503", status)
	}
	var reply struct {
		Error struct {
			Code    string `json:"code"`
			Service string `json:"service"`
		} `json:"error"`
	}
	decode(t, body, &reply)
	if reply.Error.Code != "service_unavailable" || reply.Error.Service != "importer" {
		t.Errorf("error = %+v, want service_unavailable for importer", reply.Error)
	}
}

// TestImportBadInput: a missing link, a bad body, an unknown import and a second answer all get their codes.
func TestImportBadInput(t *testing.T) {
	h := newHarness(t)

	if status, _ := h.call(http.MethodPost, "/api/v1/imports", map[string]string{"url": "  "}); status != http.StatusUnprocessableEntity {
		t.Errorf("empty link = %d, want 422", status)
	}
	raw, err := http.Post(h.api.URL+"/api/v1/imports", "application/json", strings.NewReader("{"))
	if err != nil {
		t.Fatal(err)
	}
	raw.Body.Close()
	if raw.StatusCode != http.StatusUnprocessableEntity {
		t.Errorf("malformed JSON = %d, want 422", raw.StatusCode)
	}

	if status, _ := h.call(http.MethodGet, "/api/v1/imports/9999", nil); status != http.StatusNotFound {
		t.Errorf("GET unknown import = %d, want 404", status)
	}
	if status, _ := h.call(http.MethodPost, "/api/v1/imports/9999/answers", map[string]any{}); status != http.StatusNotFound {
		t.Errorf("answers for unknown import = %d, want 404", status)
	}

	status, imp := h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("POST /imports = %d, want 201", status)
	}
	if status, _ := h.answer(imp.Id, map[string]any{}); status != http.StatusOK {
		t.Fatalf("first answer = %d, want 200", status)
	}
	if status, _ := h.call(http.MethodPost, fmt.Sprintf("/api/v1/imports/%d/answers", imp.Id), map[string]any{}); status != http.StatusConflict {
		t.Errorf("answer after done = %d, want 409", status)
	}
}

// TestDeleteImport: an unfinished import can be discarded; a finished one is refused with 409.
func TestDeleteImport(t *testing.T) {
	h := newHarness(t)
	status, imp := h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("import = %d, want 201", status)
	}
	path := fmt.Sprintf("/api/v1/imports/%d", imp.Id)
	if status, _ := h.call(http.MethodDelete, path, nil); status != http.StatusNoContent {
		t.Fatalf("DELETE unfinished import = %d, want 204", status)
	}
	if status, _ := h.call(http.MethodGet, path, nil); status != http.StatusNotFound {
		t.Errorf("GET after delete = %d, want 404", status)
	}
	if status, _ := h.call(http.MethodDelete, path, nil); status != http.StatusNotFound {
		t.Errorf("second DELETE = %d, want 404", status)
	}

	importAndSave(t, h)
	done := h.scalar(`SELECT max(id) FROM app.imports WHERE status = 'done'`)
	if status, _ := h.call(http.MethodDelete, fmt.Sprintf("/api/v1/imports/%d", done), nil); status != http.StatusConflict {
		t.Errorf("DELETE finished import = %d, want 409", status)
	}
}
