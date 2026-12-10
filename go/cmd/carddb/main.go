// Command carddb is the card database read service. Skeleton from step 0: only /health is wired.
package main

import (
	"log/slog"
	"net/http"
	"os"

	"mtgviz/internal/platform"
)

func main() {
	platform.NewLogger("carddb")
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", platform.HealthHandler)
	if err := platform.Serve(mux, platform.Env("PORT", "8002")); err != nil {
		slog.Error("server stopped", "err", err)
		os.Exit(1)
	}
}
