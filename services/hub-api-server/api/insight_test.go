package api

import (
	"fmt"
	"net/http"
	"strings"
	"testing"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// insightAnalysedCard is one analysed card for the insight fixture.
func insightAnalysedCard(oracle, name string, board commonapi.Board, score int, badges []commonapi.Badge, tags []commonapi.Tag) commonapi.AnalysedCard {
	if badges == nil {
		badges = []commonapi.Badge{}
	}
	if tags == nil {
		tags = []commonapi.Tag{}
	}
	return commonapi.AnalysedCard{
		OracleId: oracle, Name: name, Qty: 1, Board: board, TypeLine: "Creature — Elf", Cmc: 3,
		ColorIdentity: []string{"W"}, Group: "Creature", Tags: tags, Links: 1, Score: score, Badges: badges,
	}
}

// setInsightAnalysis makes the deck's analysis hold the cards, edges and combos the insight tests read.
// The centre card is main-007, a Game Changer with one regex tag and one AI tag.
func setInsightAnalysis(h *harness) {
	aiTag := commonapi.Tag{
		Keyword: "tokens", Role: commonapi.TagRole("payoff"), Source: commonapi.TagSourceAi,
		Reason: strPtr("Makes tokens for the sacrifice plan."),
	}
	lifegain := commonapi.Tag{Keyword: "lifegain", Role: commonapi.TagRole("enabler"), Source: commonapi.TagSourceRegex}
	cards := []commonapi.AnalysedCard{
		insightAnalysedCard("cmdr-1", "Test Commander", commonapi.BoardCommander, 100, nil, nil),
		insightAnalysedCard("main-007", "Main 007", commonapi.BoardMain, 60,
			[]commonapi.Badge{commonapi.GC}, []commonapi.Tag{lifegain, aiTag}),
		insightAnalysedCard("main-001", "Main 001", commonapi.BoardMain, 40, nil, nil),
		insightAnalysedCard("main-002", "Main 002", commonapi.BoardMain, 80, nil, nil),
		insightAnalysedCard("main-003", "Main 003", commonapi.BoardMain, 40, nil, nil),
		insightAnalysedCard("main-004", "Main 004", commonapi.BoardMain, 90, nil, nil),
	}
	cards[1].GameChanger = true
	edges := []commonapi.SynergyEdge{
		{A: "main-007", B: "main-001", KeywordA: "lifegain", KeywordB: "lifegain-payoff"},
		{A: "main-002", B: "main-007", KeywordA: "sacrifice", KeywordB: "tokens"},
		{A: "main-007", B: "main-003", KeywordA: "lifegain", KeywordB: "lifegain-payoff"},
		{A: "main-007", B: "main-003", KeywordA: "tokens", KeywordB: "sacrifice"},
		{A: "main-004", B: "main-002", KeywordA: "tokens", KeywordB: "sacrifice"},
	}
	combos := []commonapi.Combo{
		{Id: "combo-x", CardCount: 2, OracleIds: []string{"cmdr-1", "main-007"}, Produces: []string{"win"}},
		{Id: "combo-other", CardCount: 2, OracleIds: []string{"cmdr-1", "main-001"}, Produces: []string{"mana"}},
	}
	bracket := commonapi.Bracket{
		Estimate: 4, EstimateName: "High-Power", OverBy: 0, Source: "rules",
		CardsToCut: []string{}, Rules: []commonapi.BracketRule{}, Unknowns: []string{}, Combos: combos,
	}
	h.analysis.mu.Lock()
	h.analysis.override = map[string]any{"cards": cards, "edges": edges, "bracket": bracket}
	h.analysis.mu.Unlock()
}

// strPtr is a pointer to a string literal.
func strPtr(s string) *string { return &s }

// getInsight reads the insight of one card in the deck.
func getInsight(t *testing.T, h *harness, deckID int64, oracle string) (int, publicapi.CardInsight) {
	t.Helper()
	status, body := h.call(http.MethodGet, fmt.Sprintf("/api/v1/decks/%d/cards/%s", deckID, oracle), nil)
	var insight publicapi.CardInsight
	if status == http.StatusOK {
		decode(t, body, &insight)
	}
	return status, insight
}

// TestCardInsight: the centre card carries its AI tag and reason, the AI's removals, sorted partners with their
// linking keywords, its combo, and its Game Changer note.
func TestCardInsight(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	setInsightAnalysis(h)
	h.llm.mu.Lock()
	h.llm.cardsAI["main-007"] = fakeCardAI("main-007", []string{"lifegain"})
	h.llm.mu.Unlock()

	status, in := getInsight(t, h, deckID, "main-007")
	if status != http.StatusOK {
		t.Fatalf("GET card insight = %d, want 200", status)
	}
	if in.Card.Name != "Main 007" || in.InDeck.OracleId != "main-007" || in.DeckId != deckID {
		t.Errorf("card %q in_deck %q deck %d, want Main 007 in deck %d", in.Card.Name, in.InDeck.OracleId, in.DeckId, deckID)
	}

	aiTagged := false
	for _, tag := range in.Tags {
		if tag.Source == commonapi.TagSourceAi && tag.Reason != nil && *tag.Reason == "Makes tokens for the sacrifice plan." {
			aiTagged = true
		}
	}
	if !aiTagged {
		t.Errorf("tags = %+v, want an ai tag with its reason", in.Tags)
	}

	if in.Ai == nil || in.Ai.Model != "test-model" {
		t.Errorf("ai = %+v, want the stub's AI result", in.Ai)
	}
	if in.RemovedByAi == nil || len(*in.RemovedByAi) != 1 {
		t.Fatalf("removed_by_ai = %+v, want one removal", in.RemovedByAi)
	}
	removed := (*in.RemovedByAi)[0]
	if removed.Keyword != "lifegain" || removed.Reason != "Judged not to apply by the AI" {
		t.Errorf("removed = %+v, want lifegain with the AI reason", removed)
	}

	var order []string
	for _, p := range in.Partners {
		order = append(order, p.OracleId)
	}
	if fmt.Sprint(order) != "[main-002 main-001 main-003]" {
		t.Errorf("partners = %v, want highest score first then by name: [main-002 main-001 main-003]", order)
	}
	keywords := map[string][]string{}
	for _, p := range in.Partners {
		keywords[p.OracleId] = p.Keywords
	}
	if fmt.Sprint(keywords["main-002"]) != "[tokens]" || fmt.Sprint(keywords["main-001"]) != "[lifegain]" ||
		fmt.Sprint(keywords["main-003"]) != "[lifegain tokens]" {
		t.Errorf("partner keywords = %v, want this card's linking keywords", keywords)
	}

	if len(in.Combos) != 1 || in.Combos[0].Id != "combo-x" {
		t.Errorf("combos = %+v, want only combo-x", in.Combos)
	}

	wantNote := "Game Changer: counts toward the Game Changers rule in Bracket check."
	if len(in.BracketNotes) != 1 || in.BracketNotes[0] != wantNote {
		t.Errorf("bracket notes = %v, want the Game Changer note", in.BracketNotes)
	}
}

// TestCardInsightNotInDeck: a card that isn't in the deck's current analysis is a 404.
func TestCardInsightNotInDeck(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	setInsightAnalysis(h)

	if status, _ := getInsight(t, h, deckID, "alt-010"); status != http.StatusNotFound {
		t.Errorf("card not in the deck = %d, want 404", status)
	}
	if status, _ := getInsight(t, h, 9999, "main-007"); status != http.StatusNotFound {
		t.Errorf("unknown deck = %d, want 404", status)
	}
}

// TestCardInsightWithoutAI: with llm down the insight still loads, with no AI result and no removals.
func TestCardInsightWithoutAI(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	setInsightAnalysis(h)
	h.llm.srv.Close()

	status, in := getInsight(t, h, deckID, "main-007")
	if status != http.StatusOK {
		t.Fatalf("GET card insight with llm down = %d, want 200", status)
	}
	if in.Ai != nil || in.RemovedByAi != nil {
		t.Errorf("ai = %+v removed = %+v, want none with llm down", in.Ai, in.RemovedByAi)
	}
	if len(in.Partners) != 3 {
		t.Errorf("partners = %d, want 3 from the analysis", len(in.Partners))
	}
}

func TestPartnersSortByStrengthThenScore(t *testing.T) {
	strong, weak, combo := 90, 20, 100
	yes := true
	a := commonapi.DeckAnalysis{
		Cards: []commonapi.AnalysedCard{
			{OracleId: "me", Name: "Me"},
			{OracleId: "hi-score", Name: "High score", Score: 100},
			{OracleId: "tight", Name: "Tight", Score: 10},
			{OracleId: "combo", Name: "Combo", Score: 5},
		},
		Edges: []commonapi.SynergyEdge{
			{A: "me", B: "hi-score", KeywordA: "x", KeywordB: "y", Strength: &weak},
			{A: "tight", B: "me", KeywordA: "y", KeywordB: "x", Strength: &strong},
			{A: "me", B: "combo", KeywordA: "x", KeywordB: "z", Strength: &combo, Combo: &yes},
		},
	}
	got := partnersOf(a, "me")
	var order []string
	for _, p := range got {
		order = append(order, p.OracleId)
	}
	if fmt.Sprint(order) != "[combo tight hi-score]" {
		t.Fatalf("partners = %v, want strongest pair first: [combo tight hi-score]", order)
	}
	if got[0].Combo == nil || !*got[0].Combo || got[1].Strength == nil || *got[1].Strength != 90 {
		t.Errorf("partners = %+v, want combo flag and strength carried over", got)
	}
}

// TestPartnerLinksSeenFromTheCard: when the card is an edge's "b" side, its figures come first in the breakdown.
func TestPartnerLinksSeenFromTheCard(t *testing.T) {
	a := commonapi.DeckAnalysis{
		Cards: []commonapi.AnalysedCard{{OracleId: "me", Name: "Me"}, {OracleId: "other", Name: "Other"}},
		Edges: []commonapi.SynergyEdge{{A: "other", B: "me", KeywordA: "x", KeywordB: "y", Breakdown: &commonapi.LinkBreakdown{
			EngineA: 1, EngineB: 0.5, CostA: 0.6, CostB: 1, Value: 0.4,
		}}},
	}
	got := partnersOf(a, "me")
	if len(got) != 1 || got[0].Links == nil || len(*got[0].Links) != 1 {
		t.Fatalf("partners = %+v, want one partner with one link", got)
	}
	l := (*got[0].Links)[0]
	if l.Keyword != "y" || l.PartnerKeyword != "x" || l.Breakdown.EngineA != 0.5 || l.Breakdown.CostA != 1 {
		t.Errorf("link = %+v %+v, want it seen from me", l, l.Breakdown)
	}
}

// TestDeckNotes: the notes come from llm, and while the card check runs llm isn't asked.
func TestDeckNotes(t *testing.T) {
	h := newHarness(t)
	id := importAndSave(t, h)
	code, raw := h.call(http.MethodGet, fmt.Sprintf("/api/v1/decks/%d/notes", id), nil)
	if code != http.StatusOK || !strings.Contains(string(raw), "Feeds the plan.") {
		t.Fatalf("notes = %d %s", code, raw)
	}
	h.llm.mu.Lock()
	h.llm.status.State = commonapi.AIStatusStateRunning
	h.llm.mu.Unlock()
	code, raw = h.call(http.MethodGet, fmt.Sprintf("/api/v1/decks/%d/notes", id), nil)
	if code != http.StatusOK || !strings.Contains(string(raw), `"queued"`) || strings.Contains(string(raw), "Feeds") {
		t.Fatalf("notes during the card check = %d %s", code, raw)
	}
}
