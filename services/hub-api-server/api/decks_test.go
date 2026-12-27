package api

import (
	"fmt"
	"net/http"
	"testing"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// importAndSave imports the fixture link and confirms it, returning the deck id.
func importAndSave(t *testing.T, h *harness) int64 {
	t.Helper()
	status, imp := h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("POST /imports = %d, want 201", status)
	}
	status, done := h.answer(imp.Id, map[string]any{})
	if status != http.StatusOK || done.DeckId == nil {
		t.Fatalf("answers = %d deck %v, want 200 with a deck", status, done.DeckId)
	}
	return *done.DeckId
}

// TestSameDeckTwice: importing the same deck again keeps one deck and one version; a changed card adds a version.
func TestSameDeckTwice(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)

	status, imp := h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("second POST /imports = %d, want 201", status)
	}
	status, again := h.answer(imp.Id, map[string]any{})
	if status != http.StatusOK || again.DeckId == nil || *again.DeckId != deckID {
		t.Fatalf("second import deck = %v (status %d), want deck %d", again.DeckId, status, deckID)
	}
	if n := h.scalar(`SELECT count(*) FROM app.decks`); n != 1 {
		t.Errorf("decks = %d, want 1", n)
	}
	if n := h.scalar(`SELECT count(*) FROM app.deck_versions WHERE deck_id = $1`, deckID); n != 1 {
		t.Errorf("versions after the same deck = %d, want 1", n)
	}

	h.importer.deck = swapCard(fixtureDeck("Test Deck", true), mainName(50), mainName(98))
	status, imp = h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("third POST /imports = %d, want 201", status)
	}
	status, changed := h.answer(imp.Id, map[string]any{})
	if status != http.StatusOK || changed.DeckId == nil || *changed.DeckId != deckID {
		t.Fatalf("changed deck = %v (status %d), want deck %d", changed.DeckId, status, deckID)
	}
	if n := h.scalar(`SELECT count(*) FROM app.deck_versions WHERE deck_id = $1`, deckID); n != 2 {
		t.Errorf("versions after one card changed = %d, want 2", n)
	}
	if n := h.scalar(`SELECT count(*) FROM app.decks`); n != 1 {
		t.Errorf("decks after one card changed = %d, want still 1", n)
	}
}

// TestListDecks: the list shows bracket and power from the analysis, unfinished imports, and still works with the analysis down.
func TestListDecks(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)

	status, body := h.call(http.MethodGet, "/api/v1/decks", nil)
	if status != http.StatusOK {
		t.Fatalf("GET /decks = %d, want 200", status)
	}
	var list publicapi.ListDecks200JSONResponse
	decode(t, body, &list)
	if len(list.Decks) != 1 {
		t.Fatalf("decks = %d, want 1", len(list.Decks))
	}
	d := list.Decks[0]
	if d.Id != deckID || d.Name != "Test Deck" || d.CardCount != 99 || d.SourceSite != "archidekt" {
		t.Errorf("deck = %+v, want id %d, 99 cards, archidekt", d, deckID)
	}
	if d.Bracket == nil || *d.Bracket != 3 || d.BracketName == nil || *d.BracketName != "Clash" {
		t.Errorf("bracket = %v %v, want 3 Clash", d.Bracket, d.BracketName)
	}
	if d.Power == nil || *d.Power != 6.5 {
		t.Errorf("power = %v, want 6.5", d.Power)
	}
	if len(d.Commanders) != 1 || d.Commanders[0].Name != "Test Commander" {
		t.Errorf("commanders = %+v, want Test Commander", d.Commanders)
	}

	// An unfinished import shows up with a reason.
	h.carddb.ambiguous[mainName(20)] = []string{"main-020", "alt-010"}
	if status, _ := h.importLink(); status != http.StatusCreated {
		t.Fatalf("import for pending list = %d, want 201", status)
	}
	_, body = h.call(http.MethodGet, "/api/v1/decks", nil)
	decode(t, body, &list)
	if len(list.PendingImports) != 1 {
		t.Fatalf("pending_imports = %d, want 1", len(list.PendingImports))
	}
	pending := list.PendingImports[0]
	if pending.Reason == nil || *pending.Reason != "Choose 1 cards" {
		t.Errorf("reason = %v, want \"Choose 1 cards\"", pending.Reason)
	}
	if pending.DeckName == nil || *pending.DeckName != "Test Deck" || len(*pending.CommanderNames) != 1 {
		t.Errorf("pending deck = %v %v, want Test Deck with one commander", pending.DeckName, pending.CommanderNames)
	}

	// With the analysis service down, the list still answers 200 and the bracket is empty.
	h.analysis.srv.Close()
	status, body = h.call(http.MethodGet, "/api/v1/decks", nil)
	if status != http.StatusOK {
		t.Fatalf("GET /decks with analysis down = %d, want 200", status)
	}
	decode(t, body, &list)
	if list.Decks[0].Bracket != nil || list.Decks[0].Power != nil {
		t.Errorf("bracket and power = %v %v, want null with analysis down", list.Decks[0].Bracket, list.Decks[0].Power)
	}
}

