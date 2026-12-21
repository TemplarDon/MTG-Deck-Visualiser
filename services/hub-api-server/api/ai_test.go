package api

import (
	"context"
	"fmt"
	"net/http"
	"testing"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// currentVersionID is the deck's current version.
func (h *harness) currentVersionID(deckID int64) int64 {
	return h.scalar(`SELECT current_version_id FROM app.decks WHERE id = $1`, deckID)
}

// currentHash is the decklist hash of the deck's current version.
func (h *harness) currentHash(deckID int64) string {
	h.t.Helper()
	var hash string
	err := h.pool.QueryRow(context.Background(), `
		SELECT v.decklist_hash FROM app.decks d JOIN app.deck_versions v ON v.id = d.current_version_id
		WHERE d.id = $1`, deckID).Scan(&hash)
	if err != nil {
		h.t.Fatalf("read decklist hash: %v", err)
	}
	return hash
}

// TestImportQueuesCardPass: a completed import queues the card pass with the commander and every main card, once each.
func TestImportQueuesCardPass(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)

	if len(h.llm.cardPassJobs) != 1 {
		t.Fatalf("card passes queued = %d, want 1", len(h.llm.cardPassJobs))
	}
	job := h.llm.cardPassJobs[0]
	if job.DeckVersionId != h.currentVersionID(deckID) {
		t.Errorf("card pass for version %d, want the current version %d", job.DeckVersionId, h.currentVersionID(deckID))
	}
	want := map[string]bool{"cmdr-1": true}
	for i := 0; i < 98; i++ {
		want[fmt.Sprintf("main-%03d", i)] = true
	}
	got := map[string]int{}
	for _, id := range job.OracleIds {
		got[id]++
	}
	if len(job.OracleIds) != len(want) {
		t.Errorf("card pass sent %d ids, want %d", len(job.OracleIds), len(want))
	}
	for id := range want {
		if got[id] != 1 {
			t.Errorf("card pass sent %q %d times, want once", id, got[id])
		}
	}
}

// TestImportWithLLMDown: the import still finishes when llm is down; no card pass is recorded.
func TestImportWithLLMDown(t *testing.T) {
	h := newHarness(t)
	h.llm.srv.Close()

	status, imp := h.importLink()
	if status != http.StatusCreated {
		t.Fatalf("POST /imports with llm down = %d, want 201", status)
	}
	status, done := h.answer(imp.Id, map[string]any{})
	if status != http.StatusOK || done.Status != "done" || done.DeckId == nil {
		t.Fatalf("answers with llm down = %d status %s deck %v, want 200 done with a deck", status, done.Status, done.DeckId)
	}
	if len(h.llm.cardPassJobs) != 0 {
		t.Errorf("card passes recorded = %d, want 0 with llm down", len(h.llm.cardPassJobs))
	}
}

// TestReimportQueuesCardPassOnChange: a reimport that changes the cards queues a card pass for the new version only.
func TestReimportQueuesCardPassOnChange(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	h.importer.deck = swapCard(fixtureDeck("Test Deck", true), mainName(50), mainName(98))

	status, _ := h.call(http.MethodPost, fmt.Sprintf("/api/v1/decks/%d/reimport", deckID), nil)
	if status != http.StatusOK {
		t.Fatalf("reimport = %d, want 200", status)
	}
	if len(h.llm.cardPassJobs) != 2 {
		t.Fatalf("card passes = %d, want 2 (import and changed reimport)", len(h.llm.cardPassJobs))
	}
	if got := h.llm.cardPassJobs[1].DeckVersionId; got != h.currentVersionID(deckID) {
		t.Errorf("reimport card pass for version %d, want the new version %d", got, h.currentVersionID(deckID))
	}
}

// TestAIReadyReanalysesAndQueuesSummary: llm's ready call re-runs analysis and queues a summary review with the hash.
func TestAIReadyReanalysesAndQueuesSummary(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	version := h.currentVersionID(deckID)
	before := h.analysis.analyses

	status, _ := h.call(http.MethodPost, "/api/v1/internal/ai-ready", map[string]any{"deck_version_id": version})
	if status != http.StatusNoContent {
		t.Fatalf("POST /internal/ai-ready = %d, want 204", status)
	}
	if h.analysis.analyses != before+1 || h.analysis.lastAnalyse.DeckVersionId != version {
		t.Errorf("analysis runs = %d (last version %d), want one more run on version %d",
			h.analysis.analyses-before, h.analysis.lastAnalyse.DeckVersionId, version)
	}
	if len(h.llm.reviewJobs) != 1 {
		t.Fatalf("reviews queued = %d, want 1", len(h.llm.reviewJobs))
	}
	job := h.llm.reviewJobs[0]
	if string(job.Level) != levelSummary || job.DecklistHash != h.currentHash(deckID) || job.DeckVersionId != version {
		t.Errorf("review job = level %s hash %s version %d, want summary for the current hash and version %d",
			job.Level, job.DecklistHash, job.DeckVersionId, version)
	}
	if job.DeckName != "Test Deck" {
		t.Errorf("review deck name = %q, want Test Deck", job.DeckName)
	}
}

