package api

// The import flow: a pasted link is fetched, its cards are matched against card data, the preview and
// the open choices are worked out, and the user confirms. See "Import flow" in docs/archive/briefs/G-api.md.

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"log/slog"
	"net/http"
	"sort"
	"strings"

	"mtgviz/libs/go-contracts/carddbapi"
	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/importerapi"
	"mtgviz/libs/go-contracts/publicapi"
)

const (
	statusNeedsInput = "needs_input"
	statusReady      = "ready"
	statusDone       = "done"
	maxBatch         = 500 // the largest list carddb accepts in one call
)

// wubrg is the colour order every colour list uses.
var wubrg = []string{"W", "U", "B", "R", "G"}

// resolvedState is what an import keeps between requests (the app.imports.resolved column).
type resolvedState struct {
	Results []commonapi.ResolvedRef `json:"results"`          // carddb's answer for each card index
	Cards   []commonapi.Card        `json:"cards"`            // card data for every oracle id seen so far
	Dropped []int                   `json:"dropped"`          // card indexes the user left out
	Intent  *commonapi.Intent       `json:"intent,omitempty"` // intent given with an answer, saved on confirm
	Name    *string                 `json:"name,omitempty"`   // deck name given with an answer
}

// derivedImport is the preview and the open choices worked out from an import's state.
type derivedImport struct {
	Preview publicapi.ImportPreview
	Pending publicapi.PendingChoices
	Status  string
}

// ---------- calls to the other services ----------

// fetchDeck asks the importer for the deck behind a link.
func (s *Server) fetchDeck(ctx context.Context, link string) (commonapi.NormalisedDeck, error) {
	resp, err := s.importer.FetchDeckWithResponse(ctx, importerapi.FetchDeckJSONRequestBody{Url: link})
	if err != nil || resp.StatusCode() >= 500 {
		return commonapi.NormalisedDeck{}, serviceDown("importer", err)
	}
	switch {
	case resp.JSON200 != nil:
		return *resp.JSON200, nil
	case resp.JSON422 != nil:
		return commonapi.NormalisedDeck{}, passThrough(http.StatusUnprocessableEntity, *resp.JSON422)
	}
	return commonapi.NormalisedDeck{}, unexpectedReply("importer", resp.StatusCode())
}

// resolveRefs asks carddb to match each card line. The result is in the same order as refs.
func (s *Server) resolveRefs(ctx context.Context, refs []commonapi.CardRef) ([]commonapi.ResolvedRef, error) {
	if refs == nil {
		refs = []commonapi.CardRef{}
	}
	resp, err := s.carddb.ResolveRefsWithResponse(ctx, carddbapi.ResolveRefsJSONRequestBody{Refs: refs})
	if err != nil || resp.StatusCode() >= 500 {
		return nil, serviceDown("carddb", err)
	}
	if resp.JSON200 == nil {
		return nil, unexpectedReply("carddb", resp.StatusCode())
	}
	results := make([]commonapi.ResolvedRef, len(refs))
	filled := make([]bool, len(refs))
	for _, r := range resp.JSON200.Results {
		if r.Index < 0 || r.Index >= len(refs) {
			return nil, unexpectedReply("carddb", resp.StatusCode())
		}
		results[r.Index] = r
		filled[r.Index] = true
	}
	for _, ok := range filled {
		if !ok {
			return nil, unexpectedReply("carddb", resp.StatusCode())
		}
	}
	return results, nil
}

// fetchCards asks carddb for the card data of these oracle ids. Unknown ids are left out of the answer.
func (s *Server) fetchCards(ctx context.Context, ids []string) ([]commonapi.Card, error) {
	var out []commonapi.Card
	for start := 0; start < len(ids); start += maxBatch {
		end := min(start+maxBatch, len(ids))
		resp, err := s.carddb.GetCardsBatchWithResponse(ctx, carddbapi.GetCardsBatchJSONRequestBody{OracleIds: ids[start:end]})
		if err != nil || resp.StatusCode() >= 500 {
			return nil, serviceDown("carddb", err)
		}
		if resp.JSON200 == nil {
			return nil, unexpectedReply("carddb", resp.StatusCode())
		}
		out = append(out, resp.JSON200.Cards...)
	}
	return out, nil
}

