package api

// Guard: the app has no login of its own. It listens on this computer only, and PUBLIC_HOSTNAME (optional) is the one
// outside name it answers to, behind Cloudflare's login. The risk is another website using a visitor's browser to
// call it. Unknown Host names (DNS rebinding), foreign origins and writes that a browser would send cross-site
// without asking first are refused.

import (
	"mime"
	"net"
	"net/http"
	"net/url"
	"strings"

	"mtgviz/libs/go-platform"
)

// allowedHosts are the names this service is reached by: from the computer itself, and from the other containers.
var allowedHosts = map[string]bool{"localhost": true, "127.0.0.1": true, "::1": true, "hub-api-server": true}

// Guard wraps the API with the checks above. publicHostname is allowed as well as the local names; empty means local only.
func Guard(next http.Handler, publicHostname string) http.Handler {
	public := strings.ToLower(strings.TrimSpace(publicHostname))
	allowed := func(name string) bool {
		return allowedHosts[name] || (public != "" && strings.ToLower(name) == public)
	}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !allowed(hostName(r.Host)) {
			platform.WriteError(w, http.StatusForbidden, "forbidden", "Unknown host.")
			return
		}
		if origin := r.Header.Get("Origin"); origin != "" {
			u, err := url.Parse(origin)
			if err != nil || !allowed(u.Hostname()) {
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
