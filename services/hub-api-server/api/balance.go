package api

// Balance: the deck's enablers and payoffs for each part of its main themes, and cards to add to either side.
// The analysis service does the work and nothing here is saved. No AI is used.

import (
	"context"

	"mtgviz/libs/go-contracts/analysisapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// GetBalance returns the counts. It is quick, so the page can show them before the cards to add.
func (s *Server) GetBalance(ctx context.Context, req publicapi.GetBalanceRequestObject) (publicapi.GetBalanceResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	threshold, err := getThreshold(ctx, s.pool)
	if err != nil {
		return nil, err
	}
	var resp *analysisapi.GetBalanceResponse
	err = s.askAnalysis(ctx, row, func() (int, error) {
		resp, err = s.analysis.GetBalanceWithResponse(ctx, row.VersionID, &analysisapi.GetBalanceParams{ExtraTurnThreshold: &threshold})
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
	return publicapi.GetBalance200JSONResponse(*resp.JSON200), nil
}

// GetBalanceCards returns cards to add for both sides, within the deck's saved target bracket.
func (s *Server) GetBalanceCards(ctx context.Context, req publicapi.GetBalanceCardsRequestObject) (publicapi.GetBalanceCardsResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	intent, err := getIntent(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	threshold, err := getThreshold(ctx, s.pool)
	if err != nil {
		return nil, err
	}
	params := &analysisapi.GetBalanceCardsParams{
		Trial: req.Params.Trial, TargetBracket: intent.TargetBracket, ExtraTurnThreshold: &threshold,
	}
	var resp *analysisapi.GetBalanceCardsResponse
	err = s.askAnalysis(ctx, row, func() (int, error) {
		resp, err = s.analysis.GetBalanceCardsWithResponse(ctx, row.VersionID, params)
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
	return publicapi.GetBalanceCards200JSONResponse(*resp.JSON200), nil
}
