// Command api is the public REST API the web app calls (contracts/api.yaml). Port 8000.
package main

import (
	"context"
	"log/slog"
	"net/http"
	"os"
	"time"

	"mtgviz/internal/api"
	"mtgviz/internal/gen/analysisapi"
	"mtgviz/internal/gen/carddbapi"
	"mtgviz/internal/gen/importerapi"
	"mtgviz/internal/gen/ingestapi"
	"mtgviz/internal/gen/llmapi"
	"mtgviz/internal/platform"
)

// requestTimeout is how long one call to a downstream service may take.
const requestTimeout = 30 * time.Second

// importerTimeout is the importer's own limit: it can take up to 10 s to fetch a deck.
const importerTimeout = 15 * time.Second

func main() {
	platform.NewLogger("api")
	pool, err := platform.NewPool(context.Background(), platform.MustEnv("DATABASE_URL"))
	if err != nil {
		slog.Error("database unavailable", "err", err)
		os.Exit(1)
	}
	defer pool.Close()

	importer, err := importerapi.NewClientWithResponses(platform.Env("IMPORTER_URL", "http://importer:8003"),
		importerapi.WithHTTPClient(&http.Client{Timeout: importerTimeout}))
	check(err)
	carddb, err := carddbapi.NewClientWithResponses(platform.Env("CARDDB_URL", "http://carddb:8002"),
		carddbapi.WithHTTPClient(&http.Client{Timeout: requestTimeout}))
	check(err)
	analysis, err := analysisapi.NewClientWithResponses(platform.Env("ANALYSIS_URL", "http://analysis:8004"),
		analysisapi.WithHTTPClient(&http.Client{Timeout: requestTimeout}))
	check(err)
	ingest, err := ingestapi.NewClientWithResponses(platform.Env("INGEST_URL", "http://ingest:8001"),
		ingestapi.WithHTTPClient(&http.Client{Timeout: requestTimeout}))
	check(err)
	llm, err := llmapi.NewClientWithResponses(platform.Env("LLM_URL", "http://llm:8005"),
		llmapi.WithHTTPClient(&http.Client{Timeout: requestTimeout}))
	check(err)

	server := api.NewServer(pool, importer, carddb, analysis, ingest, llm)
	if err := platform.Serve(api.NewHandler(server), platform.Env("PORT", "8000")); err != nil {
		slog.Error("server stopped", "err", err)
		os.Exit(1)
	}
}

// check exits when a client can't be built, which only happens with a bad URL.
func check(err error) {
	if err != nil {
		slog.Error("bad service URL", "err", err)
		os.Exit(1)
	}
}
