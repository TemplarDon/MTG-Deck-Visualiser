// Command deck-import-service turns an Archidekt deck link into a NormalisedDeck. Port 8003.
package main

import (
	"context"
	"log/slog"
	"os"

	"mtgviz/libs/go-platform"
	"mtgviz/services/deck-import-service/importer"
)

func main() {
	platform.NewLogger("deck-import-service")
	ctx := context.Background()
	pool, err := platform.NewPool(ctx, platform.MustEnv("DATABASE_URL"))
	if err != nil {
		slog.Error("database unavailable", "err", err)
		os.Exit(1)
	}
	defer pool.Close()

	cache := importer.NewCache(pool)
	if removed, err := cache.PruneOld(ctx); err != nil {
		slog.Warn("could not prune fetch cache", "err", err)
	} else {
		slog.Info("pruned fetch cache", "rows", removed)
	}

	fetcher := importer.NewFetcher(platform.Env("ARCHIDEKT_BASE_URL", importer.DefaultBaseURL), cache)
	server := importer.NewServer(fetcher)
	if err := platform.Serve(server.Handler(), platform.Env("PORT", "8003")); err != nil {
		slog.Error("server stopped", "err", err)
		os.Exit(1)
	}
}
