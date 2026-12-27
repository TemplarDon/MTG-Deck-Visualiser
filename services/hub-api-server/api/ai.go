package api

// AI: the api's side of the llm service. After a new deck version the card pass is queued; when llm says the
// card pass is ready, the version is analysed again and its summary review is queued. The review endpoints and
// the deck's AI status read llm's answers. llm does the work; these functions only queue it and pass answers on.

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"time"

	"github.com/jackc/pgx/v5"

	"mtgviz/libs/go-contracts/analysisapi"
	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/llmapi"
	"mtgviz/libs/go-contracts/publicapi"
)

const (
	llmService   = "llm"
	levelSummary = "summary"
	levelDeep    = "deep"
	// llmQuickTimeout bounds the calls that the deck and status pages make on every visit.
	llmQuickTimeout = 5 * time.Second
)

// ---------- queueing ----------

// mainAndCommanderIDs lists the distinct oracle ids of the commander and main cards. It is never nil.
func mainAndCommanderIDs(cards []analysisapi.DeckCardInput) []string {
	ids := []string{}
	seen := map[string]bool{}
	for _, c := range cards {
		if (c.Board == commonapi.BoardCommander || c.Board == commonapi.BoardMain) && !seen[c.OracleId] {
			seen[c.OracleId] = true
			ids = append(ids, c.OracleId)
		}
	}
	return ids
}

// queueCardPass asks llm to check the commander and main cards of a new version. It runs after the version is
// saved, and a failure is only logged: the import or reimport has already succeeded.
func (s *Server) queueCardPass(ctx context.Context, versionID int64) {
	cards, err := versionCards(ctx, s.pool, versionID)
	if err != nil {
		slog.WarnContext(ctx, "card pass not queued: cards unreadable", "version_id", versionID, "err", err)
		return
	}
	qctx, cancel := context.WithTimeout(ctx, llmQuickTimeout)
	defer cancel()
	resp, err := s.llm.QueueCardPassWithResponse(qctx, llmapi.QueueCardPassJSONRequestBody{
		DeckVersionId: versionID,
		OracleIds:     mainAndCommanderIDs(cards),
	})
	if err != nil {
		slog.WarnContext(ctx, "card pass not queued: llm unavailable", "version_id", versionID, "err", err)
		return
	}
	if resp.StatusCode() != http.StatusAccepted {
		slog.WarnContext(ctx, "card pass not queued: llm refused", "version_id", versionID, "status", resp.StatusCode())
	}
}

// queueForcedCardPass asks llm to check the given cards again, even when stored answers exist; the new answers
// replace the old ones. It answers with llm's card pass status. llm down is a 503 for the user.
func (s *Server) queueForcedCardPass(ctx context.Context, versionID int64, oracleIDs []string) (commonapi.AIStatus, error) {
	qctx, cancel := context.WithTimeout(ctx, llmQuickTimeout)
	defer cancel()
	force := true
	resp, err := s.llm.QueueCardPassWithResponse(qctx, llmapi.QueueCardPassJSONRequestBody{
		DeckVersionId: versionID,
		OracleIds:     oracleIDs,
		Force:         &force,
	})
	if err != nil || resp.StatusCode() >= 500 {
		return commonapi.AIStatus{}, serviceDown(llmService, err)
	}
	if resp.JSON202 == nil {
		return commonapi.AIStatus{}, unexpectedReply(llmService, resp.StatusCode())
	}
	return *resp.JSON202, nil
}