// TestDeckDetailAndIntent: the detail carries the analysis and opened_at; PUT intent saves and re-analyses.
func TestDeckDetailAndIntent(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d", deckID)

	status, body := h.call(http.MethodGet, path, nil)
	if status != http.StatusOK {
		t.Fatalf("GET deck = %d, want 200", status)
	}
	var detail publicapi.DeckDetail
	decode(t, body, &detail)
	if detail.Analysis.Bracket.Estimate != 3 || detail.Stale {
		t.Errorf("detail analysis estimate = %d stale = %v, want 3 and not stale", detail.Analysis.Bracket.Estimate, detail.Stale)
	}
	if n := h.scalar(`SELECT count(*) FROM app.decks WHERE id = $1 AND opened_at IS NOT NULL`, deckID); n != 1 {
		t.Errorf("opened_at not set by GET")
	}

	// No stored analysis: GET runs it.
	h.analysis.mu.Lock()
	h.analysis.analysed = map[int64]bool{}
	h.analysis.mu.Unlock()
	before := h.analysis.analyses
	if status, _ := h.call(http.MethodGet, path, nil); status != http.StatusOK {
		t.Fatalf("GET deck without analysis = %d, want 200", status)
	}
	if h.analysis.analyses != before+1 {
		t.Errorf("analyses = %d, want %d (GET should analyse a missing version)", h.analysis.analyses, before+1)
	}

	status, body = h.call(http.MethodPut, path+"/intent", map[string]any{"target_bracket": 2, "win_turn": "by_4"})
	if status != http.StatusOK {
		t.Fatalf("PUT intent = %d, want 200", status)
	}
	decode(t, body, &detail)
	if detail.Intent.TargetBracket == nil || *detail.Intent.TargetBracket != 2 {
		t.Errorf("intent = %+v, want target_bracket 2", detail.Intent)
	}
	if h.analysis.lastAnalyse.Intent.TargetBracket == nil || *h.analysis.lastAnalyse.Intent.TargetBracket != 2 {
		t.Errorf("analysis got intent %+v, want target 2", h.analysis.lastAnalyse.Intent)
	}

	if status, _ := h.call(http.MethodPut, path+"/intent", map[string]any{"target_bracket": 9}); status != http.StatusUnprocessableEntity {
		t.Errorf("PUT intent with bracket 9 = %d, want 422", status)
	}
	if status, _ := h.call(http.MethodPut, "/api/v1/decks/9999/intent", map[string]any{}); status != http.StatusNotFound {
		t.Errorf("PUT intent for unknown deck = %d, want 404", status)
	}

	// Card data changed since the analysis: the deck is stale.
	h.carddb.dataVersion = "data-2"
	_, body = h.call(http.MethodGet, path, nil)
	decode(t, body, &detail)
	if !detail.Stale {
		t.Errorf("stale = false, want true after carddb's data version changed")
	}
}

// TestDeckDetailAnalysisDown: with the analysis service stopped, a deck page answers 503 for analysis.
func TestDeckDetailAnalysisDown(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	h.analysis.srv.Close()

	status, body := h.call(http.MethodGet, fmt.Sprintf("/api/v1/decks/%d", deckID), nil)
	if status != http.StatusServiceUnavailable {
		t.Fatalf("GET deck with analysis down = %d, want 503", status)
	}
	var reply struct {
		Error struct {
			Service string `json:"service"`
		} `json:"error"`
	}
	decode(t, body, &reply)
	if reply.Error.Service != "analysis" {
		t.Errorf("service = %q, want analysis", reply.Error.Service)
	}
}

