package api

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"sync"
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

// importText posts a pasted decklist (and optional extra fields) and returns the status and the import.
func importText(h *harness, fields map[string]any) (int, publicapi.Import) {
	h.t.Helper()
	status, body := h.call(http.MethodPost, "/api/v1/imports", fields)
	var imp publicapi.Import
	if status == http.StatusCreated {
		decode(h.t, body, &imp)
	}
	return status, imp
}

// TestImportTextReachesSavedDeck: a pasted decklist imports ready, confirms into a new deck with no link, and
// the import reports source "text" with an empty url.
func TestImportTextReachesSavedDeck(t *testing.T) {
	h := newHarness(t)
	status, imp := importText(h, map[string]any{"text": "1 Test Commander\n98 Main"})
	if status != http.StatusCreated {
		t.Fatalf("POST /imports with text = %d, want 201", status)
	}
	if imp.Status != publicapi.ImportStatusReady {
		t.Fatalf("status = %s, want ready", imp.Status)
	}
	if imp.Source == nil || *imp.Source != publicapi.Text {
		t.Errorf("source = %v, want text", imp.Source)
	}
	if imp.Url != "" {
		t.Errorf("url = %q, want empty for a pasted list", imp.Url)
	}
	if imp.Preview == nil || imp.Preview.CardCount != 99 {
		t.Fatalf("preview = %+v, want 99 cards", imp.Preview)
	}

	status, done := h.answer(imp.Id, map[string]any{})
	if status != http.StatusOK {
		t.Fatalf("answers = %d, want 200", status)
	}
	if done.Status != publicapi.ImportStatusDone || done.DeckId == nil {
		t.Fatalf("import = status %s deck %v, want done with a deck", done.Status, done.DeckId)
	}
	if done.Source == nil || *done.Source != publicapi.Text {
		t.Errorf("done source = %v, want text", done.Source)
	}
	if n := h.scalar(`SELECT count(*) FROM app.decks WHERE id = $1 AND source_site = 'text' AND source_url IS NULL`, *done.DeckId); n != 1 {
		t.Errorf("deck has source_site text and NULL source_url: %d rows, want 1", n)
	}
	if n := h.scalar(`SELECT count(*) FROM app.deck_cards WHERE version_id = (SELECT current_version_id FROM app.decks WHERE id = $1)`, *done.DeckId); n == 0 {
		t.Error("saved deck has no cards")
	}

	// The deck list shows the pasted deck with no link.
	if status, _ := h.call(http.MethodGet, fmt.Sprintf("/api/v1/decks/%d", *done.DeckId), nil); status != http.StatusOK {
		t.Errorf("GET saved text deck = %d, want 200", status)
	}
}

// TestImportLinkAndTextTogether: giving both a link and a decklist is refused.
func TestImportLinkAndTextTogether(t *testing.T) {
	h := newHarness(t)
	status, _ := importText(h, map[string]any{"url": archidektURL, "text": "1 Test Commander"})
	if status != http.StatusUnprocessableEntity {
		t.Errorf("url and text = %d, want 422", status)
	}
}

// TestImportNeitherLinkNorText: an import with neither a link nor a decklist is refused.
func TestImportNeitherLinkNorText(t *testing.T) {
	h := newHarness(t)
	if status, _ := importText(h, map[string]any{}); status != http.StatusUnprocessableEntity {
		t.Errorf("empty body = %d, want 422", status)
	}
	if status, _ := importText(h, map[string]any{"text": "   "}); status != http.StatusUnprocessableEntity {
		t.Errorf("blank text = %d, want 422", status)
	}
}

