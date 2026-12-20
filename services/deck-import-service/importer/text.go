package importer

import (
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"regexp"
	"strconv"
	"strings"

	"mtgviz/libs/go-contracts/commonapi"
)

const (
	maxTextBytes = 100000
	maxCardLines = 1000
	maxQty       = 999
)

var (
	headerRe   = regexp.MustCompile(`(?i)^(?://\s*)?(commander|mainboard|deck|maybeboard|sideboard)\s*(?::\s*\d*|\(\s*\d+\s*\))?$`)
	csvStartRe = regexp.MustCompile(`(?i)^(\d+\s*,|qty\s*,\s*name\s*$)`)
	cardRe     = regexp.MustCompile(`^(\d+)[xX]?\s+(.+)$`)
	setRe      = regexp.MustCompile(`^(.+?)\s+\(([A-Za-z0-9]+)\)(?:\s+(\S+))?$`)
	trailerRe  = regexp.MustCompile(`\s*(\[[^\]]*\]|\^[^^]*\^|\*F\*)$`)
)

// ParseText turns a pasted or uploaded decklist into a NormalisedDeck.
// It reads either a sectioned text export or a headerless CSV of qty,name.
func ParseText(text, name string) (commonapi.NormalisedDeck, error) {
	if len(text) > maxTextBytes {
		return commonapi.NormalisedDeck{}, invalidText("That list is over 100000 bytes. Paste a shorter one.")
	}
	text = strings.ReplaceAll(strings.TrimPrefix(text, "\ufeff"), "\r\n", "\n")
	var cards []commonapi.CardRef
	var err error
	if isCSV(text) {
		cards, err = parseCSV(text)
	} else {
		cards, err = parseSectioned(text)
	}
	if err != nil {
		return commonapi.NormalisedDeck{}, err
	}
	if len(cards) == 0 {
		return commonapi.NormalisedDeck{}, invalidText("Paste a decklist first.")
	}
	name = strings.TrimSpace(name)
	if name == "" {
		name = "Imported deck"
	}
	return commonapi.NormalisedDeck{
		Source: commonapi.Text,
		Name:   name,
		Cards:  cards,
	}, nil
}

func invalidText(msg string) error {
	return &ImportError{Code: "invalid_text", Message: msg}
}

// isCSV reports whether the first real line starts with a quantity and a comma.
func isCSV(text string) bool {
	for _, line := range strings.Split(text, "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		return csvStartRe.MatchString(line)
	}
	return false
}

// parseSectioned reads a text export with optional section headers.
func parseSectioned(text string) ([]commonapi.CardRef, error) {
	var cards []commonapi.CardRef
	board := commonapi.BoardMain
	for i, raw := range strings.Split(text, "\n") {
		line := strings.TrimSpace(raw)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		if m := headerRe.FindStringSubmatch(line); m != nil {
			board = sectionBoard(m[1])
			continue
		}
		if len(cards) == maxCardLines {
			return nil, invalidText("A list can have at most 1000 card lines.")
		}
		card, err := parseCardLine(line, board, i+1)
		if err != nil {
			return nil, err
		}
		cards = append(cards, card)
	}
	return cards, nil
}

// sectionBoard maps a section header to its board. Maybeboard and Sideboard are both "maybe".
func sectionBoard(header string) commonapi.Board {
	switch strings.ToLower(header) {
	case "commander":
		return commonapi.BoardCommander
	case "maybeboard", "sideboard":
		return commonapi.BoardMaybe
	}
	return commonapi.BoardMain
}