// TestAIReadyOldVersion: once a newer version is current, ready re-runs analysis but queues no review.
func TestAIReadyOldVersion(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	oldVersion := h.currentVersionID(deckID)
	h.importer.deck = swapCard(fixtureDeck("Test Deck", true), mainName(50), mainName(98))
	if status, _ := h.call(http.MethodPost, fmt.Sprintf("/api/v1/decks/%d/reimport", deckID), nil); status != http.StatusOK {
		t.Fatalf("reimport = %d, want 200", status)
	}
	before := len(h.llm.reviewJobs)

	status, _ := h.call(http.MethodPost, "/api/v1/internal/ai-ready", map[string]any{"deck_version_id": oldVersion})
	if status != http.StatusNoContent {
		t.Fatalf("ai-ready for the old version = %d, want 204", status)
	}
	if len(h.llm.reviewJobs) != before {
		t.Errorf("reviews queued for an old version: %d more, want none", len(h.llm.reviewJobs)-before)
	}
}

// TestAIReadyUnknownVersion: an unknown deck version is a 404.
func TestAIReadyUnknownVersion(t *testing.T) {
	h := newHarness(t)
	status, _ := h.call(http.MethodPost, "/api/v1/internal/ai-ready", map[string]any{"deck_version_id": 9999})
	if status != http.StatusNotFound {
		t.Fatalf("ai-ready for an unknown version = %d, want 404", status)
	}
}

// TestDeckDetailAI: the deck carries llm's status; with llm down it is failed and the deck still loads.
func TestDeckDetailAI(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d", deckID)

	status, body := h.call(http.MethodGet, path, nil)
	if status != http.StatusOK {
		t.Fatalf("GET deck = %d, want 200", status)
	}
	var deck publicapi.DeckDetail
	decode(t, body, &deck)
	if deck.Ai == nil || deck.Ai.State != commonapi.AIStatusStateReady || deck.Ai.CardsTotal != 99 {
		t.Errorf("ai = %+v, want the stub's ready status with 99 cards", deck.Ai)
	}

	h.llm.srv.Close()
	status, body = h.call(http.MethodGet, path, nil)
	if status != http.StatusOK {
		t.Fatalf("GET deck with llm down = %d, want 200", status)
	}
	decode(t, body, &deck)
	if deck.Ai == nil || deck.Ai.State != commonapi.AIStatusStateFailed || deck.Ai.Message == nil ||
		*deck.Ai.Message != "The AI service isn't responding." {
		t.Errorf("ai with llm down = %+v, want failed with the plain message", deck.Ai)
	}
}

// TestReviewSummaryQueuedWhenMissing: a summary llm has never seen is queued by the GET, and a second GET sees it.
func TestReviewSummaryQueuedWhenMissing(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d/review", deckID)

	status, body := h.call(http.MethodGet, path, nil)
	if status != http.StatusOK {
		t.Fatalf("GET review = %d, want 200", status)
	}
	var rev commonapi.DeckReview
	decode(t, body, &rev)
	if rev.Status != commonapi.DeckReviewStatusQueued || rev.Level != commonapi.Summary {
		t.Errorf("review = %+v, want a queued summary", rev)
	}
	if len(h.llm.reviewJobs) != 1 {
		t.Fatalf("reviews queued = %d, want 1", len(h.llm.reviewJobs))
	}

	status, _ = h.call(http.MethodGet, path+"?level=summary", nil)
	if status != http.StatusOK || len(h.llm.reviewJobs) != 1 {
		t.Errorf("second GET = %d with %d jobs, want 200 and still one job", status, len(h.llm.reviewJobs))
	}
}

