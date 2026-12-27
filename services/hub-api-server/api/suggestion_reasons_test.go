package api

import (
	"fmt"
	"net/http"
	"reflect"
	"strings"
	"testing"

	"mtgviz/libs/go-contracts/commonapi"
)

// TestSuggestionReasons: reading asks the AI nothing, and only a card on the engine's list can be explained.
func TestSuggestionReasons(t *testing.T) {
	h := newHarness(t)
	path := fmt.Sprintf("/api/v1/decks/%d/suggestions/reasons", importAndSave(t, h))

	if status, body := h.call(http.MethodGet, path, nil); status != http.StatusOK || !strings.Contains(string(body), "It does little here.") {
		t.Fatalf("reasons = %d %s", status, body)
	}
	for _, bad := range []map[string]any{
		{"oracle_id": "main-002", "side": "cut"}, // in the deck, but not on the cut list
		{"oracle_id": "main-001", "side": "add"}, // on the other list
		{"oracle_id": "main-001", "side": "swap"},
	} {
		if status, body := h.call(http.MethodPost, path, bad); status != http.StatusUnprocessableEntity {
			t.Errorf("asking for %v = %d %s, want 422", bad, status, body)
		}
	}
	if len(h.llm.reasonJobs) != 0 {
		t.Fatalf("the AI was asked %d times, want 0", len(h.llm.reasonJobs))
	}
	if status, body := h.call(http.MethodPost, path, map[string]any{"oracle_id": "main-001", "side": "cut"}); status != http.StatusAccepted {
		t.Fatalf("ask = %d %s, want 202", status, body)
	}
	if len(h.llm.reasonJobs) != 1 {
		t.Fatalf("jobs = %d, want 1", len(h.llm.reasonJobs))
	}
	if job := h.llm.reasonJobs[0]; job.Side != commonapi.SuggestionSideCut || !reflect.DeepEqual(job.Facts, []string{"Why."}) || job.DecklistHash == "" {
		t.Errorf("job = side %s, facts %v, hash %q", job.Side, job.Facts, job.DecklistHash)
	}
	if status, _ := h.call(http.MethodGet, "/api/v1/decks/9999/suggestions/reasons", nil); status != http.StatusNotFound {
		t.Errorf("unknown deck = %d, want 404", status)
	}
}

// TestSuggestionFacts: a card to add carries every place it is listed and the themes it supports.
func TestSuggestionFacts(t *testing.T) {
	card := commonapi.SuggestedCard{OracleId: "a", Name: "Card A", Themes: []string{"Artifacts"}}
	list := &commonapi.EngineSuggestions{
		Gaps:       []commonapi.EngineGap{{Title: "Add more untappers", Reason: "The deck has only 1.", Cards: []commonapi.SuggestedCard{card}}},
		Categories: []commonapi.SuggestionCategory{{Name: "Artifacts", Cards: []commonapi.SuggestedCard{card}}},
	}
	want := []string{"Add more untappers. The deck has only 1.", "Listed under Artifacts.", "Supports the main theme Artifacts."}
	if got := suggestionFacts(list, commonapi.SuggestionSideAdd, "a"); !reflect.DeepEqual(got, want) {
		t.Errorf("facts = %q, want %q", got, want)
	}
	if got := suggestionFacts(list, commonapi.SuggestionSideCut, "a"); len(got) != 0 {
		t.Errorf("facts as a cut = %q, want none", got)
	}
	if got := suggestedNames(list); !reflect.DeepEqual(got, []string{"Card A"}) {
		t.Errorf("names = %q, want one Card A", got)
	}
}
