package api

import (
	"fmt"
	"net/http"
	"testing"

	"mtgviz/libs/go-contracts/commonapi"
)

// TestBalance: both requests reach the analysis, with the trial cards and the target bracket, and an out-of-date
// analysis is made again.
func TestBalance(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d/balance", deckID)
	forget := func() {
		h.analysis.mu.Lock()
		h.analysis.analysed = map[int64]bool{}
		h.analysis.mu.Unlock()
	}

	forget()
	status, body := h.call(http.MethodGet, path, nil)
	if status != http.StatusOK {
		t.Fatalf("balance = %d, want 200: %s", status, body)
	}
	var got commonapi.DeckBalance
	decode(t, body, &got)
	if len(got.Rows) != 1 || got.Rows[0].Title != "Theft" {
		t.Errorf("rows = %+v, want Theft", got.Rows)
	}

	if status, body := h.call(http.MethodPut, fmt.Sprintf("/api/v1/decks/%d/intent", deckID), map[string]any{"target_bracket": 2}); status != http.StatusOK {
		t.Fatalf("put intent = %d: %s", status, body)
	}
	forget()
	status, body = h.call(http.MethodGet, path+"/cards?trial=new-1,new-2", nil)
	if status != http.StatusOK {
		t.Fatalf("balance cards = %d, want 200: %s", status, body)
	}
	var cards commonapi.BalanceCards
	decode(t, body, &cards)
	if len(cards.CutIds) != 1 || cards.CutIds[0] != "main-001" {
		t.Errorf("cut ids = %v, want main-001", cards.CutIds)
	}
	if h.analysis.lastTarget != "2" || h.analysis.lastTrial != "new-1,new-2" {
		t.Errorf("target %q and trial %q, want 2 and new-1,new-2", h.analysis.lastTarget, h.analysis.lastTrial)
	}

	for _, p := range []string{"/balance", "/balance/cards"} {
		if status, _ := h.call(http.MethodGet, "/api/v1/decks/9999"+p, nil); status != http.StatusNotFound {
			t.Errorf("unknown deck %s = %d, want 404", p, status)
		}
	}
	h.analysis.srv.Close()
	for _, p := range []string{"", "/cards"} {
		if status, _ := h.call(http.MethodGet, path+p, nil); status != http.StatusServiceUnavailable {
			t.Errorf("analysis down %q = %d, want 503", p, status)
		}
	}
}