// TestImportTextRejectedByImporter: the importer's 422 for a pasted list comes back as 422 with its code.
func TestImportTextRejectedByImporter(t *testing.T) {
	h := newHarness(t)
	var failure commonapi.Error
	failure.Error.Code = "unreadable_list"
	failure.Error.Message = "That doesn't look like a decklist."
	h.importer.parseFailWith = &failure

	status, body := h.call(http.MethodPost, "/api/v1/imports", map[string]any{"text": "hello there"})
	if status != http.StatusUnprocessableEntity {
		t.Fatalf("POST /imports with bad text = %d, want 422", status)
	}
	var reply struct {
		Error struct {
			Code string `json:"code"`
		} `json:"error"`
	}
	decode(t, body, &reply)
	if reply.Error.Code != "unreadable_list" {
		t.Errorf("error code = %q, want unreadable_list", reply.Error.Code)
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

// answerStatus posts answers for an import from any goroutine and returns the status (-1 on a transport error).
// It skips the contract check, so it is only used where the test reads the status itself.
func answerStatus(h *harness, id int64, answers any) int {
	raw, err := json.Marshal(answers)
	if err != nil {
		return -1
	}
	resp, err := http.Post(fmt.Sprintf("%s/api/v1/imports/%d/answers", h.api.URL, id), "application/json", bytes.NewReader(raw))
	if err != nil {
		return -1
	}
	defer resp.Body.Close()
	return resp.StatusCode
}

// raceAnswers sends the same answers to each import at once and returns the statuses in order.
func raceAnswers(h *harness, ids []int64, answers any) []int {
	statuses := make([]int, len(ids))
	var wg sync.WaitGroup
	start := make(chan struct{})
	for i, id := range ids {
		wg.Add(1)
		go func(i int, id int64) {
			defer wg.Done()
			<-start
			statuses[i] = answerStatus(h, id, answers)
		}(i, id)
	}
	close(start)
	wg.Wait()
	return statuses
}

// TestDoubleAnswerSavesOnce: two answers for the same pasted list arrive at once. One saves the deck; the other
// gets 409 already_done, and no second deck is written.
func TestDoubleAnswerSavesOnce(t *testing.T) {
	h := newHarness(t)
	status, imp := importText(h, map[string]any{"text": "1 Test Commander\n98 Main"})
	if status != http.StatusCreated {
		t.Fatalf("POST /imports with text = %d, want 201", status)
	}

	const n = 4
	ids := make([]int64, n)
	for i := range ids {
		ids[i] = imp.Id
	}
	statuses := raceAnswers(h, ids, map[string]any{})
	ok, conflict := 0, 0
	for _, s := range statuses {
		switch s {
		case http.StatusOK:
			ok++
		case http.StatusConflict:
			conflict++
		default:
			t.Errorf("racing answer = %d, want 200 or 409", s)
		}
	}
	if ok != 1 || conflict != n-1 {
		t.Errorf("statuses = %v, want one 200 and %d 409s", statuses, n-1)
	}
	if got := h.scalar(`SELECT count(*) FROM app.decks WHERE source_site = 'text'`); got != 1 {
		t.Errorf("text decks saved = %d, want 1", got)
	}
	if got := h.scalar(`SELECT count(*) FROM app.imports WHERE id = $1 AND status = 'done' AND deck_id IS NOT NULL`, imp.Id); got != 1 {
		t.Errorf("import is not saved as done with a deck")
	}
}

// TestSameArchidektDeckImportedTwice: two imports of the same Archidekt deck are confirmed at once. Both finish
// with the same deck, and the source deck is stored once, with no 500 from the unique index.
func TestSameArchidektDeckImportedTwice(t *testing.T) {
	h := newHarness(t)
	var ids []int64
	for i := 0; i < 2; i++ {
		status, imp := h.importLink()
		if status != http.StatusCreated {
			t.Fatalf("POST /imports = %d, want 201", status)
		}
		ids = append(ids, imp.Id)
	}

	statuses := raceAnswers(h, ids, map[string]any{})
	for _, s := range statuses {
		if s != http.StatusOK {
			t.Fatalf("racing answers = %v, want both 200", statuses)
		}
	}
	decks := map[int64]bool{}
	for _, id := range ids {
		decks[h.scalar(`SELECT deck_id FROM app.imports WHERE id = $1 AND status = 'done'`, id)] = true
	}
	if len(decks) != 1 {
		t.Errorf("imports saved %d decks, want 1 shared deck", len(decks))
	}
	if got := h.scalar(`SELECT count(*) FROM app.decks WHERE source_site = 'archidekt' AND source_deck_id = '123456'`); got != 1 {
		t.Errorf("decks for the source deck = %d, want 1", got)
	}
}

// TestSourceDeckStoredOnce: the database refuses a second deck for the same site and source deck id, and
// insertDeck reports the existing deck instead of making another.
func TestSourceDeckStoredOnce(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	src := "123456"
	first, inserted, err := insertDeck(ctx, h.pool, "First", "archidekt", nil, &src)
	if err != nil || !inserted {
		t.Fatalf("first insertDeck = (%d, %v, %v), want inserted", first, inserted, err)
	}
	if _, err := h.pool.Exec(ctx, `INSERT INTO app.decks (name, source_site, source_deck_id) VALUES ('Second', 'archidekt', '123456')`); err == nil {
		t.Error("a second deck with the same source deck id was accepted, want the unique index to refuse it")
	}
	again, inserted, err := insertDeck(ctx, h.pool, "Third", "archidekt", nil, &src)
	if err != nil || inserted || again != 0 {
		t.Errorf("insertDeck on an existing source = (%d, %v, %v), want (0, false, nil)", again, inserted, err)
	}
	found, ok, err := findDeckBySource(ctx, h.pool, "archidekt", src)
	if err != nil || !ok || found != first {
		t.Errorf("findDeckBySource = (%d, %v, %v), want deck %d", found, ok, err, first)
	}
	// Pasted lists have no source deck id, so any number of them can be stored.
	for i := 0; i < 2; i++ {
		if _, inserted, err := insertDeck(ctx, h.pool, "Pasted", "text", nil, nil); err != nil || !inserted {
			t.Errorf("pasted deck %d = inserted %v, err %v, want inserted", i, inserted, err)
		}
	}
}

// TestSetCommandersMovesOldCommanders: picking new commanders moves the old ones back to the main board, and
// a commander that is picked again stays put.
func TestSetCommandersMovesOldCommanders(t *testing.T) {
	a, b, c := "cmdr-a", "cmdr-b", "cmdr-c"
	card := func(id string, board commonapi.Board) commonapi.CardRef {
		return commonapi.CardRef{OracleId: &id, Qty: 1, Name: id, Board: board}
	}
	deck := commonapi.NormalisedDeck{Cards: []commonapi.CardRef{
		card(a, commonapi.BoardCommander),
		card(b, commonapi.BoardCommander),
		card(c, commonapi.BoardMain),
	}}

	if err := setCommanders(&deck, []string{b, c}); err != nil {
		t.Fatalf("setCommanders = %v, want nil", err)
	}
	want := map[string]commonapi.Board{a: commonapi.BoardMain, b: commonapi.BoardCommander, c: commonapi.BoardCommander}
	for _, card := range deck.Cards {
		if got := want[*card.OracleId]; card.Board != got {
			t.Errorf("%s board = %s, want %s", *card.OracleId, card.Board, got)
		}
	}

	// Picking none moves every commander back.
	if err := setCommanders(&deck, []string{}); err != nil {
		t.Fatalf("setCommanders(none) = %v, want nil", err)
	}
	for _, card := range deck.Cards {
		if card.Board == commonapi.BoardCommander {
			t.Errorf("%s is still a commander after picking none", *card.OracleId)
		}
	}

	// A pick that isn't in the deck is refused before anything moves.
	deck.Cards[0].Board = commonapi.BoardCommander
	if err := setCommanders(&deck, []string{"not-here"}); err == nil {
		t.Error("setCommanders with a card outside the deck = nil, want an error")
	}
	if deck.Cards[0].Board != commonapi.BoardCommander {
		t.Error("a refused pick still moved a commander")
	}
}