// purgeDeckData asks analysis and llm to delete what they stored for a deleted deck's versions. The deck is
// already gone, so a failure is only logged: the leftovers are unreachable and cost only space.
func (s *Server) purgeDeckData(ctx context.Context, deckID int64, gone deletedVersions) {
	if len(gone.versionIDs) == 0 {
		return
	}
	qctx, cancel := context.WithTimeout(ctx, llmQuickTimeout)
	defer cancel()
	if resp, err := s.analysis.PurgeAnalysesWithResponse(qctx, analysisapi.PurgeAnalysesJSONRequestBody{DeckVersionIds: gone.versionIDs}); err != nil {
		slog.WarnContext(ctx, "analyses of a deleted deck not cleared: analysis unavailable", "deck_id", deckID, "err", err)
	} else if resp.StatusCode() != http.StatusOK {
		slog.WarnContext(ctx, "analyses of a deleted deck not cleared: analysis refused", "deck_id", deckID, "status", resp.StatusCode())
	}
	hashes := gone.unusedHashes
	if hashes == nil {
		hashes = []string{}
	}
	decks := []int64{deckID} // conversations belong to the deck, not to a version
	if resp, err := s.llm.PurgeDeckDataWithResponse(qctx, llmapi.PurgeDeckDataJSONRequestBody{DeckVersionIds: gone.versionIDs, DecklistHashes: hashes, DeckIds: &decks}); err != nil {
		slog.WarnContext(ctx, "AI data of a deleted deck not cleared: llm unavailable", "deck_id", deckID, "err", err)
	} else if resp.StatusCode() != http.StatusOK {
		slog.WarnContext(ctx, "AI data of a deleted deck not cleared: llm refused", "deck_id", deckID, "status", resp.StatusCode())
	}
}

// sendReview asks llm for a review of one version and returns its answer: queued, ready, failed, or the stored
// review when one already exists. llm down is a 503 for the user.
func (s *Server) sendReview(ctx context.Context, deckName string, versionID int64, hash, level string, a commonapi.DeckAnalysis) (commonapi.DeckReview, error) {
	resp, err := s.llm.QueueReviewWithResponse(ctx, llmapi.QueueReviewJSONRequestBody{
		Analysis:      a,
		DeckName:      deckName,
		DeckVersionId: versionID,
		DecklistHash:  hash,
		Level:         llmapi.QueueReviewJSONBodyLevel(level),
	})
	if err != nil || resp.StatusCode() >= 500 {
		return commonapi.DeckReview{}, serviceDown(llmService, err)
	}
	if resp.JSON202 == nil {
		return commonapi.DeckReview{}, unexpectedReply(llmService, resp.StatusCode())
	}
	return *resp.JSON202, nil
}

// llmReview reads the stored review for a decklist hash and level. It returns nil when llm has none (404).
func (s *Server) llmReview(ctx context.Context, hash, level string) (*commonapi.DeckReview, error) {
	resp, err := s.llm.GetReviewWithResponse(ctx, hash, &llmapi.GetReviewParams{Level: llmapi.GetReviewParamsLevel(level)})
	if err != nil || resp.StatusCode() >= 500 {
		return nil, serviceDown(llmService, err)
	}
	if resp.JSON200 != nil {
		return resp.JSON200, nil
	}
	if resp.StatusCode() == http.StatusNotFound {
		return nil, nil
	}
	return nil, unexpectedReply(llmService, resp.StatusCode())
}

// aiStatus is the card pass status of one version, from llm. When llm is down it is failed, not an error,
// so the deck page still loads.
func (s *Server) aiStatus(ctx context.Context, versionID int64) *commonapi.AIStatus {
	if versionID == 0 {
		return nil
	}
	qctx, cancel := context.WithTimeout(ctx, llmQuickTimeout)
	defer cancel()
	resp, err := s.llm.GetStatusWithResponse(qctx, versionID)
	if err != nil || resp.StatusCode() >= 500 {
		serviceDown(llmService, err) // logs the outage
		return failedAIStatus("The AI service isn't responding.")
	}
	if resp.JSON200 == nil {
		return failedAIStatus("The AI service sent an answer the app can't read.")
	}
	return resp.JSON200
}

// failedAIStatus is the status shown when llm can't tell us the state.
func failedAIStatus(message string) *commonapi.AIStatus {
	return &commonapi.AIStatus{State: commonapi.AIStatusStateFailed, CardsTotal: 0, CardsDone: 0, Message: &message}
}