// countTwoCardCombos counts the combos of exactly two cards that these oracle ids make up.
func (s *Server) countTwoCardCombos(ctx context.Context, ids []string) (int, error) {
	if len(ids) == 0 {
		return 0, nil
	}
	resp, err := s.carddb.MatchCombosWithResponse(ctx, carddbapi.MatchCombosJSONRequestBody{OracleIds: ids})
	if err != nil || resp.StatusCode() >= 500 {
		return 0, serviceDown("carddb", err)
	}
	if resp.JSON200 == nil {
		return 0, unexpectedReply("carddb", resp.StatusCode())
	}
	n := 0
	for _, c := range resp.JSON200.Combos {
		if c.CardCount == 2 {
			n++
		}
	}
	return n, nil
}

// matchDeck resolves a deck's cards and fetches the card data for every match.
func (s *Server) matchDeck(ctx context.Context, deck commonapi.NormalisedDeck) ([]commonapi.ResolvedRef, []commonapi.Card, error) {
	results, err := s.resolveRefs(ctx, deck.Cards)
	if err != nil {
		return nil, nil, err
	}
	var ids []string
	for _, r := range results {
		if r.Status == commonapi.Resolved && r.OracleId != nil {
			ids = append(ids, *r.OracleId)
		}
	}
	cards, err := s.fetchCards(ctx, uniqueStrings(ids))
	if err != nil {
		return nil, nil, err
	}
	return results, cards, nil
}

// ensureCards fetches card data for any of these oracle ids that the state doesn't have yet.
// An id carddb doesn't know is a 422, because the user picked it.
func (s *Server) ensureCards(ctx context.Context, st *resolvedState, ids []string) error {
	have := cardIndex(st.Cards)
	var missing []string
	for _, id := range uniqueStrings(ids) {
		if _, ok := have[id]; !ok {
			missing = append(missing, id)
		}
	}
	if len(missing) == 0 {
		return nil
	}
	cards, err := s.fetchCards(ctx, missing)
	if err != nil {
		return err
	}
	st.Cards = append(st.Cards, cards...)
	have = cardIndex(st.Cards)
	for _, id := range missing {
		if _, ok := have[id]; !ok {
			return validationFailed("One of the cards you picked isn't in our card data.")
		}
	}
	return nil
}

// ---------- the preview and the open choices ----------

