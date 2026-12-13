// Command cards-database is the card database read service (contracts/cards-database.yaml, port 8002).
package main

import (
	"context"
	"log/slog"
	"os"

	"mtgviz/libs/go-platform"
	"mtgviz/services/cards-database/carddb"
)

func main() {
	platform.NewLogger("cards-database")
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