// validReviewLevel reports whether a review level is one the contract allows.
func validReviewLevel(level string) error {
	if level != levelSummary && level != levelDeep {
		return validationFailed("A review is summary or deep.")
	}
	return nil
}

// ---------- operations ----------

// AiReady is called by llm when a card pass finishes. It analyses the version again and, when it is still the
// deck's current version, queues the summary review for it.
func (s *Server) AiReady(ctx context.Context, req publicapi.AiReadyRequestObject) (publicapi.AiReadyResponseObject, error) {
	if req.Body == nil {
		return nil, validationFailed("Send the deck version id.")
	}
	versionID := req.Body.DeckVersionId
	var (
		deckID  int64
		hash    string
		current bool
	)
	err := s.pool.QueryRow(ctx, `
		SELECT v.deck_id, v.decklist_hash, d.current_version_id = v.id
		FROM app.deck_versions v JOIN app.decks d ON d.id = v.deck_id
		WHERE v.id = $1`, versionID).Scan(&deckID, &hash, &current)
	if err != nil {
		if errors.Is(err, pgx.ErrNoRows) {
			return nil, notFound("Deck version")
		}
		return nil, err
	}
	row, err := s.deckByID(ctx, deckID)
	if err != nil {
		return nil, err
	}
	a, err := s.analyse(ctx, deckID, versionID)
	if err != nil {
		return nil, err
	}
	if !current {
		return publicapi.AiReady204Response{}, nil
	}
	if _, err := s.sendReview(ctx, row.Name, versionID, hash, levelSummary, a); err != nil {
		return nil, err
	}
	return publicapi.AiReady204Response{}, nil
}

