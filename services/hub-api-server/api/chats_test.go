package api

import (
	"fmt"
	"net/http"
	"reflect"
	"strings"
	"testing"
)

// TestChatCalls: every call goes to llm for the deck in the path, and the reply keeps all its parts.
func TestChatCalls(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	chats := fmt.Sprintf("/decks/%d/chats", deckID)
	question := map[string]any{"question": "What to cut?"}

	for _, c := range []struct {
		method, path string
		body         any
		status       int
		contains     []string
	}{
		{http.MethodGet, chats, nil, http.StatusOK, []string{`"left":29`, `"in_progress":false`}},
		{http.MethodPost, chats, question, http.StatusAccepted, []string{`"answer":"Cut Card."`}},
		{http.MethodGet, chats + "/7", nil, http.StatusOK,
			[]string{`"names":["Card"]`, `"reason":"It does little."`, `"matches_answer":true`, `"removed":[{`, `"No tutors"`}},
		{http.MethodPost, chats + "/7/messages", question, http.StatusAccepted, []string{`"id":7`}},
		{http.MethodPost, chats + "/7/stop", nil, http.StatusOK, []string{`"id":7`}},
		{http.MethodDelete, chats + "/7", nil, http.StatusNoContent, nil},
	} {
		h.llm.chatCalls = nil
		status, body := h.call(c.method, "/api/v1"+c.path, c.body)
		if status != c.status {
			t.Errorf("%s %s = %d %s, want %d", c.method, c.path, status, body, c.status)
		}
		for _, part := range c.contains {
			if !strings.Contains(string(body), part) {
				t.Errorf("%s %s: %s is missing from %s", c.method, c.path, part, body)
			}
		}
		if len(h.llm.chatCalls) != 1 || h.llm.chatCalls[0].call != c.method+" "+c.path {
			t.Errorf("%s %s reached llm as %+v", c.method, c.path, h.llm.chatCalls)
		}
	}
}

// TestChatQuestionScope: the hub, not the page, says which version and target a question is about.
func TestChatQuestionScope(t *testing.T) {
	h := newHarness(t)
	deckID := importAndSave(t, h)
	deck := fmt.Sprintf("/api/v1/decks/%d", deckID)
	if status, body := h.call(http.MethodPut, deck+"/intent", map[string]any{"target_bracket": 3}); status != http.StatusOK {
		t.Fatalf("intent = %d %s", status, body)
	}
	for _, path := range []string{"/chats", "/chats/7/messages"} {
		h.llm.chatCalls = nil
		h.call(http.MethodPost, deck+path, map[string]any{"question": "Why?", "trial_add": []string{"x"}})
		if len(h.llm.chatCalls) != 1 {
			t.Fatalf("%s: calls = %d, want 1", path, len(h.llm.chatCalls))
		}
		q := h.llm.chatCalls[0].body
		version := h.scalar(`SELECT max(id) FROM app.deck_versions WHERE deck_id = $1`, deckID)
		if q.Question != "Why?" || q.DeckVersionId != version || q.DecklistHash != h.currentHash(deckID) || q.DeckName == "" ||
			q.ExtraTurnThreshold != 2 || q.Intent.TargetBracket == nil || *q.Intent.TargetBracket != 3 {
			t.Errorf("%s: question = %+v", path, q)
		}
		if !reflect.DeepEqual(q.TrialAdd, []string{"x"}) || q.TrialCut == nil || len(q.TrialCut) != 0 {
			t.Errorf("%s: trial list = %v and %v", path, q.TrialAdd, q.TrialCut)
		}
	}
}

// TestChatRefusals: llm's reasons reach the page as they are, and an unknown deck never reaches llm.
func TestChatRefusals(t *testing.T) {
	h := newHarness(t)
	chats := fmt.Sprintf("/api/v1/decks/%d/chats", importAndSave(t, h))
	question := map[string]any{"question": "Why?"}
	for _, r := range []stubRefusal{
		{http.StatusConflict, "chat_busy", "Busy."}, {http.StatusConflict, "chat_off", "Off."},
		{http.StatusTooManyRequests, "chat_limit", "Used up."}, {http.StatusUnprocessableEntity, "validation_failed", "Too long."},
		{http.StatusNotFound, "not_found", "Conversation not found."},
	} {
		h.llm.chatRefusal = &r
		status, body := h.call(http.MethodPost, chats+"/7/messages", question)
		if status != r.status || !strings.Contains(string(body), r.code) || !strings.Contains(string(body), r.message) {
			t.Errorf("%s became %d %s", r.code, status, body)
		}
	}
	for _, method := range []string{http.MethodGet, http.MethodDelete} {
		if status, _ := h.call(method, chats+"/8", nil); status != http.StatusNotFound {
			t.Errorf("%s an unknown conversation = %d, want 404", method, status)
		}
	}
	h.llm.chatRefusal, h.llm.chatCalls = nil, nil
	for method, path := range map[string]string{http.MethodGet: "", http.MethodPost: "", http.MethodDelete: "/7"} {
		var body any
		if method == http.MethodPost {
			body = question
		}
		if status, _ := h.call(method, "/api/v1/decks/9999/chats"+path, body); status != http.StatusNotFound {
			t.Errorf("%s for an unknown deck = %d, want 404", method, status)
		}
	}
	if len(h.llm.chatCalls) != 0 {
		t.Errorf("an unknown deck reached llm: %+v", h.llm.chatCalls)
	}
	h.llm.srv.Close()
	if status, body := h.call(http.MethodGet, chats, nil); status != http.StatusServiceUnavailable || !strings.Contains(string(body), `"service":"llm"`) {
		t.Errorf("llm down = %d %s, want 503", status, body)
	}
}