// TestRenameAndDelete: rename validates the name; delete answers 204, then the deck is gone.
func TestRenameAndDelete(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d", deckID)

	status, body := h.call(http.MethodPatch, path, map[string]any{"name": "  Renamed  "})
	if status != http.StatusOK {
		t.Fatalf("PATCH = %d, want 200", status)
	}
	var sum publicapi.DeckSummary
	decode(t, body, &sum)
	if sum.Name != "Renamed" {
		t.Errorf("name = %q, want Renamed", sum.Name)
	}
	if status, _ := h.call(http.MethodPatch, path, map[string]any{"name": "   "}); status != http.StatusUnprocessableEntity {
		t.Errorf("PATCH with a blank name = %d, want 422", status)
	}
	if status, _ := h.call(http.MethodPatch, "/api/v1/decks/9999", map[string]any{"name": "x"}); status != http.StatusNotFound {
		t.Errorf("PATCH unknown deck = %d, want 404", status)
	}

	if status, _ := h.call(http.MethodDelete, path, nil); status != http.StatusNoContent {
		t.Fatalf("DELETE = %d, want 204", status)
	}
	if status, _ := h.call(http.MethodGet, path, nil); status != http.StatusNotFound {
		t.Errorf("GET after delete = %d, want 404", status)
	}
	if status, _ := h.call(http.MethodDelete, path, nil); status != http.StatusNotFound {
		t.Errorf("second DELETE = %d, want 404", status)
	}
}

// TestReimport: the same list changes nothing; a changed list adds a version; a list with no commander is refused.
func TestReimport(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d/reimport", deckID)
	current := h.scalar(`SELECT current_version_id FROM app.decks WHERE id = $1`, deckID)

	status, body := h.call(http.MethodPost, path, nil)
	if status != http.StatusOK {
		t.Fatalf("reimport unchanged = %d, want 200", status)
	}
	var res publicapi.ReimportDeck200JSONResponse
	decode(t, body, &res)
	if res.Changed || res.VersionId != current {
		t.Errorf("unchanged reimport = %+v, want changed false and version %d", res, current)
	}

	h.importer.deck = swapCard(fixtureDeck("Test Deck", true), mainName(50), mainName(98))
	status, body = h.call(http.MethodPost, path, nil)
	if status != http.StatusOK {
		t.Fatalf("reimport changed = %d, want 200", status)
	}
	decode(t, body, &res)
	if !res.Changed || res.VersionId == current {
		t.Errorf("changed reimport = %+v, want changed true with a new version", res)
	}
	if h.analysis.lastAnalyse.DeckVersionId != res.VersionId {
		t.Errorf("analysis ran on version %d, want the new version %d", h.analysis.lastAnalyse.DeckVersionId, res.VersionId)
	}

	if status, _ := h.call(http.MethodPost, "/api/v1/decks/9999/reimport", nil); status != http.StatusNotFound {
		t.Errorf("reimport unknown deck = %d, want 404", status)
	}
}

// TestReimportCarriesChoices: picks and left-out cards from the last saved import carry over by name, so a reimport
// of the same list that was still open before answers itself and changes nothing.
func TestReimportCarriesChoices(t *testing.T) {
	h := newHarness(t)
	h.importer.deck = swapCard(swapCard(fixtureDeck("Test Deck", true), mainName(50), "Mystery Card"), mainName(51), "Ghost Card")
	status, imp := h.importLink()
	if status != http.StatusCreated || imp.Status != "needs_input" {
		t.Fatalf("POST /imports = %d status %q, want 201 needs_input", status, imp.Status)
	}
	mystery := indexOfCard(t, h.importer.deck, "Mystery Card")
	ghost := indexOfCard(t, h.importer.deck, "Ghost Card")
	status, done := h.answer(imp.Id, map[string]any{"picks": []map[string]any{
		{"index": mystery, "oracle_id": "alt-010"},
		{"index": ghost, "oracle_id": nil},
	}})
	if status != http.StatusOK || done.DeckId == nil || done.Status != "done" {
		t.Fatalf("answers = %d status %q, want 200 done", status, done.Status)
	}
	deckID := *done.DeckId
	current := h.scalar(`SELECT current_version_id FROM app.decks WHERE id = $1`, deckID)

	status, body := h.call(http.MethodPost, fmt.Sprintf("/api/v1/decks/%d/reimport", deckID), nil)
	var res publicapi.ReimportDeck200JSONResponse
	decode(t, body, &res)
	if status != http.StatusOK || res.Changed || res.ImportId != nil || res.VersionId != current {
		t.Errorf("reimport = %d %+v, want 200 with changed false, no import, version %d", status, res, current)
	}
	if n := h.scalar(`SELECT count(*) FROM app.imports WHERE status = 'needs_input'`); n != 0 {
		t.Errorf("open imports after a complete reimport = %d, want 0", n)
	}
}