// derive works out the preview, the open choices and the status from the working deck and its state.
// It asks carddb for the two-card combos of the resolved commander and main cards.
func (s *Server) derive(ctx context.Context, deck commonapi.NormalisedDeck, st resolvedState) (derivedImport, error) {
	cards := cardIndex(st.Cards)
	dropped := droppedSet(st.Dropped)
	var (
		cardCount, lineCount, matched, maybe int
		pending                              = publicapi.PendingChoices{CommanderCandidates: []commonapi.CardCandidate{}, Unresolved: []publicapi.UnresolvedCard{}}
		commanders, playable                 []commonapi.Card
		playableIDs                          []string
		candidateSeen                        = map[string]bool{}
	)
	for i, ref := range deck.Cards {
		if dropped[i] {
			continue
		}
		if ref.Board == commonapi.BoardMaybe {
			maybe += ref.Qty
			continue
		}
		cardCount += ref.Qty
		lineCount++
		if ref.OracleId == nil {
			pending.Unresolved = append(pending.Unresolved, unresolvedCard(i, ref, st.Results[i]))
			continue
		}
		card, ok := cards[*ref.OracleId]
		if !ok {
			return derivedImport{}, fmt.Errorf("no card data for resolved oracle id %s", *ref.OracleId)
		}
		matched++
		playable = append(playable, card)
		playableIDs = append(playableIDs, card.OracleId)
		if ref.Board == commonapi.BoardCommander {
			commanders = append(commanders, card)
		}
		if isCommanderCandidate(card) && !candidateSeen[card.OracleId] {
			candidateSeen[card.OracleId] = true
			pending.CommanderCandidates = append(pending.CommanderCandidates, candidateOf(card))
		}
	}

	pending.NeedsCommander = len(commanders) == 0
	identity := colourIdentity(commanders)
	offColour := 0
	if len(commanders) > 0 {
		for _, c := range playable {
			if !isSubset(c.ColorIdentity, identity) {
				offColour++
			}
		}
	}
	gameChangers := []commonapi.CardCandidate{}
	gcSeen := map[string]bool{}
	for _, c := range playable {
		if c.GameChanger && !gcSeen[c.OracleId] {
			gcSeen[c.OracleId] = true
			gameChangers = append(gameChangers, candidateOf(c))
		}
	}
	combos, err := s.countTwoCardCombos(ctx, uniqueStrings(playableIDs))
	if err != nil {
		return derivedImport{}, err
	}

	preview := publicapi.ImportPreview{
		DeckName:      deckName(deck, st),
		Commanders:    candidates(commanders),
		CardCount:     cardCount,
		LineCount:     &lineCount,
		MatchedCount:  matched,
		MaybeCount:    maybe,
		ColorIdentity: identity,
		OffColorCount: offColour,
		GameChangers:  gameChangers,
		TwoCardCombos: combos,
		EdhBracket:    deck.EdhBracket,
	}
	status := statusReady
	if pending.NeedsCommander || len(pending.Unresolved) > 0 {
		status = statusNeedsInput
	}
	return derivedImport{Preview: preview, Pending: pending, Status: status}, nil
}

// unresolvedCard describes one card line that still needs a choice.
func unresolvedCard(i int, ref commonapi.CardRef, res commonapi.ResolvedRef) publicapi.UnresolvedCard {
	status := publicapi.UnresolvedCardStatusNotFound
	if res.Status == commonapi.Ambiguous {
		status = publicapi.UnresolvedCardStatusAmbiguous
	}
	options := []commonapi.CardCandidate{}
	if res.Candidates != nil {
		options = append(options, *res.Candidates...)
	}
	qty := ref.Qty
	return publicapi.UnresolvedCard{Index: i, Name: ref.Name, Qty: &qty, Status: status, Candidates: options}
}

// isCommanderCandidate reports whether a card can be a commander: a legendary creature, or a card that says so.
func isCommanderCandidate(c commonapi.Card) bool {
	if strings.Contains(c.TypeLine, "Legendary Creature") {
		return true
	}
	return c.OracleText != nil && strings.Contains(*c.OracleText, "can be your commander")
}

func candidateOf(c commonapi.Card) commonapi.CardCandidate {
	typeLine := c.TypeLine
	return commonapi.CardCandidate{OracleId: c.OracleId, Name: c.Name, TypeLine: &typeLine, ImageUris: c.ImageUris}
}

// candidates turns card data into the candidate list the contract shows. It is never nil.
func candidates(cards []commonapi.Card) []commonapi.CardCandidate {
	out := []commonapi.CardCandidate{}
	for _, c := range cards {
		out = append(out, candidateOf(c))
	}
	return out
}

// deckName is the name the user gave in an answer, or the deck's own name.
func deckName(deck commonapi.NormalisedDeck, st resolvedState) string {
	if st.Name != nil {
		return *st.Name
	}
	return deck.Name
}

// colourIdentity is the union of the cards' colour identities, in WUBRG order. It is never nil.
func colourIdentity(cards []commonapi.Card) []string {
	present := map[string]bool{}
	for _, c := range cards {
		for _, col := range c.ColorIdentity {
			present[col] = true
		}
	}
	out := []string{}
	for _, col := range wubrg {
		if present[col] {
			out = append(out, col)
		}
	}
	return out
}

