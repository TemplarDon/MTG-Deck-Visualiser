package api

import (
	"errors"
	"fmt"
	"log/slog"
	"net/http"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-platform"
)

// apiError is an error with the status and error body the contract asks for.
// Handlers return it; writeAPIError turns it into the JSON reply.
type apiError struct {
	Status  int
	Code    string
	Message string
	Service string
	Site    string
}

func (e *apiError) Error() string {
	return fmt.Sprintf("%d %s: %s", e.Status, e.Code, e.Message)
}

// notFound is a 404 for an unknown deck or import.
func notFound(what string) error {
	return &apiError{Status: http.StatusNotFound, Code: "not_found", Message: what + " not found."}
}

// validationFailed is a 422 for bad input from the web app.
func validationFailed(message string) error {
	return &apiError{Status: http.StatusUnprocessableEntity, Code: "validation_failed", Message: message}
}

// serviceDown is a 503 for a downstream service that can't be reached or is failing.
func serviceDown(service string, cause error) error {
	slog.Warn("downstream service unavailable", "service", service, "err", cause)
	return &apiError{
		Status:  http.StatusServiceUnavailable,
		Code:    "service_unavailable",
		Message: fmt.Sprintf("The %s service isn't responding. Check that Docker is running.", service),
		Service: service,
	}
}

// unexpectedReply is a 500 for a downstream answer the contract doesn't allow (a bug on one side).
func unexpectedReply(service string, status int) error {
	return fmt.Errorf("%s answered with unexpected status %d", service, status)
}

// passThrough copies a downstream error body (for example the importer's 422) into our own error.
func passThrough(status int, body commonapi.Error) error {
	e := &apiError{Status: status, Code: body.Error.Code, Message: body.Error.Message}
	if body.Error.Site != nil {
		e.Site = *body.Error.Site
	}
	if body.Error.Service != nil {
		e.Service = *body.Error.Service
	}
	return e
}

// writeAPIError is the error handler for the strict server. It writes {"error": {...}} with the right status.
// Errors that are not apiErrors are logged and answered as 500 internal.
func writeAPIError(w http.ResponseWriter, r *http.Request, err error) {
	var ae *apiError
	if !errors.As(err, &ae) {
		slog.ErrorContext(r.Context(), "internal error", "path", r.URL.Path, "err", err)
		ae = &apiError{Status: http.StatusInternalServerError, Code: "internal", Message: "Something went wrong. Try again."}
	}
	platform.WriteJSON(w, ae.Status, map[string]platform.ErrorBody{"error": {
		Code:    ae.Code,
		Message: ae.Message,
		Service: ae.Service,
		Site:    ae.Site,
	}})
}
