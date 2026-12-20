package importer

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"mtgviz/libs/go-contracts/commonapi"
)

// cardLine is one card as "2x Name [board] set=.. num=.. tags=[..]", for compact table checks.
func cardLine(c commonapi.CardRef) string {
	deref := func(p *string) string {
		if p == nil {
			return ""
		}
		return *p
	}
	var tags []string
	if c.SiteTags != nil {
		tags = *c.SiteTags
	}
	return fmt.Sprintf("%dx %s [%s] set=%s num=%s tags=%v",
		c.Qty, c.Name, c.Board, deref(c.Set), deref(c.CollectorNumber), tags)
}

func TestParseTextCards(t *testing.T) {
	cases := []struct {
		name string
		text string
		want []string
	}{
		{
			name: "sections with set, foil and maybe",
			text: "Commander\n1x Korvold, Fae-Cursed King (KHM) 230\n\nMainboard\n1 Sol Ring\n" +
				"2x Forest (ZNR) 281 *F*\n\nMaybeboard\n1 Sheoldred, the Apocalypse\n",
			want: []string{
				"1x Korvold, Fae-Cursed King [commander] set=khm num=230 tags=[]",
				"1x Sol Ring [main] set= num= tags=[]",
				"2x Forest [main] set=znr num=281 tags=[]",
				"1x Sheoldred, the Apocalypse [maybe] set= num= tags=[]",
			},
		},
		{
			name: "no header means main board",
			text: "1 Sol Ring\n2 Forest\n",
			want: []string{
				"1x Sol Ring [main] set= num= tags=[]",
				"2x Forest [main] set= num= tags=[]",
			},
		},
		{
			name: "tags and categories at the end of a line",
			text: "1x Sol Ring (C21) 263 [Ramp, Mana Rock] ^Have,#000^\n1 Arcane Signet *F* [Ramp]\n",
			want: []string{
				"1x Sol Ring [main] set=c21 num=263 tags=[Ramp Mana Rock]",
				"1x Arcane Signet [main] set= num= tags=[Ramp]",
			},
		},
		{
			name: "double-faced name kept whole",
			text: "1 Fire // Ice (MH1) 1\n",
			want: []string{"1x Fire // Ice [main] set=mh1 num=1 tags=[]"},
		},
		{
			name: "header variants",
			text: "// Deck (99)\n1 Sol Ring\nCOMMANDER:\n1 Atraxa\nsideboard\n1 Tormod's Crypt\nDeck: 2\n1 Island\n",
			want: []string{
				"1x Sol Ring [main] set= num= tags=[]",
				"1x Atraxa [commander] set= num= tags=[]",
				"1x Tormod's Crypt [maybe] set= num= tags=[]",
				"1x Island [main] set= num= tags=[]",
			},
		},
		{
			name: "comments, blank lines, BOM and CRLF",
			text: "\ufeff# my deck\r\n\r\n1 Sol Ring\r\n# note\r\n\r\n2 Forest\r\n",
			want: []string{
				"1x Sol Ring [main] set= num= tags=[]",
				"2x Forest [main] set= num= tags=[]",
			},
		},
		{
			name: "csv with quoted name and header row",
			text: "qty,name\n1,\"Korvold, Fae-Cursed King\"\n2,Forest\n",
			want: []string{
				"1x Korvold, Fae-Cursed King [main] set= num= tags=[]",
				"2x Forest [main] set= num= tags=[]",
			},
		},
		{
			name: "csv without header, BOM and CRLF",
			text: "\ufeff1,Sol Ring\r\n3,\"Island\"\r\n",
			want: []string{
				"1x Sol Ring [main] set= num= tags=[]",
				"3x Island [main] set= num= tags=[]",
			},
		},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			deck, err := ParseText(c.text, "")
			if err != nil {
				t.Fatal(err)
			}
			var got []string
			for _, card := range deck.Cards {
				got = append(got, cardLine(card))
			}
			if strings.Join(got, "\n") != strings.Join(c.want, "\n") {
				t.Errorf("cards:\n got %q\nwant %q", got, c.want)
			}
		})
	}
}