// TestReviewSummaryWaitsForTheCardCheck: while the card check is queued or running, the summary is not queued yet.
func TestReviewSummaryWaitsForTheCardCheck(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d/review", deckID)

	for _, state := range []commonapi.AIStatusState{commonapi.AIStatusStateQueued, commonapi.AIStatusStateRunning} {
		h.llm.status = commonapi.AIStatus{State: state, CardsTotal: 10, CardsDone: 3}
		status, body := h.call(http.MethodGet, path, nil)
		if status != http.StatusOK {
			t.Fatalf("GET review while %s = %d, want 200", state, status)
		}
		var rev commonapi.DeckReview
		decode(t, body, &rev)
		if rev.Status != commonapi.DeckReviewStatusQueued || rev.Message == nil {
			t.Errorf("review while %s = %+v, want queued with a waiting message", state, rev)
		}
		if len(h.llm.reviewJobs) != 0 {
			t.Fatalf("summary queued while the card check is %s", state)
		}
	}

	h.llm.status = commonapi.AIStatus{State: commonapi.AIStatusStateReady, CardsTotal: 10, CardsDone: 10}
	h.call(http.MethodGet, path, nil)
	if len(h.llm.reviewJobs) != 1 {
		t.Errorf("reviews queued after the card check = %d, want 1", len(h.llm.reviewJobs))
	}
}

// TestReviewDeepNeverRequestedIsOff: a deep review nobody asked for is off, and nothing is queued.
func TestReviewDeepNeverRequestedIsOff(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)

	status, body := h.call(http.MethodGet, fmt.Sprintf("/api/v1/decks/%d/review?level=deep", deckID), nil)
	if status != http.StatusOK {
		t.Fatalf("GET deep review = %d, want 200", status)
	}
	var rev commonapi.DeckReview
	decode(t, body, &rev)
	if rev.Status != commonapi.DeckReviewStatusOff || rev.Level != commonapi.Deep || rev.Message == nil || *rev.Message != "Not requested yet." {
		t.Errorf("deep review = %+v, want off with the not-requested message", rev)
	}
	if len(h.llm.reviewJobs) != 0 {
		t.Errorf("reviews queued = %d, want 0", len(h.llm.reviewJobs))
	}
}

// TestRequestDeepReview: the deep button queues a deep review and answers 202; a bad level is a 422.
func TestRequestDeepReview(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d/review", deckID)

	status, body := h.call(http.MethodPost, path, map[string]string{"level": "deep"})
	if status != http.StatusAccepted {
		t.Fatalf("POST deep review = %d, want 202", status)
	}
	var rev commonapi.DeckReview
	decode(t, body, &rev)
	if rev.Status != commonapi.DeckReviewStatusQueued || rev.Level != commonapi.Deep {
		t.Errorf("POST answer = %+v, want a queued deep review", rev)
	}
	if len(h.llm.reviewJobs) != 1 || string(h.llm.reviewJobs[0].Level) != "deep" {
		t.Errorf("reviews queued = %+v, want one deep job", h.llm.reviewJobs)
	}

	if status, _ := h.call(http.MethodPost, path, map[string]string{"level": "loud"}); status != http.StatusUnprocessableEntity {
		t.Errorf("POST with a bad level = %d, want 422", status)
	}
	if status, _ := h.call(http.MethodPost, "/api/v1/decks/9999/review", map[string]string{"level": "deep"}); status != http.StatusNotFound {
		t.Errorf("POST for an unknown deck = %d, want 404", status)
	}
}

// TestReviewLLMDown: with llm down the review endpoints answer 503 naming llm.
func TestReviewLLMDown(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	h.llm.srv.Close()
	path := fmt.Sprintf("/api/v1/decks/%d/review", deckID)

	for _, call := range []struct {
		method string
		body   any
	}{
		{http.MethodGet, nil},
		{http.MethodPost, map[string]string{"level": "deep"}},
	} {
		status, body := h.call(call.method, path, call.body)
		if status != http.StatusServiceUnavailable {
			t.Errorf("%s review with llm down = %d, want 503", call.method, status)
			continue
		}
		var reply struct {
			Error struct {
				Service string `json:"service"`
			} `json:"error"`
		}
		decode(t, body, &reply)
		if reply.Error.Service != llmService {
			t.Errorf("%s review service = %q, want llm", call.method, reply.Error.Service)
		}
	}
}

// TestSystemStatusAI: the status page shows llm's spend, and null when llm is down.
func TestSystemStatusAI(t *testing.T) {
	h := newHarness(t)

	status, body := h.call(http.MethodGet, "/api/v1/system/status", nil)
	if status != http.StatusOK {
		t.Fatalf("GET /system/status = %d, want 200", status)
	}
	var reply publicapi.SystemStatus
	decode(t, body, &reply)
	if reply.Ai == nil || !reply.Ai.Enabled || reply.Ai.Calls != 4 || reply.Ai.InputTokens != 1200 {
		t.Errorf("ai = %+v, want enabled with 1.5 spent of 20", reply.Ai)
	}

	h.llm.srv.Close()
	status, body = h.call(http.MethodGet, "/api/v1/system/status", nil)
	if status != http.StatusOK {
		t.Fatalf("GET /system/status with llm down = %d, want 200", status)
	}
	decode(t, body, &reply)
	if reply.Ai != nil {
		t.Errorf("ai with llm down = %+v, want null", reply.Ai)
	}
}

