package carddb

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"log/slog"
	"net/http"
	"strings"

	"mtgviz/libs/go-contracts/carddbapi"
	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-platform"
)

const (
	maxIDs             = 500 // batch and resolve requests take at most this many items
	defaultSearchLimit = 20
	maxSearchLimit     = 100
	minSearchLength    = 2
	dataVersionNone    = "none"
)

// badRequest marks a request the client must fix. Handlers return it as an error,
// and writeResponseError turns it into a 400 reply.
type badRequest struct {
	message string
}

func (e badRequest) Error() string { return e.message }

// Server implements carddbapi.StrictServerInterface on top of the Store.
type Server struct {
	store *Store
}

// NewServer returns the strict server for a store.
func NewServer(store *Store) *Server {
	return &Server{store: store}
}

// Handler builds the full carddb HTTP handler: every route in the contract, plus JSON error replies.
func Handler(store *Store) http.Handler {
	strict := carddbapi.NewStrictHandlerWithOptions(NewServer(store), nil, carddbapi.StrictHTTPServerOptions{
		RequestErrorHandlerFunc:  writeRequestError,
		ResponseErrorHandlerFunc: writeResponseError,
	})
	return carddbapi.HandlerFromMux(strict, http.NewServeMux())
}

// writeRequestError answers a body or parameter that could not be decoded.
func writeRequestError(w http.ResponseWriter, _ *http.Request, err error) {
	platform.WriteError(w, http.StatusBadRequest, "validation_failed", err.Error())
}

// writeResponseError answers a handler error: 400 for badRequest, otherwise a logged 500.
func writeResponseError(w http.ResponseWriter, r *http.Request, err error) {
	var bad badRequest
	if errors.As(err, &bad) {
		platform.WriteError(w, http.StatusBadRequest, "validation_failed", bad.message)
		return
	}
	slog.Error("carddb request failed", "path", r.URL.Path, "err", err)
	platform.WriteError(w, http.StatusInternalServerError, "internal", "The card database failed to answer. Try again.")
}

// Health answers GET /health.
func (s *Server) Health(_ context.Context, _ carddbapi.HealthRequestObject) (carddbapi.HealthResponseObject, error) {
	return carddbapi.Health200JSONResponse{Status: carddbapi.Ok}, nil
}

// GetCard answers GET /cards/{oracle_id}.
func (s *Server) GetCard(ctx context.Context, req carddbapi.GetCardRequestObject) (carddbapi.GetCardResponseObject, error) {
	card, err := s.store.GetCard(ctx, req.OracleId)
	if errors.Is(err, ErrNotFound) {
		return carddbapi.GetCard404JSONResponse(notFound("no card with oracle_id " + req.OracleId)), nil
	}
	if err != nil {
		return nil, err
	}
	return carddbapi.GetCard200JSONResponse(card), nil
}

// GetCardsBatch answers POST /cards/batch.
func (s *Server) GetCardsBatch(ctx context.Context, req carddbapi.GetCardsBatchRequestObject) (carddbapi.GetCardsBatchResponseObject, error) {
	if req.Body == nil {
		return nil, badRequest{"body must be JSON with oracle_ids"}
	}
	ids := req.Body.OracleIds
	if len(ids) > maxIDs {
		return nil, badRequest{"at most 500 oracle_ids per request"}
	}
	cards, err := s.store.GetCards(ctx, ids)
	if err != nil {
		return nil, err
	}
	found := make(map[string]bool, len(cards))
	for _, c := range cards {
		found[c.OracleId] = true
	}
	return carddbapi.GetCardsBatch200JSONResponse{Cards: cards, Missing: missingIDs(ids, found)}, nil
}

// missingIDs lists the requested ids that were not found, once each, in request order.
func missingIDs(ids []string, found map[string]bool) []string {
	seen := make(map[string]bool)
	missing := make([]string, 0)
	for _, id := range ids {
		if !found[id] && !seen[id] {
			seen[id] = true
			missing = append(missing, id)
		}
	}
	return missing
}

// ResolveRefs answers POST /resolve.
func (s *Server) ResolveRefs(ctx context.Context, req carddbapi.ResolveRefsRequestObject) (carddbapi.ResolveRefsResponseObject, error) {
	if req.Body == nil {
		return nil, badRequest{"body must be JSON with refs"}
	}
	if len(req.Body.Refs) > maxIDs {
		return nil, badRequest{"at most 500 refs per request"}
	}
	results, err := s.store.ResolveRefs(ctx, req.Body.Refs)
	if err != nil {
		return nil, err
	}
	return carddbapi.ResolveRefs200JSONResponse{Results: results}, nil
}

// SearchCards answers GET /cards/search?q=&limit=.
func (s *Server) SearchCards(ctx context.Context, req carddbapi.SearchCardsRequestObject) (carddbapi.SearchCardsResponseObject, error) {
	q := strings.ToLower(strings.TrimSpace(req.Params.Q))
	if len([]rune(q)) < minSearchLength {
		return nil, badRequest{"q must be at least 2 characters"}
	}
	limit := defaultSearchLimit
	if req.Params.Limit != nil {
		limit = *req.Params.Limit
	}
	limit = min(max(limit, 1), maxSearchLimit)
	cards, err := s.store.SearchCards(ctx, q, limit)
	if err != nil {
		return nil, err
	}
	return carddbapi.SearchCards200JSONResponse{Cards: cards}, nil
}

// GetPrinting answers GET /printings/{scryfall_id}.
func (s *Server) GetPrinting(ctx context.Context, req carddbapi.GetPrintingRequestObject) (carddbapi.GetPrintingResponseObject, error) {
	p, err := s.store.GetPrinting(ctx, req.ScryfallId)
	if errors.Is(err, ErrNotFound) {
		return carddbapi.GetPrinting404JSONResponse(notFound("no printing with scryfall_id " + req.ScryfallId)), nil
	}
	if err != nil {
		return nil, err
	}
	return carddbapi.GetPrinting200JSONResponse(p), nil
}

// MatchCombos answers POST /combos/match.
func (s *Server) MatchCombos(ctx context.Context, req carddbapi.MatchCombosRequestObject) (carddbapi.MatchCombosResponseObject, error) {
	if req.Body == nil {
		return nil, badRequest{"body must be JSON with oracle_ids"}
	}
	combos, err := s.store.MatchCombos(ctx, req.Body.OracleIds)
	if err != nil {
		return nil, err
	}
	return carddbapi.MatchCombos200JSONResponse{Combos: combos}, nil
}

// GetVersions answers GET /meta/versions.
func (s *Server) GetVersions(ctx context.Context, _ carddbapi.GetVersionsRequestObject) (carddbapi.GetVersionsResponseObject, error) {
	sources, err := s.store.DataVersions(ctx)
	if err != nil {
		return nil, err
	}
	return carddbapi.GetVersions200JSONResponse{DataVersion: dataVersion(sources), Sources: sources}, nil
}

// dataVersion hashes "source=bulk_updated_at" lines (in source order) and keeps 12 hex characters.
func dataVersion(sources []commonapi.DataVersion) string {
	if len(sources) == 0 {
		return dataVersionNone
	}
	lines := make([]string, 0, len(sources))
	for _, v := range sources {
		lines = append(lines, v.Source+"="+deref(v.BulkUpdatedAt))
	}
	sum := sha256.Sum256([]byte(strings.Join(lines, "\n")))
	return hex.EncodeToString(sum[:])[:12]
}

func notFound(message string) commonapi.Error {
	var e commonapi.Error
	e.Error.Code = "not_found"
	e.Error.Message = message
	return e
}
