// Package api is the public REST API from contracts/hub-api-server.yaml. It owns the app schema and
// calls the importer, carddb, analysis and ingest services over HTTP.
package api

import (
	"context"
	"net/http"

	"github.com/jackc/pgx/v5/pgxpool"

	"mtgviz/libs/go-contracts/analysisapi"
	"mtgviz/libs/go-contracts/carddbapi"
	"mtgviz/libs/go-contracts/importerapi"
	"mtgviz/libs/go-contracts/ingestapi"
	"mtgviz/libs/go-contracts/llmapi"
	"mtgviz/libs/go-contracts/publicapi"
	"mtgviz/libs/go-platform"
)

// Server implements the public API. The pool is the app schema; the five clients are the internal services.
type Server struct {
	pool     *pgxpool.Pool
	importer importerapi.ClientWithResponsesInterface
	carddb   carddbapi.ClientWithResponsesInterface
	analysis analysisapi.ClientWithResponsesInterface
	ingest   ingestapi.ClientWithResponsesInterface
	llm      llmapi.ClientWithResponsesInterface
}

// The generated strict interface; the compiler checks every operation is implemented.
var _ publicapi.StrictServerInterface = (*Server)(nil)

// NewServer builds the API from the database pool and the service clients.
func NewServer(
	pool *pgxpool.Pool,
	importer importerapi.ClientWithResponsesInterface,
	carddb carddbapi.ClientWithResponsesInterface,
	analysis analysisapi.ClientWithResponsesInterface,
	ingest ingestapi.ClientWithResponsesInterface,
	llm llmapi.ClientWithResponsesInterface,
) *Server {
	return &Server{pool: pool, importer: importer, carddb: carddb, analysis: analysis, ingest: ingest, llm: llm}
}

// NewHandler mounts every operation under /api/v1, plus GET /health for the platform.
// Bad JSON and bad path or query values are answered as 422 validation_failed, like other bad input.
func NewHandler(s *Server) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", platform.HealthHandler)

	strict := publicapi.NewStrictHandlerWithOptions(s, nil, publicapi.StrictHTTPServerOptions{
		RequestErrorHandlerFunc: func(w http.ResponseWriter, r *http.Request, err error) {
			writeAPIError(w, r, validationFailed("The request isn't valid: "+err.Error()))
		},
		ResponseErrorHandlerFunc: writeAPIError,
	})
	return publicapi.HandlerWithOptions(strict, publicapi.StdHTTPServerOptions{
		BaseURL:    "/api/v1",
		BaseRouter: mux,
		ErrorHandlerFunc: func(w http.ResponseWriter, r *http.Request, err error) {
			writeAPIError(w, r, validationFailed("The request isn't valid: "+err.Error()))
		},
	})
}

// Health answers GET /api/v1/health.
func (s *Server) Health(_ context.Context, _ publicapi.HealthRequestObject) (publicapi.HealthResponseObject, error) {
	return publicapi.Health200JSONResponse{Status: publicapi.Ok}, nil
}
