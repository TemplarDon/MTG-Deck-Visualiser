package api

// Guard: the app has no login and listens on this computer only, so the risk is another website using the
// owner's browser to call it. Unknown Host names (DNS rebinding), foreign origins and writes that a browser
// would send cross-site without asking first are refused.

import (
	"mime"
	"net"
	"net/http"
	"net/url"

	"mtgviz/libs/go-platform"
)

// allowedHosts are the names this service is reached by: from the computer itself, and from the other containers.
var allowedHosts = map[string]bool{"localhost": true, "127.0.0.1": true, "::1": true, "hub-api-server": true}

// Guard wraps the API with the checks above.
func Guard(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !allowedHosts[hostName(r.Host)] {
			platform.WriteError(w, http.StatusForbidden, "forbidden", "Unknown host.")
			return
		}
		if origin := r.Header.Get("Origin"); origin != "" {
			u, err := url.Parse(origin)
			if err != nil || !allowedHosts[u.Hostname()] {
				platform.WriteError(w, http.StatusForbidden, "forbidden", "Requests from other websites are refused.")
				return
			}
		}
		if r.Method != http.MethodGet && r.Method != http.MethodHead && r.Method != http.MethodOptions {
			kind, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
			if err != nil || kind != "application/json" {
				platform.WriteError(w, http.StatusUnsupportedMediaType, "unsupported_media_type",
					"Send changes as application/json.")
				return
			}
		}
		next.ServeHTTP(w, r)
	})
}

// hostName is the Host header without its port.
func hostName(host string) string {
	if h, _, err := net.SplitHostPort(host); err == nil {
		return h
	}
	return host
}
