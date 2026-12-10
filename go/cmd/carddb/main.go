// Command carddb is the card database read service (contracts/carddb.yaml, port 8002).
package main

import (
	"context"
	"log/slog"
	"os"

	"mtgviz/internal/carddb"
	"mtgviz/internal/platform"
)

func main() {
	platform.NewLogger("carddb")
	pool, err := platform.NewPool(context.Background(), platform.MustEnv("DATABASE_URL"))
	if err != nil {
		slog.Error("database unavailable", "err", err)
		os.Exit(1)
	}
	defer pool.Close()
	handler := carddb.Handler(carddb.NewStore(pool))
	if err := platform.Serve(handler, platform.Env("PORT", "8002")); err != nil {
		slog.Error("server stopped", "err", err)
		os.Exit(1)
	}
}