// TestRecheckCardQueuesForcedPass: re-checking one card queues a forced card pass for just that card, on the current version.
func TestRecheckCardQueuesForcedPass(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	before := len(h.llm.cardPassJobs)

	status, body := h.call(http.MethodPost, fmt.Sprintf("/api/v1/decks/%d/cards/main-007/ai-recheck", deckID), nil)
	if status != http.StatusAccepted {
		t.Fatalf("POST card ai-recheck = %d, want 202", status)
	}
	var st commonapi.AIStatus
	decode(t, body, &st)
	if st.State != commonapi.AIStatusStateQueued {
		t.Errorf("status state = %s, want queued", st.State)
	}
	if len(h.llm.cardPassJobs) != before+1 {
		t.Fatalf("card passes queued = %d more, want 1", len(h.llm.cardPassJobs)-before)
	}
	job := h.llm.cardPassJobs[before]
	if job.Force == nil || !*job.Force {
		t.Errorf("card pass force = %v, want true", job.Force)
	}
	if job.DeckVersionId != h.currentVersionID(deckID) {
		t.Errorf("card pass for version %d, want the current version", job.DeckVersionId)
	}
	if len(job.OracleIds) != 1 || job.OracleIds[0] != "main-007" {
		t.Errorf("card pass oracle ids = %v, want [main-007]", job.OracleIds)
	}
}

// TestRecheckCardNotInDeck: a card that is not in the deck, or an unknown deck, is a 404 and queues nothing.
func TestRecheckCardNotInDeck(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	before := len(h.llm.cardPassJobs)

	if status, _ := h.call(http.MethodPost, fmt.Sprintf("/api/v1/decks/%d/cards/not-in-deck/ai-recheck", deckID), nil); status != http.StatusNotFound {
		t.Errorf("card not in deck = %d, want 404", status)
	}
	if status, _ := h.call(http.MethodPost, "/api/v1/decks/9999/cards/main-007/ai-recheck", nil); status != http.StatusNotFound {
		t.Errorf("unknown deck = %d, want 404", status)
	}
	if len(h.llm.cardPassJobs) != before {
		t.Errorf("card passes queued = %d more, want none", len(h.llm.cardPassJobs)-before)
	}
}

// TestRecheckDeckQueuesForcedPassForAllCards: re-checking the deck queues a forced pass for every commander and main card.
func TestRecheckDeckQueuesForcedPassForAllCards(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	before := len(h.llm.cardPassJobs)

	status, body := h.call(http.MethodPost, fmt.Sprintf("/api/v1/decks/%d/ai-recheck", deckID), nil)
	if status != http.StatusAccepted {
		t.Fatalf("POST deck ai-recheck = %d, want 202", status)
	}
	var st commonapi.AIStatus
	decode(t, body, &st)
	if st.State != commonapi.AIStatusStateQueued {
		t.Errorf("status state = %s, want queued", st.State)
	}
	if len(h.llm.cardPassJobs) != before+1 {
		t.Fatalf("card passes queued = %d more, want 1", len(h.llm.cardPassJobs)-before)
	}
	job := h.llm.cardPassJobs[before]
	if job.Force == nil || !*job.Force {
		t.Errorf("card pass force = %v, want true", job.Force)
	}
	if len(job.OracleIds) != 99 {
		t.Errorf("card pass sent %d ids, want 99 (commander + main)", len(job.OracleIds))
	}
	if status, _ := h.call(http.MethodPost, "/api/v1/decks/9999/ai-recheck", nil); status != http.StatusNotFound {
		t.Errorf("unknown deck = %d, want 404", status)
	}
}

// TestRecheckWithLLMDown: with llm down the recheck is a 503 for the user.
func TestRecheckWithLLMDown(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	h.llm.srv.Close()

	if status, _ := h.call(http.MethodPost, fmt.Sprintf("/api/v1/decks/%d/ai-recheck", deckID), nil); status != http.StatusServiceUnavailable {
		t.Errorf("deck recheck with llm down = %d, want 503", status)
	}
	if status, _ := h.call(http.MethodPost, fmt.Sprintf("/api/v1/decks/%d/cards/main-007/ai-recheck", deckID), nil); status != http.StatusServiceUnavailable {
		t.Errorf("card recheck with llm down = %d, want 503", status)
	}
}
