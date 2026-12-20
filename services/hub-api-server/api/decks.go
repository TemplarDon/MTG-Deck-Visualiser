package api

// Decks: the list, one deck with its analysis, rename, delete, intent, reimport and synergy focus.

import (
	"context"
	"fmt"
	"log/slog"
	"strings"
	"unicode/utf8"

	"mtgviz/libs/go-contracts/analysisapi"
	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// summaryCommander is the element type of DeckSummary.commanders (an anonymous struct in the generated code).
type summaryCommander = struct {
	ImageUris *commonapi.ImageUris `json:"image_uris,omitempty"`
	Name      string               `json:"name"`
	OracleId  string               `json:"oracle_id"`
}

// ---------- analysis ----------

// analyse sends one deck version to the analysis service and returns what it stored.
func (s *Server) analyse(ctx context.Context, deckID, versionID int64) (commonapi.DeckAnalysis, error) {
	cards, err := versionCards(ctx, s.pool, versionID)
	if err != nil {
		return commonapi.DeckAnalysis{}, err
	}
	intent, err := getIntent(ctx, s.pool, deckID)
	if err != nil {
		return commonapi.DeckAnalysis{}, err
	}
	threshold, err := getThreshold(ctx, s.pool)
	if err != nil {
		return commonapi.DeckAnalysis{}, err
	}
	resp, err := s.analysis.AnalyseDeckWithResponse(ctx, analysisapi.AnalyseRequest{
		DeckVersionId: versionID,
		Cards:         cards,
		Intent:        intent,
		Settings:      commonapi.AnalysisSettings{ExtraTurnThreshold: threshold},
	})
	if err != nil || resp.StatusCode() >= 500 {
		return commonapi.DeckAnalysis{}, serviceDown("analysis", err)
	}
	if resp.JSON200 == nil {
		return commonapi.DeckAnalysis{}, unexpectedReply("analysis", resp.StatusCode())
	}
	return *resp.JSON200, nil
}

// getAnalysis returns the stored analysis of a version, or nil when it has none or it is out of date.
func (s *Server) getAnalysis(ctx context.Context, versionID int64) (*commonapi.DeckAnalysis, error) {
	threshold, err := getThreshold(ctx, s.pool)
	if err != nil {
		return nil, err
	}
	resp, err := s.analysis.GetAnalysisWithResponse(ctx, versionID,
		&analysisapi.GetAnalysisParams{ExtraTurnThreshold: &threshold})
	if err != nil || resp.StatusCode() >= 500 {
		return nil, serviceDown("analysis", err)
	}
	if resp.JSON200 != nil {
		return resp.JSON200, nil
	}
	if resp.StatusCode() == 404 {
		return nil, nil
	}
	return nil, unexpectedReply("analysis", resp.StatusCode())
}

// analysisForDeck returns the deck's stored analysis, running the analysis first when there is none.
func (s *Server) analysisForDeck(ctx context.Context, row deckRow) (commonapi.DeckAnalysis, error) {
	if row.VersionID == 0 {
		return commonapi.DeckAnalysis{}, fmt.Errorf("deck %d has no version", row.ID)
	}
	a, err := s.getAnalysis(ctx, row.VersionID)
	if err != nil {
		return commonapi.DeckAnalysis{}, err
	}
	if a != nil {
		return *a, nil
	}
	return s.analyse(ctx, row.ID, row.VersionID)
}

// analysisOrNil is analysisForDeck for the list views. A failing analysis is nil, not an error.
func (s *Server) analysisOrNil(ctx context.Context, row deckRow) *commonapi.DeckAnalysis {
	if row.VersionID == 0 {
		return nil
	}
	a, err := s.analysisForDeck(ctx, row)
	if err != nil {
		slog.WarnContext(ctx, "analysis unavailable for deck list", "version_id", row.VersionID, "err", err)
		return nil
	}
	return &a
}

// isStale reports whether an analysis used older card data than carddb now has. False when carddb is down.
func (s *Server) isStale(ctx context.Context, dataVersion string) bool {
	resp, err := s.carddb.GetVersionsWithResponse(ctx)
	if err != nil || resp.JSON200 == nil {
		if err != nil {
			slog.WarnContext(ctx, "carddb unavailable for staleness check", "err", err)
		}
		return false
	}
	return resp.JSON200.DataVersion != dataVersion
}

// ---------- views ----------

// summarise builds the list entries. Commander names and art come from one carddb call.
// If carddb is down, the entries keep the commander oracle ids with empty names and no art.
// Bracket and power come from each deck's analysis, made again when out of date, and stay empty when it fails.
func (s *Server) summarise(ctx context.Context, rows []deckRow) ([]publicapi.DeckSummary, error) {
	var ids []string
	for _, r := range rows {
		ids = append(ids, r.CommanderIDs...)
	}
	cards := map[string]commonapi.Card{}
	if len(ids) > 0 {
		list, err := s.fetchCards(ctx, uniqueStrings(ids))
		if err != nil {
			slog.WarnContext(ctx, "carddb unavailable for deck list; commander names left empty", "err", err)
		} else {
			cards = cardIndex(list)
		}
	}
	out := make([]publicapi.DeckSummary, 0, len(rows))
	for _, r := range rows {
		out = append(out, deckSummary(r, cards, s.analysisOrNil(ctx, r)))
	}
	return out, nil
}

// deckSummary is one entry of the deck list.
func deckSummary(r deckRow, cards map[string]commonapi.Card, a *commonapi.DeckAnalysis) publicapi.DeckSummary {
	commanders := make([]summaryCommander, 0, len(r.CommanderIDs))
	for _, id := range r.CommanderIDs {
		name, art := "", (*commonapi.ImageUris)(nil)
		if c, ok := cards[id]; ok {
			name, art = c.Name, c.ImageUris
		}
		commanders = append(commanders, summaryCommander{ImageUris: art, Name: name, OracleId: id})
	}
	overBy := 0
	sum := publicapi.DeckSummary{
		Id:            r.ID,
		Name:          r.Name,
		Commanders:    commanders,
		ColorIdentity: nonNil(r.ColorIdentity),
		CardCount:     r.CardCount,
		SourceSite:    r.SourceSite,
		SourceUrl:     r.SourceURL,
		OpenedAt:      r.OpenedAt,
		UpdatedAt:     r.UpdatedAt,
		TargetBracket: r.TargetBracket,
		OverBy:        &overBy,
	}
	if a != nil {
		estimate := a.Bracket.Estimate
		name := string(a.Bracket.EstimateName)
		over := a.Bracket.OverBy
		power := a.Power.Score
		sum.Bracket = &estimate
		sum.BracketName = &name
		sum.OverBy = &over
		sum.Power = &power
	}
	return sum
}

// withCategories copies the source site's categories onto the analysed cards. They only group cards on the deck
// page, so a failed read leaves them out instead of failing the page.
func (s *Server) withCategories(ctx context.Context, versionID int64, cards []commonapi.AnalysedCard) {
	byCard, err := versionCategories(ctx, s.pool, versionID)
	if err != nil {
		slog.WarnContext(ctx, "card categories unavailable", "version_id", versionID, "err", err)
		return
	}
	for i := range cards {
		if names := byCard[cards[i].OracleId+"/"+string(cards[i].Board)]; len(names) > 0 {
			cards[i].Categories = &names
		}
	}
}

// deckDetail is the full deck view for one analysis and intent.
func (s *Server) deckDetail(ctx context.Context, row deckRow, a commonapi.DeckAnalysis, in commonapi.Intent) publicapi.DeckDetail {
	s.withCategories(ctx, row.VersionID, a.Cards)
	return publicapi.DeckDetail{
		Id:         row.ID,
		Name:       row.Name,
		SourceSite: row.SourceSite,
		SourceUrl:  row.SourceURL,
		VersionId:  row.VersionID,
		Intent:     in,
		CreatedAt:  row.CreatedAt,
		UpdatedAt:  row.UpdatedAt,
		Stale:      s.isStale(ctx, a.DataVersion),
		Analysis:   a,
		Ai:         s.aiStatus(ctx, row.VersionID),
	}
}

// pendingViews turns unfinished imports into the list entries.
func pendingViews(rows []pendingRow) []publicapi.PendingImport {
	out := make([]publicapi.PendingImport, 0, len(rows))
	for _, r := range rows {
		names := []string{}
		var deckName *string
		if r.Preview != nil {
			name := r.Preview.DeckName
			deckName = &name
			for _, c := range r.Preview.Commanders {
				names = append(names, c.Name)
			}
		}
		reason := pendingReason(r.Pending)
		out = append(out, publicapi.PendingImport{
			Id:             r.ID,
			Url:            r.URL,
			Status:         publicapi.PendingImportStatus(r.Status),
			DeckName:       deckName,
			CommanderNames: &names,
			Reason:         &reason,
			CreatedAt:      r.CreatedAt,
		})
	}
	return out
}

// pendingReason is the one line the list shows for an unfinished import.
func pendingReason(p *publicapi.PendingChoices) string {
	switch {
	case p == nil:
		return "Ready to finish"
	case p.NeedsCommander:
		return "Pick a commander"
	case len(p.Unresolved) > 0:
		return fmt.Sprintf("Choose %d cards", len(p.Unresolved))
	}
	return "Ready to finish"
}

// ---------- validation ----------

// validName trims a deck name and checks it is 1 to 200 characters.
func validName(name string) (string, error) {
	trimmed := strings.TrimSpace(name)
	if n := utf8.RuneCountInString(trimmed); n < 1 || n > 200 {
		return "", validationFailed("A deck name is 1 to 200 characters.")
	}
	return trimmed, nil
}

// validateIntent checks the intent answers: bracket 1 to 5 and the listed enum values. Nulls are allowed.
func validateIntent(in commonapi.Intent) error {
	if in.TargetBracket != nil && (*in.TargetBracket < 1 || *in.TargetBracket > 5) {
		return validationFailed("The target bracket is 1 to 5.")
	}
	if in.WinTurn != nil {
		switch *in.WinTurn {
		case "by_4", "5_6", "7_8", "9_plus":
		default:
			return validationFailed("Pick one of the listed win turns.")
		}
	}
	if in.ComboTiming != nil {
		switch *in.ComboTiming {
		case "early", "late", "none":
		default:
			return validationFailed("Pick one of the listed combo timings.")
		}
	}
	return nil
}

// ---------- operations ----------

// ListDecks returns every saved deck and the unfinished imports.
func (s *Server) ListDecks(ctx context.Context, _ publicapi.ListDecksRequestObject) (publicapi.ListDecksResponseObject, error) {
	rows, err := s.listDecks(ctx)
	if err != nil {
		return nil, err
	}
	decks, err := s.summarise(ctx, rows)
	if err != nil {
		return nil, err
	}
	pending, err := s.pendingImports(ctx)
	if err != nil {
		return nil, err
	}
	return publicapi.ListDecks200JSONResponse{Decks: decks, PendingImports: pendingViews(pending)}, nil
}

// GetDeck returns one deck with its full analysis. It also sets opened_at.
func (s *Server) GetDeck(ctx context.Context, req publicapi.GetDeckRequestObject) (publicapi.GetDeckResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	if err := s.touchOpened(ctx, row.ID); err != nil {
		return nil, err
	}
	a, err := s.analysisForDeck(ctx, row)
	if err != nil {
		return nil, err
	}
	in, err := getIntent(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	return publicapi.GetDeck200JSONResponse(s.deckDetail(ctx, row, a, in)), nil
}

// DeleteDeck removes a deck. Its imports stay, with no deck. The analyses, AI jobs and AI reviews that the other
// services keep for its versions are cleared too; per-card AI results are shared by all decks and stay.
func (s *Server) DeleteDeck(ctx context.Context, req publicapi.DeleteDeckRequestObject) (publicapi.DeleteDeckResponseObject, error) {
	gone, err := s.deleteDeck(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	s.purgeDeckData(ctx, req.DeckId, gone)
	return publicapi.DeleteDeck204Response{}, nil
}

// UpdateDeck renames a deck and returns its list entry.
func (s *Server) UpdateDeck(ctx context.Context, req publicapi.UpdateDeckRequestObject) (publicapi.UpdateDeckResponseObject, error) {
	if req.Body == nil || req.Body.Name == nil {
		return nil, validationFailed("Give the deck a name.")
	}
	name, err := validName(*req.Body.Name)
	if err != nil {
		return nil, err
	}
	if err := s.renameDeck(ctx, req.DeckId, name); err != nil {
		return nil, err
	}
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	sums, err := s.summarise(ctx, []deckRow{row})
	if err != nil {
		return nil, err
	}
	return publicapi.UpdateDeck200JSONResponse(sums[0]), nil
}

// PutIntent saves the intent answers, runs the analysis again and returns the deck.
func (s *Server) PutIntent(ctx context.Context, req publicapi.PutIntentRequestObject) (publicapi.PutIntentResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	var in commonapi.Intent
	if req.Body != nil {
		in = *req.Body
	}
	if err := validateIntent(in); err != nil {
		return nil, err
	}
	if err := upsertIntent(ctx, s.pool, row.ID, in); err != nil {
		return nil, err
	}
	a, err := s.analyse(ctx, row.ID, row.VersionID)
	if err != nil {
		return nil, err
	}
	return publicapi.PutIntent200JSONResponse(s.deckDetail(ctx, row, a, in)), nil
}

// ReimportDeck fetches the deck's link again and carries the user's earlier choices over to the fresh copy. A new
// version is written only when the decklist changed. When something is still open, the reimport is stored as a
// needs_input import for the same link, the deck keeps its version, and the reply names that import.
func (s *Server) ReimportDeck(ctx context.Context, req publicapi.ReimportDeckRequestObject) (publicapi.ReimportDeckResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	if row.SourceURL == nil || *row.SourceURL == "" {
		return nil, validationFailed("This deck has no link to fetch again.")
	}
	deck, err := s.fetchDeck(ctx, *row.SourceURL)
	if err != nil {
		return nil, err
	}
	results, cards, err := s.matchDeck(ctx, deck)
	if err != nil {
		return nil, err
	}
	applyResolution(&deck, results)
	st := resolvedState{Results: results, Cards: cards, Dropped: []int{}}

	prior, found, err := s.latestDoneImport(ctx, row.ID)
	if err != nil {
		return nil, err
	}
	if found {
		if err := s.carryOver(ctx, &deck, &st, prior, row.CommanderIDs); err != nil {
			return nil, err
		}
	}
	d, err := s.derive(ctx, deck, st)
	if err != nil {
		return nil, err
	}
	if d.Status == statusNeedsInput {
		importID, err := s.storeReimportInput(ctx, row.ID, *row.SourceURL, deck, st, d)
		if err != nil {
			return nil, err
		}
		return publicapi.ReimportDeck200JSONResponse{Changed: false, DeckId: row.ID, VersionId: row.VersionID, ImportId: &importID}, nil
	}
	commanders, identity := commanderInfo(deck, st)

	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return nil, err
	}
	defer func() { _ = tx.Rollback(ctx) }()
	versionID, changed, err := saveVersionIfChanged(ctx, tx, row.ID, deckCardRows(deck, st), commanders, identity)
	if err != nil {
		return nil, err
	}
	if err := tx.Commit(ctx); err != nil {
		return nil, err
	}
	if changed {
		if _, err := s.analyse(ctx, row.ID, versionID); err != nil {
			slog.WarnContext(ctx, "analysis after reimport failed; the deck page will retry", "deck_id", row.ID, "err", err)
		}
		s.queueCardPass(ctx, versionID)
	}
	return publicapi.ReimportDeck200JSONResponse{Changed: changed, DeckId: row.ID, VersionId: versionID}, nil
}

// storeReimportInput keeps an incomplete reimport as a needs_input import, shaped like one CreateImport stores, so
// the import screen answers it into this deck. A link that already has an unfinished import keeps that one, with
// the answers the user has given so far, and returns its id.
func (s *Server) storeReimportInput(ctx context.Context, deckID int64, link string, deck commonapi.NormalisedDeck, st resolvedState, d derivedImport) (int64, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return 0, err
	}
	defer func() { _ = tx.Rollback(ctx) }()
	// Two reimports of one deck wait here, so the second sees the import the first stored.
	if err := lockDeckLink(ctx, tx, deckID); err != nil {
		return 0, err
	}
	if id, found, err := openImportForLink(ctx, tx, link); err != nil || found {
		return id, err
	}
	row, err := s.insertImport(ctx, tx, importRow{
		URL: link, Status: statusNeedsInput, Normalised: deck, State: st, Preview: &d.Preview, Pending: &d.Pending,
	})
	if err != nil {
		return 0, err
	}
	if err := tx.Commit(ctx); err != nil {
		return 0, err
	}
	return row.ID, nil
}

// GetFocus returns the synergy focus graph for one card. The analysis decides 404s.
func (s *Server) GetFocus(ctx context.Context, req publicapi.GetFocusRequestObject) (publicapi.GetFocusResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	if req.Params.OracleId == "" {
		return nil, validationFailed("Say which card to focus on.")
	}
	depth := 1
	if req.Params.Depth != nil {
		depth = *req.Params.Depth
	}
	if depth < 1 || depth > 2 {
		return nil, validationFailed("Depth is 1 or 2.")
	}
	threshold, err := getThreshold(ctx, s.pool)
	if err != nil {
		return nil, err
	}
	params := &analysisapi.GetFocusParams{OracleId: req.Params.OracleId, Depth: &depth, ExtraTurnThreshold: &threshold}
	resp, err := s.analysis.GetFocusWithResponse(ctx, row.VersionID, params)
	// A 404 can mean the stored analysis is out of date: make sure there is a current one and ask again.
	if err == nil && resp.StatusCode() == 404 && row.VersionID != 0 {
		if _, err := s.analysisForDeck(ctx, row); err != nil {
			return nil, err
		}
		resp, err = s.analysis.GetFocusWithResponse(ctx, row.VersionID, params)
	}
	if err != nil || resp.StatusCode() >= 500 {
		return nil, serviceDown("analysis", err)
	}
	switch {
	case resp.JSON200 != nil:
		return publicapi.GetFocus200JSONResponse(*resp.JSON200), nil
	case resp.JSON404 != nil:
		return nil, &apiError{Status: 404, Code: resp.JSON404.Error.Code, Message: resp.JSON404.Error.Message}
	}
	return nil, unexpectedReply("analysis", resp.StatusCode())
}
