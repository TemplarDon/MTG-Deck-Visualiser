// Package importer turns a deck link into a NormalisedDeck. MVP1 supports Archidekt only.
package importer

// ImportError is a rejected import. Code is one of the importer's 422 error codes;
// Site is set only with unsupported_site.
type ImportError struct {
	Code    string
	Message string
	Site    string
}

func (e *ImportError) Error() string { return e.Code + ": " + e.Message }

// Error codes returned to the user with HTTP 422.
const (
	CodeInvalidURL      = "invalid_url"
	CodeUnsupportedSite = "unsupported_site"
	CodeDeckNotPublic   = "deck_not_public"
	CodeFetchFailed     = "fetch_failed"
	CodeFetchTimeout    = "fetch_timeout"
)

// notPublicMessage is shown for a 404 or a private deck.
const notPublicMessage = "This deck is private or doesn't exist. Make it public or unlisted on Archidekt and try again."
