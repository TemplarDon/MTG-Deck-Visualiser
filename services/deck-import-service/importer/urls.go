package importer

import (
	"net/url"
	"strings"
)

// site describes one deck site we recognise. Only Archidekt is supported in MVP1.
type site struct {
	id        string
	name      string
	host      string // host without "www."
	hosts     []string
	supported bool
}

// knownSites lists every site the importer knows about, in the order /sources reports them.
var knownSites = []site{
	{id: "archidekt", name: "Archidekt", host: "archidekt.com", hosts: []string{"archidekt.com", "www.archidekt.com"}, supported: true},
	{id: "moxfield", name: "Moxfield", host: "moxfield.com", hosts: []string{"moxfield.com"}},
	{id: "tappedout", name: "TappedOut", host: "tappedout.net", hosts: []string{"tappedout.net"}},
	{id: "deckstats", name: "Deckstats", host: "deckstats.net", hosts: []string{"deckstats.net"}},
	{id: "mtggoldfish", name: "MTGGoldfish", host: "mtggoldfish.com", hosts: []string{"mtggoldfish.com"}},
	{id: "edhrec", name: "EDHREC", host: "edhrec.com", hosts: []string{"edhrec.com"}},
}

const archidektExample = "Only Archidekt deck links work in this version, like https://archidekt.com/decks/123456."

// ParseDeckURL checks a pasted link. For an Archidekt deck page it returns ("archidekt", deckID, nil).
// Every other case returns an *ImportError: invalid_url, or unsupported_site with Site set.
func ParseDeckURL(raw string) (string, string, error) {
	s := strings.TrimSpace(raw)
	if !strings.Contains(s, "://") {
		s = "https://" + s
	}
	u, err := url.Parse(s)
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") {
		return "", "", invalidURL(archidektExample)
	}
	host := strings.TrimPrefix(strings.ToLower(u.Hostname()), "www.")
	if !strings.Contains(host, ".") {
		return "", "", invalidURL(archidektExample)
	}
	if host == "archidekt.com" {
		id, ok := archidektDeckID(u.Path)
		if !ok {
			return "", "", invalidURL("That Archidekt link isn't a deck page. Open the deck and copy its address.")
		}
		return "archidekt", id, nil
	}
	return "", "", unsupportedSite(host)
}

// archidektDeckID accepts /decks/{id} and /decks/{id}/{slug} where {id} is digits.
func archidektDeckID(path string) (string, bool) {
	parts := strings.Split(strings.Trim(path, "/"), "/")
	if len(parts) < 2 || len(parts) > 3 || parts[0] != "decks" || !isDigits(parts[1]) {
		return "", false
	}
	return parts[1], true
}

func isDigits(s string) bool {
	if s == "" {
		return false
	}
	for _, c := range s {
		if c < '0' || c > '9' {
			return false
		}
	}
	return true
}

// unsupportedSite builds the error for a host we know about but do not import, or any other host.
func unsupportedSite(host string) error {
	for _, s := range knownSites {
		if s.host != host || s.supported {
			continue
		}
		switch s.id {
		case "moxfield":
			return &ImportError{Code: CodeUnsupportedSite, Site: "moxfield",
				Message: "Moxfield links aren't supported yet. Only Archidekt links work in this version."}
		case "edhrec":
			return &ImportError{Code: CodeUnsupportedSite, Site: "edhrec",
				Message: "EDHREC links can't be imported. Open the deck on Archidekt and paste that link."}
		default:
			return &ImportError{Code: CodeUnsupportedSite, Site: s.id,
				Message: s.name + " links aren't supported yet. Only Archidekt links work in this version."}
		}
	}
	return &ImportError{Code: CodeUnsupportedSite, Site: "other", Message: archidektExample}
}

func invalidURL(message string) error {
	return &ImportError{Code: CodeInvalidURL, Message: message}
}