// isSubset reports whether every colour in cols is in allowed.
func isSubset(cols, allowed []string) bool {
	ok := map[string]bool{}
	for _, a := range allowed {
		ok[a] = true
	}
	for _, c := range cols {
		if !ok[c] {
			return false
		}
	}
	return true
}

// ---------- the saved deck ----------

// deckCardRows lists the deck's cards as app.deck_cards rows. Cards with no oracle id and dropped cards are left out.
// Lines with the same oracle id and board are merged by adding their qty.
func deckCardRows(deck commonapi.NormalisedDeck, st resolvedState) []cardRow {
	cards := cardIndex(st.Cards)
	dropped := droppedSet(st.Dropped)
	var rows []cardRow
	pos := map[string]int{}
	for i, ref := range deck.Cards {
		if dropped[i] || ref.OracleId == nil {
			continue
		}
		key := *ref.OracleId + "|" + string(ref.Board)
		if j, ok := pos[key]; ok {
			rows[j].Qty += ref.Qty
			continue
		}
		pos[key] = len(rows)
		name := cards[*ref.OracleId].Name
		if name == "" {
			name = ref.Name
		}
		var tags []string
		if ref.SiteTags != nil {
			tags = *ref.SiteTags
		}
		rows = append(rows, cardRow{
			OracleID:   *ref.OracleId,
			Board:      string(ref.Board),
			Qty:        ref.Qty,
			Name:       name,
			ScryfallID: scryfallFor(ref, st.Results[i]),
			SiteTags:   tags,
		})
	}
	return rows
}

// scryfallFor returns the printing id: the one the site gave, or else the one carddb matched.
func scryfallFor(ref commonapi.CardRef, res commonapi.ResolvedRef) *string {
	if ref.ScryfallId != nil && *ref.ScryfallId != "" {
		return ref.ScryfallId
	}
	if res.Status == commonapi.Resolved && res.ScryfallId != nil && res.OracleId != nil &&
		ref.OracleId != nil && *res.OracleId == *ref.OracleId {
		return res.ScryfallId
	}
	return nil
}

// commanderInfo returns the commander oracle ids (in deck order) and their colour identity.
func commanderInfo(deck commonapi.NormalisedDeck, st resolvedState) ([]string, []string) {
	cards := cardIndex(st.Cards)
	dropped := droppedSet(st.Dropped)
	ids := []string{}
	var list []commonapi.Card
	for i, ref := range deck.Cards {
		if dropped[i] || ref.Board != commonapi.BoardCommander || ref.OracleId == nil {
			continue
		}
		ids = append(ids, *ref.OracleId)
		list = append(list, cards[*ref.OracleId])
	}
	return ids, colourIdentity(list)
}

// decklistHash is the sha256 of the commander and main cards as sorted "oracle_id:qty" lines.
// Two decks with the same hash have the same cards and quantities.
func decklistHash(cards []cardRow) string {
	qty := map[string]int{}
	for _, c := range cards {
		if c.Board == string(commonapi.BoardCommander) || c.Board == string(commonapi.BoardMain) {
			qty[c.OracleID] += c.Qty
		}
	}
	lines := make([]string, 0, len(qty))
	for id, q := range qty {
		lines = append(lines, fmt.Sprintf("%s:%d", id, q))
	}
	sort.Strings(lines)
	sum := sha256.Sum256([]byte(strings.Join(lines, "\n")))
	return hex.EncodeToString(sum[:])
}