func TestParseTextDeckFields(t *testing.T) {
	deck, err := ParseText("1 Sol Ring", "  My Deck  ")
	if err != nil {
		t.Fatal(err)
	}
	if deck.Source != commonapi.Text || deck.SourceUrl != "" || deck.SourceDeckId != nil || deck.Name != "My Deck" {
		t.Errorf("deck fields: %q %q %v %q", deck.Source, deck.SourceUrl, deck.SourceDeckId, deck.Name)
	}
	deck, err = ParseText("1 Sol Ring", "   ")
	if err != nil {
		t.Fatal(err)
	}
	if deck.Name != "Imported deck" {
		t.Errorf("default name: %q", deck.Name)
	}
}

func TestParseTextErrors(t *testing.T) {
	cases := []struct {
		name string
		text string
		want string
	}{
		{"empty", "", "Paste a decklist first."},
		{"only blanks and comments", "  \n\n# nothing here\n", "Paste a decklist first."},
		{"line that is not a card", "1 Sol Ring\n\n# note\n\nNot a card\n", `Line 5 isn't a card line: "Not a card"`},
		{"quantity zero", "0 Sol Ring\n", "Line 1 has quantity 0. Quantities go from 1 to 999."},
		{"quantity too big", "1 Sol Ring\n1000 Forest\n", "Line 2 has quantity 1000. Quantities go from 1 to 999."},
		{"csv quantity zero", "1,Sol Ring\n0,Forest\n", "Line 2 has quantity 0. Quantities go from 1 to 999."},
		{"csv name missing", "1,Sol Ring\n2,\n", `Line 2 isn't a card line: "2,"`},
		{"too many card lines", strings.Repeat("1 Sol Ring\n", 1001), "A list can have at most 1000 card lines."},
		{"too many bytes", strings.Repeat("1 Sol Ring\n", 10000), "That list is over 100000 bytes. Paste a shorter one."},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := ParseText(c.text, "")
			if ie := asImportError(t, err); ie.Code != "invalid_text" || ie.Message != c.want {
				t.Errorf("got %q %q, want invalid_text %q", ie.Code, ie.Message, c.want)
			}
		})
	}
}

func TestParseTextAtLimit(t *testing.T) {
	deck, err := ParseText(strings.Repeat("1 Sol Ring\n", 1000), "")
	if err != nil {
		t.Fatalf("1000 card lines should parse: %v", err)
	}
	if len(deck.Cards) != 1000 {
		t.Errorf("cards: %d", len(deck.Cards))
	}
}

// postParse sends one POST /parse to the handler and returns the recorded response.
func postParse(h http.Handler, body string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(http.MethodPost, "/parse", bytes.NewBufferString(body))
	req.Header.Set("Content-Type", "application/json")
	rec := httptest.NewRecorder()
	h.ServeHTTP(rec, req)
	return rec
}

func TestHandlerParse(t *testing.T) {
	h := NewServer(nil).Handler()

	rec := postParse(h, `{"text":"1 Sol Ring\n2 Forest","name":" My deck "}`)
	if rec.Code != http.StatusOK {
		t.Fatalf("status %d: %s", rec.Code, rec.Body.String())
	}
	var deck commonapi.NormalisedDeck
	if err := json.Unmarshal(rec.Body.Bytes(), &deck); err != nil {
		t.Fatalf("response is not a NormalisedDeck: %v", err)
	}
	if deck.Source != commonapi.Text || deck.Name != "My deck" || len(deck.Cards) != 2 {
		t.Errorf("deck: source %q name %q cards %d", deck.Source, deck.Name, len(deck.Cards))
	}

	rec = postParse(h, `{"text":"   "}`)
	if rec.Code != http.StatusUnprocessableEntity {
		t.Fatalf("status %d: %s", rec.Code, rec.Body.String())
	}
	var body commonapi.Error
	if err := json.Unmarshal(rec.Body.Bytes(), &body); err != nil {
		t.Fatal(err)
	}
	if body.Error.Code != "invalid_text" || body.Error.Message != "Paste a decklist first." {
		t.Errorf("error body: %+v", body.Error)
	}
}
