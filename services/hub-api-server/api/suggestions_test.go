package api

import (
	"fmt"
	"net/http"
	"strings"
	"testing"

	"mtgviz/libs/go-contracts/commonapi"
)

// TestSuggestions: the deck's saved target bracket is passed on, and an out-of-date analysis is made again.
func TestSuggestions(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d/suggestions", deckID)

	status, body := h.call(http.MethodGet, path, nil)
	if status != http.StatusOK {
		t.Fatalf("suggestions = %d, want 200: %s", status, body)
	}
	var got commonapi.EngineSuggestions
	decode(t, body, &got)
	if len(got.Cuts) != 1 || got.Cuts[0].OracleId != "main-001" {
		t.Errorf("cuts = %+v, want main-001", got.Cuts)
	}
	if h.analysis.lastTarget != "" {
		t.Errorf("target without an intent = %q, want none", h.analysis.lastTarget)
	}

	if status, body := h.call(http.MethodPut, fmt.Sprintf("/api/v1/decks/%d/intent", deckID), map[string]any{"target_bracket": 2}); status != http.StatusOK {
		t.Fatalf("put intent = %d: %s", status, body)
	}
	h.analysis.mu.Lock()
	h.analysis.analysed = map[int64]bool{}
	h.analysis.mu.Unlock()
	if status, _ := h.call(http.MethodGet, path, nil); status != http.StatusOK {
		t.Errorf("suggestions without a current analysis = %d, want 200 after analysing again", status)
	}
	if h.analysis.lastTarget != "2" {
		t.Errorf("target = %q, want 2", h.analysis.lastTarget)
	}
	if status, _ := h.call(http.MethodGet, "/api/v1/decks/9999/suggestions", nil); status != http.StatusNotFound {
		t.Errorf("unknown deck = %d, want 404", status)
	}
}

// TestWhatIf: the cards go to the analysis with the deck's intent, and its message comes back when they can't be changed.
func TestWhatIf(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	path := fmt.Sprintf("/api/v1/decks/%d/what-if", deckID)
	if status, body := h.call(http.MethodPut, fmt.Sprintf("/api/v1/decks/%d/intent", deckID), map[string]any{"target_bracket": 3}); status != http.StatusOK {
		t.Fatalf("put intent = %d: %s", status, body)
	}

	status, body := h.call(http.MethodPost, path, map[string]any{"add": []string{"new-1", "new-2"}, "cut": []string{"main-001"}})
	if status != http.StatusOK {
		t.Fatalf("what-if = %d, want 200: %s", status, body)
	}
	var got commonapi.WhatIfResult
	decode(t, body, &got)
	if got.Before.TotalCards != 100 || got.After.TotalCards != 101 {
		t.Errorf("cards = %d to %d, want 100 to 101", got.Before.TotalCards, got.After.TotalCards)
	}
	if in := h.analysis.lastWhatIf.Intent; in.TargetBracket == nil || *in.TargetBracket != 3 {
		t.Errorf("intent = %+v, want target bracket 3", in)
	}
	status, body = h.call(http.MethodPost, path, map[string]any{"add": []string{}, "cut": []string{"missing"}})
	if status != http.StatusUnprocessableEntity || !strings.Contains(string(body), "isn't in the deck") {
		t.Errorf("cutting a missing card = %d %s, want 422 with the analysis message", status, body)
	}
	if status, _ := h.call(http.MethodPost, "/api/v1/decks/9999/what-if", map[string]any{"add": []string{}, "cut": []string{}}); status != http.StatusNotFound {
		t.Errorf("unknown deck = %d, want 404", status)
	}
}