// saveImportedDeck writes the deck (reusing one with the same source), its version when the cards changed,
// the intent, and the import's done state, all in one transaction. It returns the deck and version ids.
func (s *Server) saveImportedDeck(ctx context.Context, row importRow, deck commonapi.NormalisedDeck, st resolvedState, d derivedImport) (int64, int64, error) {
	tx, err := s.pool.Begin(ctx)
	if err != nil {
		return 0, 0, err
	}
	defer func() { _ = tx.Rollback(ctx) }()

	cards := deckCardRows(deck, st)
	commanders, identity := commanderInfo(deck, st)
	deckID, found := int64(0), false
	if deck.SourceDeckId != nil {
		deckID, found, err = findDeckBySource(ctx, tx, string(deck.Source), *deck.SourceDeckId)
		if err != nil {
			return 0, 0, err
		}
	}
	if !found {
		link := deck.SourceUrl
		deckID, err = insertDeck(ctx, tx, d.Preview.DeckName, string(deck.Source), &link, deck.SourceDeckId)
		if err != nil {
			return 0, 0, err
		}
	}

	versionID, _, err := saveVersionIfChanged(ctx, tx, deckID, cards, commanders, identity)
	if err != nil {
		return 0, 0, err
	}
	if st.Intent != nil {
		if err := upsertIntent(ctx, tx, deckID, *st.Intent); err != nil {
			return 0, 0, err
		}
	}
	row.Normalised, row.State, row.Preview, row.Pending = deck, st, &d.Preview, &d.Pending
	if err := s.saveImport(ctx, tx, row, statusDone, &deckID); err != nil {
		return 0, 0, err
	}
	if err := tx.Commit(ctx); err != nil {
		return 0, 0, err
	}
	return deckID, versionID, nil
}

// saveVersionIfChanged keeps the deck's current version when its decklist hash is unchanged. Otherwise it
// writes a new version and makes it current. It returns the version the deck now uses and whether it is new.
func saveVersionIfChanged(ctx context.Context, db dbtx, deckID int64, cards []cardRow, commanders, identity []string) (int64, bool, error) {
	hash := decklistHash(cards)
	head, has, err := currentVersion(ctx, db, deckID)
	if err != nil {
		return 0, false, err
	}
	if has && head.Hash == hash {
		return head.ID, false, nil
	}
	versionID, err := insertVersion(ctx, db, deckID, hash, cards)
	if err != nil {
		return 0, false, err
	}
	if err := setCurrentVersion(ctx, db, deckID, versionID, commanders, identity); err != nil {
		return 0, false, err
	}
	return versionID, true, nil
}

// importView turns a stored import into the contract's Import.
func importView(r importRow) publicapi.Import {
	source := publicapi.ImportSource(r.Normalised.Source)
	if source == "" {
		source = publicapi.Archidekt
	}
	return publicapi.Import{
		Id:             r.ID,
		Url:            r.URL,
		Source:         &source,
		Status:         publicapi.ImportStatus(r.Status),
		Preview:        r.Preview,
		PendingChoices: r.Pending,
		DeckId:         r.DeckID,
		CreatedAt:      r.CreatedAt,
	}
}

// ---------- operations ----------

// CreateImport fetches a link, matches its cards and stores the import for the user to confirm.
func (s *Server) CreateImport(ctx context.Context, req publicapi.CreateImportRequestObject) (publicapi.CreateImportResponseObject, error) {
	if req.Body == nil || strings.TrimSpace(req.Body.Url) == "" {
		return nil, validationFailed("Paste a deck link.")
	}
	link := strings.TrimSpace(req.Body.Url)
	deck, err := s.fetchDeck(ctx, link)
	if err != nil {
		return nil, err
	}
	results, cards, err := s.matchDeck(ctx, deck)
	if err != nil {
		return nil, err
	}
	applyResolution(&deck, results)
	st := resolvedState{Results: results, Cards: cards, Dropped: []int{}}
	d, err := s.derive(ctx, deck, st)
	if err != nil {
		return nil, err
	}
	row, err := s.insertImport(ctx, s.pool, importRow{
		URL: link, Status: d.Status, Normalised: deck, State: st, Preview: &d.Preview, Pending: &d.Pending,
	})
	if err != nil {
		return nil, err
	}
	return publicapi.CreateImport201JSONResponse(importView(row)), nil
}

