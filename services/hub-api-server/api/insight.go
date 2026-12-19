package api

// Card insight: one card in one deck, read-only. It joins the card data from carddb, the current analysis of the
// deck, and the AI's check of the card. Nothing here is saved.

import (
	"context"
	"log/slog"
	"net/http"
	"sort"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/llmapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// removedTag is the element type of CardInsight.removed_by_ai (an anonymous struct in the generated code).
type removedTag = struct {
	Keyword string `json:"keyword"`
	Reason  string `json:"reason"`
}

// removedReason is the reason shown for a baseline tag the AI judged wrong.
const removedReason = "Judged not to apply by the AI"

// badgeNotes says what each badge means for the bracket, one sentence each.
var badgeNotes = map[commonapi.Badge]string{
	commonapi.GC:    "Game Changer: counts toward the Game Changers rule in Bracket check.",
	commonapi.COMBO: "Part of a two-card combo, which puts the deck in Bracket 4.",
	commonapi.MLD:   "Mass land denial puts the deck in Bracket 4.",
	commonapi.XT:    "Extra turn card: counts toward the extra-turn rule.",
}

// GetCardInsight answers 404 when the card is not in the deck's current version.
func (s *Server) GetCardInsight(ctx context.Context, req publicapi.GetCardInsightRequestObject) (publicapi.GetCardInsightResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	a, err := s.analysisForDeck(ctx, row)
	if err != nil {
		return nil, err
	}
	inDeck, ok := findAnalysed(a.Cards, req.OracleId)
	if !ok {
		return nil, notFound("Card")
	}
	data, err := s.cardData(ctx, req.OracleId)
	if err != nil {
		return nil, err
	}
	insight := publicapi.CardInsight{
		DeckId:       row.ID,
		Card:         data,
		InDeck:       inDeck,
		Tags:         nonNilTags(inDeck.Tags),
		Partners:     partnersOf(a, req.OracleId),
		Combos:       combosOf(a, req.OracleId),
		BracketNotes: bracketNotes(inDeck.Badges),
	}
	if ai := s.cardAI(ctx, req.OracleId); ai != nil {
		removed := removedByAI(ai.Remove)
		insight.Ai = ai
		insight.RemovedByAi = &removed
	}
	return publicapi.GetCardInsight200JSONResponse(insight), nil
}

// cardData reads one card from carddb. A card carddb doesn't know is a 404.
func (s *Server) cardData(ctx context.Context, oracleID string) (commonapi.Card, error) {
	resp, err := s.carddb.GetCardWithResponse(ctx, oracleID)
	if err != nil || resp.StatusCode() >= 500 {
		return commonapi.Card{}, serviceDown("carddb", err)
	}
	if resp.JSON200 != nil {
		return *resp.JSON200, nil
	}
	if resp.StatusCode() == http.StatusNotFound {
		return commonapi.Card{}, notFound("Card")
	}
	return commonapi.Card{}, unexpectedReply("carddb", resp.StatusCode())
}

// cardAI is the AI's check of one card from llm, or nil when there is none or llm is down. The card still loads.
func (s *Server) cardAI(ctx context.Context, oracleID string) *commonapi.CardAITags {
	qctx, cancel := context.WithTimeout(ctx, llmQuickTimeout)
	defer cancel()
	resp, err := s.llm.GetCardsAIWithResponse(qctx, llmapi.GetCardsAIJSONRequestBody{OracleIds: []string{oracleID}})
	if err != nil || resp.StatusCode() >= 500 || resp.JSON200 == nil {
		if err != nil {
			slog.WarnContext(ctx, "card AI unavailable; insight shows no AI result", "oracle_id", oracleID, "err", err)
		}
		return nil
	}
	for i := range resp.JSON200.Cards {
		if resp.JSON200.Cards[i].OracleId == oracleID {
			ai := resp.JSON200.Cards[i]
			return &ai
		}
	}
	return nil
}

// findAnalysed returns the analysed card with this oracle id.
func findAnalysed(cards []commonapi.AnalysedCard, oracleID string) (commonapi.AnalysedCard, bool) {
	for _, c := range cards {
		if c.OracleId == oracleID {
			return c, true
		}
	}
	return commonapi.AnalysedCard{}, false
}

// nonNilTags keeps the tags as a list, so an untagged card shows [] and not null.
func nonNilTags(tags []commonapi.Tag) []commonapi.Tag {
	if tags == nil {
		return []commonapi.Tag{}
	}
	return tags
}

// removedByAI lists the AI's removals with the reason the insight shows. It is never nil.
func removedByAI(keywords []string) []removedTag {
	out := []removedTag{}
	for _, k := range keywords {
		out = append(out, removedTag{Keyword: k, Reason: removedReason})
	}
	return out
}

// partnersOf lists the cards that share an edge with this card, each with its score, the pair's strength and the
// keywords on this card that link them. Strongest pair first, then highest score, then by name. Analyses stored
// before strengths existed have no strength, so they sort by score as before.
func partnersOf(a commonapi.DeckAnalysis, oracleID string) []publicapi.CardPartner {
	byID := map[string]commonapi.AnalysedCard{}
	for _, c := range a.Cards {
		byID[c.OracleId] = c
	}
	partners := map[string]*publicapi.CardPartner{}
	var order []string
	for _, e := range a.Edges {
		var other, mine string
		switch oracleID {
		case e.A:
			other, mine = e.B, e.KeywordA
		case e.B:
			other, mine = e.A, e.KeywordB
		default:
			continue
		}
		card, known := byID[other]
		if other == oracleID || !known {
			continue
		}
		p, seen := partners[other]
		if !seen {
			p = &publicapi.CardPartner{OracleId: other, Name: card.Name, Score: card.Score, Keywords: []string{}}
			partners[other] = p
			order = append(order, other)
		}
		p.Keywords = appendOnce(p.Keywords, mine)
		theirs, breakdown := e.KeywordB, e.Breakdown
		if oracleID == e.B {
			theirs, breakdown = e.KeywordA, mirrored(e.Breakdown)
		}
		addLink(p, mine, theirs, breakdown)
		if e.Strength != nil && (p.Strength == nil || *e.Strength > *p.Strength) {
			v := *e.Strength
			p.Strength = &v
		}
		if e.Combo != nil && *e.Combo {
			yes := true
			p.Combo = &yes
		}
	}
	out := make([]publicapi.CardPartner, 0, len(order))
	for _, id := range order {
		out = append(out, *partners[id])
	}
	sort.SliceStable(out, func(i, j int) bool {
		if si, sj := strengthOf(out[i]), strengthOf(out[j]); si != sj {
			return si > sj
		}
		if out[i].Score != out[j].Score {
			return out[i].Score > out[j].Score
		}
		return out[i].Name < out[j].Name
	})
	return out
}

// partnerLink is the element type of CardPartner.links (an anonymous struct in the generated code).
type partnerLink = struct {
	Breakdown      *commonapi.LinkBreakdown `json:"breakdown,omitempty"`
	Keyword        string                   `json:"keyword"`
	PartnerKeyword string                   `json:"partner_keyword"`
}

// addLink adds one keyword link to a partner, keeping the list strongest first.
func addLink(p *publicapi.CardPartner, mine, theirs string, b *commonapi.LinkBreakdown) {
	var links []partnerLink
	if p.Links != nil {
		links = *p.Links
	}
	links = append(links, partnerLink{Keyword: mine, PartnerKeyword: theirs, Breakdown: b})
	sort.SliceStable(links, func(i, j int) bool { return linkValue(links[i]) > linkValue(links[j]) })
	p.Links = &links
}

// mirrored is the breakdown seen from the other card: its "a" figures are always the card the insight is about.
func mirrored(b *commonapi.LinkBreakdown) *commonapi.LinkBreakdown {
	if b == nil {
		return nil
	}
	m := *b
	m.EngineA, m.EngineB, m.CostA, m.CostB = b.EngineB, b.EngineA, b.CostB, b.CostA
	return &m
}

// linkValue is what a link is worth, or 0 when the analysis doesn't say.
func linkValue(l partnerLink) float32 {
	if l.Breakdown == nil {
		return 0
	}
	return l.Breakdown.Value
}

// strengthOf is the partner's pair strength, or -1 when the analysis has none.
func strengthOf(p publicapi.CardPartner) int {
	if p.Strength == nil {
		return -1
	}
	return *p.Strength
}

// appendOnce adds s to the list unless it is already there.
func appendOnce(list []string, s string) []string {
	for _, have := range list {
		if have == s {
			return list
		}
	}
	return append(list, s)
}

// combosOf lists the matched combos of the deck that use this card. It is never nil.
func combosOf(a commonapi.DeckAnalysis, oracleID string) []commonapi.Combo {
	out := []commonapi.Combo{}
	for _, c := range a.Bracket.Combos {
		for _, id := range c.OracleIds {
			if id == oracleID {
				out = append(out, c)
				break
			}
		}
	}
	return out
}

// bracketNotes gives one sentence per badge the card has. It is never nil.
func bracketNotes(badges []commonapi.Badge) []string {
	out := []string{}
	for _, b := range badges {
		if note, ok := badgeNotes[b]; ok {
			out = append(out, note)
		}
	}
	return out
}
