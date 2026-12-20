package importer

import (
	"context"
	"errors"
	"log/slog"
	"net/http"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/importerapi"
	"mtgviz/libs/go-platform"
)

// Server implements importerapi.StrictServerInterface.
type Server struct {
	fetcher *Fetcher
}

// NewServer returns the importer's HTTP server.
func NewServer(fetcher *Fetcher) *Server {
	return &Server{fetcher: fetcher}
}

// Handler returns the full HTTP handler with the generated routes.
// A request body that is not {"url": "..."} is a 422 invalid_url, as the contract says for non-URLs.
func (s *Server) Handler() http.Handler {
	opts := importerapi.StrictHTTPServerOptions{
		RequestErrorHandlerFunc: func(w http.ResponseWriter, _ *http.Request, _ error) {
			platform.WriteJSON(w, http.StatusUnprocessableEntity, errorBody(&ImportError{
				Code: CodeInvalidURL, Message: archidektExample}))
		},
		ResponseErrorHandlerFunc: func(w http.ResponseWriter, r *http.Request, err error) {
			slog.Error("import request failed", "path", r.URL.Path, "err", err)
			platform.WriteError(w, http.StatusInternalServerError, "internal", "Something went wrong. Try again.")
		},
	}
	return importerapi.Handler(importerapi.NewStrictHandlerWithOptions(s, nil, opts))
}

// Health answers GET /health.
func (s *Server) Health(_ context.Context, _ importerapi.HealthRequestObject) (importerapi.HealthResponseObject, error) {
	return importerapi.Health200JSONResponse{Status: importerapi.Ok}, nil
}

// ListSources answers GET /sources with every known site and whether it is supported.
func (s *Server) ListSources(_ context.Context, _ importerapi.ListSourcesRequestObject) (importerapi.ListSourcesResponseObject, error) {
	sources := make([]importerapi.Source, 0, len(knownSites))
	for _, site := range knownSites {
		status := importerapi.ComingLater
		if site.supported {
			status = importerapi.Supported
		}
		sources = append(sources, importerapi.Source{Id: site.id, Name: site.name, Status: status, Hosts: site.hosts})
	}
	return importerapi.ListSources200JSONResponse{Sources: sources}, nil
}

// FetchDeck imports one deck link. Rejections are 422 responses; anything unexpected is a 500.
func (s *Server) FetchDeck(ctx context.Context, req importerapi.FetchDeckRequestObject) (importerapi.FetchDeckResponseObject, error) {
	rawURL := ""
	if req.Body != nil {
		rawURL = req.Body.Url
	}
	deck, err := s.importDeck(ctx, rawURL)
	if err != nil {
		var importErr *ImportError
		if errors.As(err, &importErr) {
			return importerapi.FetchDeck422JSONResponse(errorBody(importErr)), nil
		}
		return nil, err
	}
	return importerapi.FetchDeck200JSONResponse(deck), nil
}

// ParseDeck reads a pasted or uploaded decklist. A list it can't read is a 422.
func (s *Server) ParseDeck(_ context.Context, req importerapi.ParseDeckRequestObject) (importerapi.ParseDeckResponseObject, error) {
	var text, name string
	if req.Body != nil {
		text = req.Body.Text
		if req.Body.Name != nil {
			name = *req.Body.Name
		}
	}
	deck, err := ParseText(text, name)
	if err != nil {
		var importErr *ImportError
		if errors.As(err, &importErr) {
			return importerapi.ParseDeck422JSONResponse(errorBody(importErr)), nil
		}
		return nil, err
	}
	return importerapi.ParseDeck200JSONResponse(deck), nil
}

// importDeck runs the whole import: parse the link, fetch the deck, map it.
func (s *Server) importDeck(ctx context.Context, rawURL string) (commonapi.NormalisedDeck, error) {
	_, deckID, err := ParseDeckURL(rawURL)
	if err != nil {
		return commonapi.NormalisedDeck{}, err
	}
	body, err := s.fetcher.Fetch(ctx, deckID)
	if err != nil {
		return commonapi.NormalisedDeck{}, err
	}
	return MapArchidekt(body, rawURL)
}

// errorBody turns an ImportError into the shared Error shape.
func errorBody(e *ImportError) commonapi.Error {
	var out commonapi.Error
	out.Error.Code = e.Code
	out.Error.Message = e.Message
	if e.Site != "" {
		site := e.Site
		out.Error.Site = &site
	}
	return out
}
