package api

// The chat on each deck. The hub checks the deck and says which version, target and trial list a question is about.
// llm stores the conversations, keeps the limits and writes the answers in the background.

import (
	"context"
	"encoding/json"
	"net/http"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/llmapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// ListChats returns the deck's conversations and how many messages are left.
func (s *Server) ListChats(ctx context.Context, req publicapi.ListChatsRequestObject) (publicapi.ListChatsResponseObject, error) {
	ctx, cancel, err := s.chatCall(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	defer cancel()
	resp, err := s.llm.ListChatsWithResponse(ctx, req.DeckId)
	if err != nil {
		return nil, serviceDown(llmService, err)
	}
	if resp.JSON200 == nil {
		return nil, chatRefused(resp.StatusCode(), resp.Body)
	}
	return publicapi.ListChats200JSONResponse(*resp.JSON200), nil
}

// GetChat returns one conversation. The page asks for it again while an answer is being written.
func (s *Server) GetChat(ctx context.Context, req publicapi.GetChatRequestObject) (publicapi.GetChatResponseObject, error) {
	ctx, cancel, err := s.chatCall(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	defer cancel()
	resp, err := s.llm.GetChatWithResponse(ctx, req.DeckId, req.ChatId)
	if err != nil {
		return nil, serviceDown(llmService, err)
	}
	if resp.JSON200 == nil {
		return nil, chatRefused(resp.StatusCode(), resp.Body)
	}
	return publicapi.GetChat200JSONResponse(*resp.JSON200), nil
}

// StartChat starts a conversation with its first question.
func (s *Server) StartChat(ctx context.Context, req publicapi.StartChatRequestObject) (publicapi.StartChatResponseObject, error) {
	question, err := s.chatQuestion(ctx, req.DeckId, req.Body)
	if err != nil {
		return nil, err
	}
	resp, err := s.llm.StartChatWithResponse(ctx, req.DeckId, question)
	if err != nil {
		return nil, serviceDown(llmService, err)
	}
	if resp.JSON202 == nil {
		return nil, chatRefused(resp.StatusCode(), resp.Body)
	}
	return publicapi.StartChat202JSONResponse(*resp.JSON202), nil
}

// SendChatMessage asks the next question in a conversation.
func (s *Server) SendChatMessage(ctx context.Context, req publicapi.SendChatMessageRequestObject) (publicapi.SendChatMessageResponseObject, error) {
	question, err := s.chatQuestion(ctx, req.DeckId, req.Body)
	if err != nil {
		return nil, err
	}
	resp, err := s.llm.SendChatMessageWithResponse(ctx, req.DeckId, req.ChatId, question)
	if err != nil {
		return nil, serviceDown(llmService, err)
	}
	if resp.JSON202 == nil {
		return nil, chatRefused(resp.StatusCode(), resp.Body)
	}
	return publicapi.SendChatMessage202JSONResponse(*resp.JSON202), nil
}

// StopChat stops the question in progress.
func (s *Server) StopChat(ctx context.Context, req publicapi.StopChatRequestObject) (publicapi.StopChatResponseObject, error) {
	ctx, cancel, err := s.chatCall(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	defer cancel()
	resp, err := s.llm.StopChatWithResponse(ctx, req.DeckId, req.ChatId)
	if err != nil {
		return nil, serviceDown(llmService, err)
	}
	if resp.JSON200 == nil {
		return nil, chatRefused(resp.StatusCode(), resp.Body)
	}
	return publicapi.StopChat200JSONResponse(*resp.JSON200), nil
}

// DeleteChat deletes a conversation.
func (s *Server) DeleteChat(ctx context.Context, req publicapi.DeleteChatRequestObject) (publicapi.DeleteChatResponseObject, error) {
	ctx, cancel, err := s.chatCall(ctx, req.DeckId)
	if err != nil {
		return nil, err
	}
	defer cancel()
	resp, err := s.llm.DeleteChatWithResponse(ctx, req.DeckId, req.ChatId)
	if err != nil {
		return nil, serviceDown(llmService, err)
	}
	if resp.StatusCode() != http.StatusNoContent {
		return nil, chatRefused(resp.StatusCode(), resp.Body)
	}
	return publicapi.DeleteChat204Response{}, nil
}

// chatCall checks that the deck exists and limits how long the page waits for llm.
func (s *Server) chatCall(ctx context.Context, deckID int64) (context.Context, context.CancelFunc, error) {
	if _, err := s.deckByID(ctx, deckID); err != nil {
		return nil, nil, err
	}
	qctx, cancel := context.WithTimeout(ctx, llmQuickTimeout)
	return qctx, cancel, nil
}

// chatQuestion ties a question to the deck as it is saved now. It also makes sure there is a current analysis,
// because llm answers from that and refuses an outdated one.
func (s *Server) chatQuestion(ctx context.Context, deckID int64, in *publicapi.ChatQuestion) (llmapi.ChatQuestion, error) {
	var out llmapi.ChatQuestion
	row, err := s.deckByID(ctx, deckID)
	if err != nil {
		return out, err
	}
	if in == nil {
		return out, validationFailed("Write a question first.")
	}
	head, has, err := currentVersion(ctx, s.pool, row.ID)
	if err != nil {
		return out, err
	}
	if !has {
		return out, notFound("Deck version")
	}
	intent, err := getIntent(ctx, s.pool, row.ID)
	if err != nil {
		return out, err
	}
	threshold, err := getThreshold(ctx, s.pool)
	if err != nil {
		return out, err
	}
	if _, err := s.analysisForDeck(ctx, row); err != nil {
		return out, err
	}
	ids := func(list *[]string) []string { // never null in the JSON
		if list == nil {
			return []string{}
		}
		return append([]string{}, *list...)
	}
	return llmapi.ChatQuestion{
		DeckName:           row.Name,
		DeckVersionId:      head.ID,
		DecklistHash:       head.Hash,
		ExtraTurnThreshold: threshold,
		Intent:             intent,
		Question:           in.Question,
		TrialAdd:           ids(in.TrialAdd),
		TrialCut:           ids(in.TrialCut),
	}, nil
}

// chatRefused passes on why llm said no: no such conversation, busy, off, or no messages left.
func chatRefused(status int, body []byte) error {
	if status >= http.StatusInternalServerError {
		return serviceDown(llmService, nil)
	}
	var refused commonapi.Error
	if status < http.StatusBadRequest || json.Unmarshal(body, &refused) != nil || refused.Error.Code == "" {
		return unexpectedReply(llmService, status)
	}
	return passThrough(status, refused)
}
