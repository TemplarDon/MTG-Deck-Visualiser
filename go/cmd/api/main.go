// Command api is the public REST API. Skeleton from step 0: only /health is wired.
package main

import (
	"log/slog"
	"net/http"
	"os"

	"mtgviz/internal/platform"
)

func main() {
	platform.NewLogger("api")
	mux := http.NewServeMux()
	mux.HandleFunc("GET /health", platform.HealthHandler)
	mux.HandleFunc("GET /api/v1/health", platform.HealthHandler)
	if err := platform.Serve(mux, platform.Env("PORT", "8000")); err != nil {
		slog.Error("server stopped", "err", err)
		os.Exit(1)
	}
}
