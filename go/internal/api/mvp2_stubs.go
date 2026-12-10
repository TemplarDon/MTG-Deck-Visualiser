package api

// MVP2 placeholders from step 0 so the build stays green while agent P implements them.
// Agent P replaces this whole file with real handlers (see docs/briefs/mvp2/P-api-ai.md).

import (
	"context"

	"mtgviz/internal/gen/commonapi"
	"mtgviz/internal/gen/publicapi"
)

func notBuiltYet() publicapi.UnavailableJSONResponse {
	var e commonapi.Error
	e.Error.Code = "service_unavailable"
	e.Error.Message = "AI features are not built yet."
	svc := "llm"
	e.Error.Service = &svc
	return publicapi.UnavailableJSONResponse(e)
}

func (s *Server) GetReview(ctx context.Context, r publicapi.GetReviewRequestObject) (publicapi.GetReviewResponseObject, error) {
	return publicapi.GetReview503JSONResponse{UnavailableJSONResponse: notBuiltYet()}, nil
}

func (s *Server) RequestReview(ctx context.Context, r publicapi.RequestReviewRequestObject) (publicapi.RequestReviewResponseObject, error) {
	return publicapi.RequestReview503JSONResponse{UnavailableJSONResponse: notBuiltYet()}, nil
}

func (s *Server) GetCardInsight(ctx context.Context, r publicapi.GetCardInsightRequestObject) (publicapi.GetCardInsightResponseObject, error) {
	return publicapi.GetCardInsight503JSONResponse{UnavailableJSONResponse: notBuiltYet()}, nil
}

func (s *Server) AiReady(ctx context.Context, r publicapi.AiReadyRequestObject) (publicapi.AiReadyResponseObject, error) {
	return publicapi.AiReady204Response{}, nil
}
