package api

// Card suggestions: cards to add, cards to consider cutting, and the deck before and after a set of changes.
// The analysis service does the work and nothing here is saved. The AI only explains one card, when asked: see
// suggestion_reasons.go.

import (
	"context"

	"mtgviz/libs/go-contracts/analysisapi"
	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// askAnalysis calls the analysis service about the deck's current version. A 404 can mean the stored analysis is
// out of date: it then makes sure there is a current one and asks again.
func (s *Server) askAnalysis(ctx context.Context, row deckRow, ask func() (status int, err error)) error {
	status, err := ask()
	if err == nil && status == 404 && row.VersionID != 0 {
		if _, err := s.analysisForDeck(ctx, row); err != nil {
			return err
		}
		status, err = ask()
	}
	if err != nil || status >= 500 {
		return serviceDown("analysis", err)
	}
	return nil
}

// GetSuggestions returns the cards to add and the cards to cut for the deck's saved target bracket.
func (s *Server) GetSuggestions(ctx context.Context, req publicapi.GetSuggestionsRequestObject) (publicapi.GetSuggestionsResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	out, err := s.engineSuggestions(ctx, row)
	if err != nil {
		return nil, err
	}
	return publicapi.GetSuggestions200JSONResponse(*out), nil
}

func (s *Server) engineSuggestions(ctx context.Context, row deckRow) (*commonapi.EngineSuggestions, error) {
	intent, err := getIntent(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	threshold, err := getThreshold(ctx, s.pool)
	if err != nil {
		return nil, err
	}
	params := &analysisapi.GetEngineSuggestionsParams{TargetBracket: intent.TargetBracket, ExtraTurnThreshold: &threshold}
	var resp *analysisapi.GetEngineSuggestionsResponse
	err = s.askAnalysis(ctx, row, func() (int, error) {
		resp, err = s.analysis.GetEngineSuggestionsWithResponse(ctx, row.VersionID, params)
		if err != nil {
			return 0, err
		}
		return resp.StatusCode(), nil
	})
	if err != nil {
		return nil, err
	}
	if resp.JSON200 == nil {
		return nil, unexpectedReply("analysis", resp.StatusCode())
	}
	return resp.JSON200, nil
}

// WhatIf returns the deck's measures before and after adding and cutting cards.
func (s *Server) WhatIf(ctx context.Context, req publicapi.WhatIfRequestObject) (publicapi.WhatIfResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	if req.Body == nil {
		return nil, validationFailed("Say which cards to add and cut.")
	}
	intent, err := getIntent(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	threshold, err := getThreshold(ctx, s.pool)
	if err != nil {
		return nil, err
	}
	body := commonapi.WhatIfRequest{
		Add:      append([]string{}, req.Body.Add...), // never null in the JSON
		Cut:      append([]string{}, req.Body.Cut...),
		Intent:   intent,
		Settings: commonapi.AnalysisSettings{ExtraTurnThreshold: threshold},
	}
	var resp *analysisapi.WhatIfResponse
	err = s.askAnalysis(ctx, row, func() (int, error) {
		resp, err = s.analysis.WhatIfWithResponse(ctx, row.VersionID, body)
		if err != nil {
			return 0, err
		}
		return resp.StatusCode(), nil
	})
	if err != nil {
		return nil, err
	}
	switch {
	case resp.JSON200 != nil:
		return publicapi.WhatIf200JSONResponse(*resp.JSON200), nil
	case resp.JSON422 != nil:
		return nil, validationFailed(resp.JSON422.Error.Message)
	}
	return nil, unexpectedReply("analysis", resp.StatusCode())
}