// GetDeckNotes returns the AI's note on each card of the deck's current version. llm queues the ones that are
// missing. While the card check is still running there is nothing to write them from, so llm isn't asked.
func (s *Server) GetDeckNotes(ctx context.Context, req publicapi.GetDeckNotesRequestObject) (publicapi.GetDeckNotesResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	head, has, err := currentVersion(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	if !has {
		return nil, notFound("Deck version")
	}
	if st := s.aiStatus(ctx, head.ID); st != nil &&
		(st.State == commonapi.AIStatusStateQueued || st.State == commonapi.AIStatusStateRunning) {
		msg := "Waiting for the AI card check to finish."
		return publicapi.GetDeckNotes200JSONResponse{Status: commonapi.DeckNotesStatusQueued, Message: &msg, Notes: emptyNotes()}, nil
	}
	a, err := s.analysisForDeck(ctx, row)
	if err != nil {
		return nil, err
	}
	resp, err := s.llm.QueueDeckNotesWithResponse(ctx, llmapi.QueueDeckNotesJSONRequestBody{
		Analysis:      a,
		DeckName:      row.Name,
		DeckVersionId: head.ID,
		DecklistHash:  head.Hash,
	})
	if err != nil || resp.StatusCode() >= 500 {
		return nil, serviceDown(llmService, err)
	}
	if resp.JSON202 == nil {
		return nil, unexpectedReply(llmService, resp.StatusCode())
	}
	return publicapi.GetDeckNotes200JSONResponse(*resp.JSON202), nil
}

// GetReview returns the AI review of the deck's current version. A summary that llm has never seen is queued now.
// A deep review that was never requested is off.
func (s *Server) GetReview(ctx context.Context, req publicapi.GetReviewRequestObject) (publicapi.GetReviewResponseObject, error) {
	level := levelSummary
	if req.Params.Level != nil {
		level = string(*req.Params.Level)
	}
	if err := validReviewLevel(level); err != nil {
		return nil, err
	}
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	head, has, err := currentVersion(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	if !has {
		return nil, notFound("Deck version")
	}
	review, err := s.llmReview(ctx, head.Hash, level)
	if err != nil {
		return nil, err
	}
	if review != nil {
		return publicapi.GetReview200JSONResponse(*review), nil
	}
	if level == levelDeep {
		msg := "Not requested yet."
		return publicapi.GetReview200JSONResponse{Level: commonapi.Deep, Status: commonapi.DeckReviewStatusOff, Message: &msg}, nil
	}
	// The summary explains the analysis including the AI's tags, so it waits for the card check to finish.
	if st := s.aiStatus(ctx, head.ID); st != nil &&
		(st.State == commonapi.AIStatusStateQueued || st.State == commonapi.AIStatusStateRunning) {
		msg := "Waiting for the AI card check to finish."
		return publicapi.GetReview200JSONResponse{Level: commonapi.Summary, Status: commonapi.DeckReviewStatusQueued, Message: &msg}, nil
	}
	a, err := s.analysisForDeck(ctx, row)
	if err != nil {
		return nil, err
	}
	queued, err := s.sendReview(ctx, row.Name, head.ID, head.Hash, level, a)
	if err != nil {
		return nil, err
	}
	return publicapi.GetReview200JSONResponse(queued), nil
}

// RequestReview asks for a review now, for example the deep review button. It answers with llm's queued or cached review.
func (s *Server) RequestReview(ctx context.Context, req publicapi.RequestReviewRequestObject) (publicapi.RequestReviewResponseObject, error) {
	if req.Body == nil {
		return nil, validationFailed("Say which review to ask for.")
	}
	level := string(req.Body.Level)
	if err := validReviewLevel(level); err != nil {
		return nil, err
	}
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	head, has, err := currentVersion(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	if !has {
		return nil, notFound("Deck version")
	}
	a, err := s.analysisForDeck(ctx, row)
	if err != nil {
		return nil, err
	}
	review, err := s.sendReview(ctx, row.Name, head.ID, head.Hash, level, a)
	if err != nil {
		return nil, err
	}
	return publicapi.RequestReview202JSONResponse(review), nil
}

// RecheckCardAI asks the AI to check one card of the deck's current version again. 404 when the deck has no
// current version or the card is not in it.
func (s *Server) RecheckCardAI(ctx context.Context, req publicapi.RecheckCardAIRequestObject) (publicapi.RecheckCardAIResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	head, has, err := currentVersion(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	if !has {
		return nil, notFound("Deck version")
	}
	cards, err := versionCards(ctx, s.pool, head.ID)
	if err != nil {
		return nil, err
	}
	inDeck := false
	for _, c := range cards {
		if c.OracleId == req.OracleId {
			inDeck = true
			break
		}
	}
	if !inDeck {
		return nil, notFound("Card")
	}
	st, err := s.queueForcedCardPass(ctx, head.ID, []string{req.OracleId})
	if err != nil {
		return nil, err
	}
	return publicapi.RecheckCardAI202JSONResponse(st), nil
}

// RecheckDeckAI asks the AI to check every commander and main card of the deck's current version again.
func (s *Server) RecheckDeckAI(ctx context.Context, req publicapi.RecheckDeckAIRequestObject) (publicapi.RecheckDeckAIResponseObject, error) {
	row, err := s.deckByID(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	head, has, err := currentVersion(ctx, s.pool, row.ID)
	if err != nil {
		return nil, err
	}
	if !has {
		return nil, notFound("Deck version")
	}
	cards, err := versionCards(ctx, s.pool, head.ID)
	if err != nil {
		return nil, err
	}
	st, err := s.queueForcedCardPass(ctx, head.ID, mainAndCommanderIDs(cards))
	if err != nil {
		return nil, err
	}
	return publicapi.RecheckDeckAI202JSONResponse(st), nil
}

// emptyNotes is a notes list with nothing in it, so the JSON shows [] and not null.
func emptyNotes() []struct {
	Model    *string `json:"model,omitempty"`
	Note     string  `json:"note"`
	OracleId string  `json:"oracle_id"`
} {
	return []struct {
		Model    *string `json:"model,omitempty"`
		Note     string  `json:"note"`
		OracleId string  `json:"oracle_id"`
	}{}
}
