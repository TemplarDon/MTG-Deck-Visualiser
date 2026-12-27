package api

// The AI's explanation of one suggested card or cut. It is only written when the user asks, and only for a card the
// engine suggests now, so the AI never adds to the lists. llm stores the answers and keeps the daily limit.

import (
	"context"
	"net/http"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/llmapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// GetSuggestionReasons returns the explanations asked for so far on the deck's current version.
func (s *Server) GetSuggestionReasons(ctx context.Context, req publicapi.GetSuggestionReasonsRequestObject) (publicapi.GetSuggestionReasonsResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	head, has, err := currentVersion(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	if !has {
		return nil, notFound("Deck version")
	}
	qctx, cancel := context.WithTimeout(ctx, llmQuickTimeout)
	defer cancel()
	resp, err := s.llm.GetSuggestionReasonsWithResponse(qctx, head.Hash)
	if err != nil || resp.StatusCode() >= http.StatusInternalServerError {
		return nil, serviceDown(llmService, err)
	}
	if resp.JSON200 == nil {
		return nil, unexpectedReply(llmService, resp.StatusCode())
	}
	return publicapi.GetSuggestionReasons200JSONResponse(*resp.JSON200), nil
}

// AskSuggestionReason asks llm to explain one card. The engine's own reasons go along as the facts to explain.
func (s *Server) AskSuggestionReason(ctx context.Context, req publicapi.AskSuggestionReasonRequestObject) (publicapi.AskSuggestionReasonResponseObject, error) {
	if req.Body == nil || !req.Body.Side.Valid() {
		return nil, validationFailed("Say which card to explain, and whether it is one to add or to cut.")
	}
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	head, has, err := currentVersion(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	if !has {
		return nil, notFound("Deck version")
	}
	list, err := s.engineSuggestions(ctx, row)
	if err != nil {
		return nil, err
	}
	facts := suggestionFacts(list, req.Body.Side, req.Body.OracleId)
	if len(facts) == 0 {
		return nil, validationFailed("That card isn't on the deck's suggestions any more. Reload the page.")
	}
	a, err := s.analysisForDeck(ctx, row)
	if err != nil {
		return nil, err
	}
	themes := []string{}
	for _, t := range list.MainThemes {
		themes = append(themes, t.Name)
	}
	resp, err := s.llm.QueueSuggestionReasonWithResponse(ctx, llmapi.QueueSuggestionReasonJSONRequestBody{
		Analysis:      a,
		DeckName:      row.Name,
		DeckVersionId: head.ID,
		DecklistHash:  head.Hash,
		Facts:         facts,
		MainThemes:    themes,
		OracleId:      req.Body.OracleId,
		Side:          req.Body.Side,
		Suggested:     suggestedNames(list),
	})
	if err != nil || resp.StatusCode() >= http.StatusInternalServerError {
		return nil, serviceDown(llmService, err)
	}
	if resp.JSON202 == nil {
		return nil, unexpectedReply(llmService, resp.StatusCode())
	}
	return publicapi.AskSuggestionReason202JSONResponse(*resp.JSON202), nil
}

// suggestionFacts says why the engine lists a card. It is empty when the card is not on that list.
func suggestionFacts(list *commonapi.EngineSuggestions, side commonapi.SuggestionSide, oracleID string) []string {
	facts := []string{}
	if side == commonapi.SuggestionSideCut {
		for _, c := range list.Cuts {
			if c.OracleId == oracleID {
				facts = append(facts, c.Reason)
			}
		}
		return facts
	}
	var found *commonapi.SuggestedCard
	for _, g := range list.Gaps {
		for _, c := range g.Cards {
			if c.OracleId == oracleID {
				found = &c
				facts = append(facts, g.Title+". "+g.Reason)
			}
		}
	}
	for _, cat := range list.Categories {
		for _, c := range cat.Cards {
			if c.OracleId == oracleID {
				found = &c
				facts = append(facts, "Listed under "+cat.Name+".")
			}
		}
	}
	if found != nil {
		for _, t := range found.Themes {
			facts = append(facts, "Supports the main theme "+t+".")
		}
	}
	return facts
}

// suggestedNames lists the cards suggested to add, each once.
func suggestedNames(list *commonapi.EngineSuggestions) []string {
	names := []string{}
	seen := map[string]bool{}
	add := func(cards []commonapi.SuggestedCard) {
		for _, c := range cards {
			if !seen[c.OracleId] {
				seen[c.OracleId] = true
				names = append(names, c.Name)
			}
		}
	}
	for _, g := range list.Gaps {
		add(g.Cards)
	}
	for _, c := range list.Categories {
		add(c.Cards)
	}
	return names
}