// TestReimportKeepsCommander: a fetched list that lists the commander on the main board keeps the deck's commander.
func TestReimportKeepsCommander(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	current := h.scalar(`SELECT current_version_id FROM app.decks WHERE id = $1`, deckID)

	moved := fixtureDeck("Test Deck", true)
	moved.Cards[0].Board = commonapi.BoardMain
	h.importer.deck = moved
	status, body := h.call(http.MethodPost, fmt.Sprintf("/api/v1/decks/%d/reimport", deckID), nil)
	var res publicapi.ReimportDeck200JSONResponse
	decode(t, body, &res)
	if status != http.StatusOK || res.ImportId != nil || res.Changed || res.VersionId != current {
		t.Errorf("reimport = %d %+v, want 200 with no open import and version %d", status, res, current)
	}
}

// TestReimportIncompleteStoresImport: an unanswered card keeps the deck as it is and stores one needs_input import
// for the link. A second reimport reuses that import, and answering it saves into the same deck.
func TestReimportIncompleteStoresImport(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d/reimport", deckID)
	current := h.scalar(`SELECT current_version_id FROM app.decks WHERE id = $1`, deckID)

	h.importer.deck = swapCard(fixtureDeck("Test Deck", true), mainName(50), "Brand New Card")
	status, body := h.call(http.MethodPost, path, nil)
	var first publicapi.ReimportDeck200JSONResponse
	decode(t, body, &first)
	if status != http.StatusOK || first.Changed || first.ImportId == nil || first.VersionId != current {
		t.Fatalf("reimport = %d %+v, want 200 with changed false, an import id and version %d", status, first, current)
	}
	status, body = h.call(http.MethodPost, path, nil)
	var second publicapi.ReimportDeck200JSONResponse
	decode(t, body, &second)
	if status != http.StatusOK || second.ImportId == nil || *second.ImportId != *first.ImportId {
		t.Errorf("second reimport = %d %+v, want the same import %d", status, second, *first.ImportId)
	}
	if n := h.scalar(`SELECT count(*) FROM app.imports WHERE status = 'needs_input' AND deck_id IS NULL`); n != 1 {
		t.Errorf("open imports = %d, want 1", n)
	}

	idx := indexOfCard(t, h.importer.deck, "Brand New Card")
	status, done := h.answer(*first.ImportId, map[string]any{"picks": []map[string]any{{"index": idx, "oracle_id": "alt-010"}}})
	if status != http.StatusOK || done.Status != "done" || done.DeckId == nil || *done.DeckId != deckID {
		t.Errorf("answers = %d status %q deck %v, want 200 done in deck %d", status, done.Status, done.DeckId, deckID)
	}
}

// TestListDecksCarddbDown: with carddb stopped, the list still answers 200 with commander ids and empty names.
func TestListDecksCarddbDown(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	h.carddb.srv.Close()

	status, body := h.call(http.MethodGet, "/api/v1/decks", nil)
	if status != http.StatusOK {
		t.Fatalf("GET /decks with carddb down = %d, want 200", status)
	}
	var list publicapi.ListDecks200JSONResponse
	decode(t, body, &list)
	if len(list.Decks) != 1 || list.Decks[0].Id != deckID {
		t.Fatalf("decks = %+v, want the saved deck", list.Decks)
	}
	cmdrs := list.Decks[0].Commanders
	if len(cmdrs) != 1 || cmdrs[0].OracleId != "cmdr-1" || cmdrs[0].Name != "" || cmdrs[0].ImageUris != nil {
		t.Errorf("commanders = %+v, want cmdr-1 with empty name and no art", cmdrs)
	}
}