// parseCardLine reads "1x Name (SET) 123 [Tag, Tag] ^Tag,#000^ *F*" and its variants.
func parseCardLine(line string, board commonapi.Board, lineNo int) (commonapi.CardRef, error) {
	body, tags := stripTrailers(line)
	m := cardRe.FindStringSubmatch(body)
	if m == nil {
		return commonapi.CardRef{}, notCardLine(lineNo, line)
	}
	qty, err := parseQty(m[1], lineNo)
	if err != nil {
		return commonapi.CardRef{}, err
	}
	cardName, set, num := m[2], "", ""
	if s := setRe.FindStringSubmatch(m[2]); s != nil {
		cardName, set, num = s[1], s[2], s[3]
	}
	cardName = strings.TrimSpace(cardName)
	if cardName == "" {
		return commonapi.CardRef{}, notCardLine(lineNo, line)
	}
	card := commonapi.CardRef{
		Qty:             qty,
		Name:            cardName,
		Board:           board,
		Set:             optionalString(strings.ToLower(set)),
		CollectorNumber: optionalString(num),
	}
	if len(tags) > 0 {
		card.SiteTags = &tags
	}
	return card, nil
}

// stripTrailers removes Archidekt tags and the foil marker from the end of a line.
// Bracketed tags come back as categories; ^...^ tags and *F* are dropped.
func stripTrailers(line string) (string, []string) {
	var cats []string
	for {
		loc := trailerRe.FindStringSubmatchIndex(line)
		if loc == nil {
			return strings.TrimSpace(line), cats
		}
		tok := line[loc[2]:loc[3]]
		if strings.HasPrefix(tok, "[") {
			cats = append(splitCats(tok[1:len(tok)-1]), cats...)
		}
		line = line[:loc[0]]
	}
}

// splitCats splits "Ramp, Mana Rock" into its trimmed, non-empty parts.
func splitCats(s string) []string {
	var out []string
	for _, p := range strings.Split(s, ",") {
		if p = strings.TrimSpace(p); p != "" {
			out = append(out, p)
		}
	}
	return out
}

// parseCSV reads headerless qty,name rows. An optional "qty,name" first row is skipped.
func parseCSV(text string) ([]commonapi.CardRef, error) {
	lines := strings.Split(text, "\n")
	r := csv.NewReader(strings.NewReader(text))
	r.Comment = '#'
	r.FieldsPerRecord = -1
	r.TrimLeadingSpace = true
	var cards []commonapi.CardRef
	for first := true; ; first = false {
		rec, err := r.Read()
		if err == io.EOF {
			break
		}
		lineNo, _ := r.FieldPos(0)
		if err != nil {
			var pe *csv.ParseError
			if errors.As(err, &pe) {
				lineNo = pe.Line
			}
			return nil, notCardLine(lineNo, lineAt(lines, lineNo))
		}
		if first && len(rec) == 2 && strings.EqualFold(strings.TrimSpace(rec[0]), "qty") &&
			strings.EqualFold(strings.TrimSpace(rec[1]), "name") {
			continue
		}
		if len(rec) != 2 || strings.TrimSpace(rec[1]) == "" {
			return nil, notCardLine(lineNo, lineAt(lines, lineNo))
		}
		qty, err := parseQty(strings.TrimSpace(rec[0]), lineNo)
		if err != nil {
			return nil, err
		}
		if len(cards) == maxCardLines {
			return nil, invalidText("A list can have at most 1000 card lines.")
		}
		cards = append(cards, commonapi.CardRef{
			Qty:   qty,
			Name:  strings.TrimSpace(rec[1]),
			Board: commonapi.BoardMain,
		})
	}
	return cards, nil
}

// parseQty checks that a quantity is a whole number from 1 to 999.
func parseQty(s string, lineNo int) (int, error) {
	n, err := strconv.Atoi(s)
	if err != nil || n < 1 || n > maxQty {
		return 0, invalidText(fmt.Sprintf("Line %d has quantity %s. Quantities go from 1 to 999.", lineNo, s))
	}
	return n, nil
}

// notCardLine is the error for a line that isn't a card.
func notCardLine(lineNo int, line string) error {
	return invalidText(fmt.Sprintf("Line %d isn't a card line: \"%s\"", lineNo, line))
}

// lineAt returns line n (1-based) of the text, trimmed, or "" when out of range.
func lineAt(lines []string, n int) string {
	if n >= 1 && n <= len(lines) {
		return strings.TrimSpace(lines[n-1])
	}
	return ""
}