// applyResolution copies each resolved oracle id onto its card. Cards that didn't resolve stay without one.
func applyResolution(deck *commonapi.NormalisedDeck, results []commonapi.ResolvedRef) {
	for i := range deck.Cards {
		r := results[i]
		if r.Status == commonapi.Resolved && r.OracleId != nil {
			id := *r.OracleId
			deck.Cards[i].OracleId = &id
		}
	}
}

// GetImport returns one stored import.
func (s *Server) GetImport(ctx context.Context, req publicapi.GetImportRequestObject) (publicapi.GetImportResponseObject, error) {
	row, err := s.loadImport(ctx, s.pool, req.ImportId)
	if err != nil {
		return nil, err
	}
	return publicapi.GetImport200JSONResponse(importView(row)), nil
}

// DeleteImport discards an unfinished import. A finished one is a saved deck's record and is refused.
func (s *Server) DeleteImport(ctx context.Context, req publicapi.DeleteImportRequestObject) (publicapi.DeleteImportResponseObject, error) {
	tag, err := s.pool.Exec(ctx, `DELETE FROM app.imports WHERE id = $1 AND status <> $2`, req.ImportId, statusDone)
	if err != nil {
		return nil, err
	}
	if tag.RowsAffected() == 0 {
		row, err := s.loadImport(ctx, s.pool, req.ImportId)
		if err != nil {
			return nil, err // a 404 when it doesn't exist
		}
		if row.Status == statusDone {
			return nil, &apiError{Status: 409, Code: "already_done", Message: "This import is already saved as a deck. Delete the deck instead."}
		}
	}
	return publicapi.DeleteImport204Response{}, nil
}

// AnswerImport applies the user's choices. It saves the deck when nothing is left open, or else stores the
// import as needs_input with the choices that remain.
func (s *Server) AnswerImport(ctx context.Context, req publicapi.AnswerImportRequestObject) (publicapi.AnswerImportResponseObject, error) {
	row, err := s.loadImport(ctx, s.pool, req.ImportId)
	if err != nil {
		return nil, err
	}
	if row.Status == statusDone {
		return nil, &apiError{Status: 409, Code: "already_done", Message: "This import is already saved."}
	}
	var answers publicapi.ImportAnswers
	if req.Body != nil {
		answers = *req.Body
	}
	deck, st := row.Normalised, row.State
	if err := s.applyAnswers(ctx, &deck, &st, answers); err != nil {
		return nil, err
	}
	d, err := s.derive(ctx, deck, st)
	if err != nil {
		return nil, err
	}
	if d.Status == statusNeedsInput {
		row.Normalised, row.State, row.Preview, row.Pending = deck, st, &d.Preview, &d.Pending
		row.Status = statusNeedsInput
		if err := s.saveImport(ctx, s.pool, row, statusNeedsInput, nil); err != nil {
			return nil, err
		}
		return publicapi.AnswerImport200JSONResponse(importView(row)), nil
	}

	deckID, versionID, err := s.saveImportedDeck(ctx, row, deck, st, d)
	if err != nil {
		return nil, err
	}
	if _, err := s.analyse(ctx, deckID, versionID); err != nil {
		slog.WarnContext(ctx, "analysis after import failed; the deck page will retry", "deck_id", deckID, "err", err)
	}
	s.queueCardPass(ctx, versionID)
	row.Normalised, row.State, row.Preview, row.Pending = deck, st, &d.Preview, &d.Pending
	row.Status = statusDone
	row.DeckID = &deckID
	return publicapi.AnswerImport200JSONResponse(importView(row)), nil
}

