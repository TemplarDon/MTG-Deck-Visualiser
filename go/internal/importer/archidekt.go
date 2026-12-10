package importer

import (
	"encoding/json"
	"strconv"
	"strings"

	"mtgviz/internal/gen/commonapi"
)

// archidektDeck holds only the fields of GET /api/decks/{id}/ that the importer uses.
type archidektDeck struct {
	ID         int64               `json:"id"`
	Name       string              `json:"name"`
	EdhBracket *int                `json:"edhBracket"`
	Private    bool                `json:"private"`
	Categories []archidektCategory `json:"categories"`
	Cards      []archidektEntry    `json:"cards"`
}

// archidektCategory is a deck-level category. IncludedInDeck is false for the maybeboard.
type archidektCategory struct {
	Name           string `json:"name"`
	IncludedInDeck bool   `json:"includedInDeck"`
}

// archidektEntry is one line of the deck. DeletedAt is set when the line was removed.
type archidektEntry struct {
	Quantity   int           `json:"quantity"`
	Categories []string      `json:"categories"`
	DeletedAt  *string       `json:"deletedAt"`
	Card       archidektCard `json:"card"`
}

type archidektCard struct {
	UID             string `json:"uid"`
	CollectorNumber string `json:"collectorNumber"`
	Edition         struct {
		EditionCode string `json:"editioncode"`
	} `json:"edition"`
	OracleCard struct {
		UID  string `json:"uid"`
		Name string `json:"name"`
	} `json:"oracleCard"`
}

// MapArchidekt turns an Archidekt deck response into a NormalisedDeck.
// A body that is not the expected JSON, or a private deck, is returned as an *ImportError
// (fetch_failed or deck_not_public).
func MapArchidekt(body []byte, sourceURL string) (commonapi.NormalisedDeck, error) {
	var deck archidektDeck
	if err := json.Unmarshal(body, &deck); err != nil || deck.ID == 0 {
		return commonapi.NormalisedDeck{}, &ImportError{Code: CodeFetchFailed,
			Message: "Couldn't read the deck from Archidekt (HTTP 200)."}
	}
	if deck.Private {
		return commonapi.NormalisedDeck{}, &ImportError{Code: CodeDeckNotPublic, Message: notPublicMessage}
	}
	inDeck := includedByCategory(deck.Categories)
	cards := make([]commonapi.CardRef, 0, len(deck.Cards))
	for _, entry := range deck.Cards {
		if entry.DeletedAt != nil || entry.Quantity < 1 {
			continue
		}
		cards = append(cards, cardRef(entry, boardFor(entry.Categories, inDeck)))
	}
	id := strconv.FormatInt(deck.ID, 10)
	return commonapi.NormalisedDeck{
		Source:       commonapi.Archidekt,
		SourceUrl:    sourceURL,
		SourceDeckId: &id,
		Name:         deck.Name,
		EdhBracket:   deck.EdhBracket,
		Cards:        cards,
	}, nil
}

// includedByCategory maps each deck category name (lower case) to its includedInDeck flag.
func includedByCategory(categories []archidektCategory) map[string]bool {
	out := make(map[string]bool, len(categories))
	for _, c := range categories {
		out[strings.ToLower(c.Name)] = c.IncludedInDeck
	}
	return out
}

// boardFor decides the board of one card from its categories.
// Commander if any category is "Commander". Maybe if it has categories and every one is
// excluded from the deck. Otherwise main.
func boardFor(categories []string, inDeck map[string]bool) commonapi.Board {
	for _, c := range categories {
		if strings.EqualFold(c, "Commander") {
			return commonapi.BoardCommander
		}
	}
	if len(categories) == 0 {
		return commonapi.BoardMain
	}
	for _, c := range categories {
		included, known := inDeck[strings.ToLower(c)]
		if !known || included {
			return commonapi.BoardMain
		}
	}
	return commonapi.BoardMaybe
}

// cardRef builds the CardRef for one deck line.
func cardRef(entry archidektEntry, board commonapi.Board) commonapi.CardRef {
	tags := append([]string{}, entry.Categories...)
	return commonapi.CardRef{
		Qty:             entry.Quantity,
		Name:            entry.Card.OracleCard.Name,
		Board:           board,
		ScryfallId:      optionalString(entry.Card.UID),
		OracleId:        optionalString(entry.Card.OracleCard.UID),
		Set:             optionalString(strings.ToLower(entry.Card.Edition.EditionCode)),
		CollectorNumber: optionalString(entry.Card.CollectorNumber),
		SiteTags:        &tags,
	}
}

// optionalString returns nil for an empty string, so the field is left out of the JSON.
func optionalString(s string) *string {
	if s == "" {
		return nil
	}
	return &s
}