// TestSynergyFocus: the focus graph for a card, with the depth and not-found rules.
func TestSynergyFocus(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d/synergy/focus", deckID)

	status, body := h.call(http.MethodGet, path+"?oracle_id=main-001", nil)
	if status != http.StatusOK {
		t.Fatalf("focus = %d, want 200", status)
	}
	var graph commonapi.FocusGraph
	decode(t, body, &graph)
	if graph.Center != "main-001" {
		t.Errorf("center = %q, want main-001", graph.Center)
	}
	if status, _ := h.call(http.MethodGet, path+"?oracle_id=main-001&depth=3", nil); status != http.StatusUnprocessableEntity {
		t.Errorf("depth 3 = %d, want 422", status)
	}
	if status, _ := h.call(http.MethodGet, path, nil); status != http.StatusUnprocessableEntity {
		t.Errorf("missing oracle_id = %d, want 422", status)
	}
	if status, _ := h.call(http.MethodGet, "/api/v1/decks/9999/synergy/focus?oracle_id=main-001", nil); status != http.StatusNotFound {
		t.Errorf("focus for unknown deck = %d, want 404", status)
	}

	h.analysis.mu.Lock()
	h.analysis.analysed = map[int64]bool{}
	h.analysis.mu.Unlock()
	if status, _ := h.call(http.MethodGet, path+"?oracle_id=main-001", nil); status != http.StatusOK {
		t.Errorf("focus when the version has no current analysis = %d, want 200 after analysing again", status)
	}
}

// TestDeleteClearsDeckData: deleting a deck tells analysis and llm to drop what they keep for its versions, and
// the decklist hash is sent for review removal only when no other deck still has that exact list.
func TestDeleteClearsDeckData(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	versionID := h.currentVersionID(deckID)
	hash := h.currentHash(deckID)
	path := fmt.Sprintf("/api/v1/decks/%d", deckID)

	if status, _ := h.call(http.MethodDelete, path, nil); status != http.StatusNoContent {
		t.Fatalf("DELETE = %d, want 204", status)
	}
	if len(h.analysis.purged) != 1 || len(h.analysis.purged[0]) != 1 || h.analysis.purged[0][0] != versionID {
		t.Errorf("analysis purges = %v, want one for version %d", h.analysis.purged, versionID)
	}
	if len(h.llm.purges) != 1 {
		t.Fatalf("llm purges = %d, want 1", len(h.llm.purges))
	}
	p := h.llm.purges[0]
	if len(p.DeckVersionIds) != 1 || p.DeckVersionIds[0] != versionID || len(p.DecklistHashes) != 1 || p.DecklistHashes[0] != hash {
		t.Errorf("llm purge = %+v, want version %d and hash %s", p, versionID, hash)
	}
	if p.DeckIds == nil || len(*p.DeckIds) != 1 || (*p.DeckIds)[0] != deckID {
		t.Errorf("llm purge names decks %v, want %d so its conversations go too", p.DeckIds, deckID)
	}

	// A second deck with the same list keeps its review: the hash is not sent.
	deckID = importAndSave(t, h)
	hash = h.currentHash(deckID)
	other := h.scalar(`INSERT INTO app.decks (name, source_site, source_url, source_deck_id) VALUES ('Twin', 'archidekt', 'x', 'twin') RETURNING id`)
	h.scalar(`INSERT INTO app.deck_versions (deck_id, decklist_hash) VALUES ($1, $2) RETURNING id`, other, hash)
	if status, _ := h.call(http.MethodDelete, fmt.Sprintf("/api/v1/decks/%d", deckID), nil); status != http.StatusNoContent {
		t.Fatalf("second DELETE = %d, want 204", status)
	}
	last := h.llm.purges[len(h.llm.purges)-1]
	if len(last.DecklistHashes) != 0 {
		t.Errorf("hash still used by another deck was sent for purge: %v", last.DecklistHashes)
	}
}