// applyAnswers writes the user's picks, commander choice, intent and name into the working deck and state.
// Nothing is saved here; the caller decides what to do with the result.
func (s *Server) applyAnswers(ctx context.Context, deck *commonapi.NormalisedDeck, st *resolvedState, a publicapi.ImportAnswers) error {
	if err := s.ensureCards(ctx, st, answerOracleIDs(a)); err != nil {
		return err
	}
	dropped := droppedSet(st.Dropped)
	if a.Picks != nil {
		for _, p := range *a.Picks {
			if p.Index < 0 || p.Index >= len(deck.Cards) {
				return validationFailed("A pick points at a card that isn't in this deck.")
			}
			if p.OracleId == nil {
				deck.Cards[p.Index].OracleId = nil
				dropped[p.Index] = true
				continue
			}
			id := *p.OracleId
			deck.Cards[p.Index].OracleId = &id
			delete(dropped, p.Index)
		}
	}
	st.Dropped = droppedList(dropped)
	if a.CommanderOracleIds != nil {
		if err := setCommanders(deck, *a.CommanderOracleIds); err != nil {
			return err
		}
	}
	if a.Intent != nil {
		st.Intent = a.Intent
	}
	if a.Name != nil {
		name, err := validName(*a.Name)
		if err != nil {
			return err
		}
		st.Name = &name
	}
	return nil
}

// answerOracleIDs lists every oracle id an answer refers to, so their card data can be fetched.
func answerOracleIDs(a publicapi.ImportAnswers) []string {
	var ids []string
	if a.Picks != nil {
		for _, p := range *a.Picks {
			if p.OracleId != nil {
				ids = append(ids, *p.OracleId)
			}
		}
	}
	if a.CommanderOracleIds != nil {
		ids = append(ids, *a.CommanderOracleIds...)
	}
	return ids
}

// setCommanders moves the named cards to the commander board. Each must be a card of this deck, and the deck
// can have at most two commanders.
func setCommanders(deck *commonapi.NormalisedDeck, ids []string) error {
	if len(ids) > 2 {
		return validationFailed("Pick at most two commanders.")
	}
	for _, id := range ids {
		i := findCard(deck, id)
		if i < 0 {
			return validationFailed("A commander you picked isn't a card in this deck.")
		}
		deck.Cards[i].Board = commonapi.BoardCommander
	}
	count := 0
	for _, c := range deck.Cards {
		if c.Board == commonapi.BoardCommander && c.OracleId != nil {
			count++
		}
	}
	if count > 2 {
		return validationFailed("A deck can have at most two commanders.")
	}
	return nil
}

// findCard returns the index of a commander or main card with this oracle id, or -1.
func findCard(deck *commonapi.NormalisedDeck, oracleID string) int {
	for i, c := range deck.Cards {
		if c.OracleId != nil && *c.OracleId == oracleID &&
			(c.Board == commonapi.BoardCommander || c.Board == commonapi.BoardMain) {
			return i
		}
	}
	return -1
}

// ---------- small helpers ----------

// cardIndex maps oracle id to card data.
func cardIndex(cards []commonapi.Card) map[string]commonapi.Card {
	out := make(map[string]commonapi.Card, len(cards))
	for _, c := range cards {
		out[c.OracleId] = c
	}
	return out
}

// droppedSet turns the list of dropped card indexes into a set.
func droppedSet(dropped []int) map[int]bool {
	out := make(map[int]bool, len(dropped))
	for _, i := range dropped {
		out[i] = true
	}
	return out
}

// droppedList turns the set back into a sorted list. It is never nil.
func droppedList(set map[int]bool) []int {
	out := []int{}
	for i := range set {
		out = append(out, i)
	}
	sort.Ints(out)
	return out
}

// uniqueStrings removes repeats and keeps the first-seen order.
func uniqueStrings(in []string) []string {
	seen := map[string]bool{}
	var out []string
	for _, s := range in {
		if !seen[s] {
			seen[s] = true
			out = append(out, s)
		}
	}
	return out
}
