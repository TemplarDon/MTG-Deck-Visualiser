package api

// Shared test setup: httptest stubs for the four services, an Archidekt-like fixture deck, the real
// app schema on TEST_DATABASE_URL, and a check that every reply matches contracts/hub-api-server.yaml.

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"slices"
	"strconv"
	"sync"
	"testing"
	"time"

	"github.com/getkin/kin-openapi/openapi3"
	"github.com/getkin/kin-openapi/openapi3filter"
	"github.com/getkin/kin-openapi/routers"
	"github.com/getkin/kin-openapi/routers/legacy"
	"github.com/jackc/pgx/v5/pgxpool"

	"mtgviz/libs/go-contracts/analysisapi"
	"mtgviz/libs/go-contracts/carddbapi"
	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/importerapi"
	"mtgviz/libs/go-contracts/ingestapi"
	"mtgviz/libs/go-contracts/llmapi"
	"mtgviz/libs/go-contracts/publicapi"
	"mtgviz/libs/go-platform"
)

const archidektURL = "https://archidekt.com/decks/123456/test-deck"

// ---------- contract check ----------

var (
	specOnce   sync.Once
	specRouter routers.Router
	specErr    error
)

// contractRouter loads contracts/hub-api-server.yaml once and routes requests with it.
func contractRouter(t *testing.T) routers.Router {
	t.Helper()
	specOnce.Do(func() {
		loader := openapi3.NewLoader()
		loader.IsExternalRefsAllowed = true
		doc, err := loader.LoadFromFile("../../../contracts/hub-api-server.yaml")
		if err != nil {
			specErr = err
			return
		}
		specRouter, specErr = legacy.NewRouter(doc)
	})
	if specErr != nil {
		t.Fatalf("load contracts/hub-api-server.yaml: %v", specErr)
	}
	return specRouter
}

// validateReply fails the test when a reply doesn't match the operation's responses in contracts/hub-api-server.yaml.
// The contract's server is the relative /api/v1, so routing uses a copy of the request with only its path.
func validateReply(t *testing.T, req *http.Request, status int, header http.Header, body []byte) {
	t.Helper()
	probe := req.Clone(req.Context())
	probe.URL = &url.URL{Path: req.URL.Path}
	route, params, err := contractRouter(t).FindRoute(probe)
	if err != nil {
		t.Fatalf("%s %s has no route in contracts/hub-api-server.yaml: %v", req.Method, req.URL.Path, err)
	}
	in := &openapi3filter.ResponseValidationInput{
		RequestValidationInput: &openapi3filter.RequestValidationInput{Request: probe, PathParams: params, Route: route},
		Status:                 status,
		Header:                 header,
		Body:                   io.NopCloser(bytes.NewReader(body)),
	}
	if err := openapi3filter.ValidateResponse(req.Context(), in); err != nil {
		t.Fatalf("%s %s answered %d, which breaks contracts/hub-api-server.yaml: %v\nbody: %s",
			req.Method, req.URL.Path, status, err, body)
	}
}

// ---------- stub services ----------

// writeStubError writes the error body the services use.
func writeStubError(w http.ResponseWriter, status int, code, message string) {
	platform.WriteJSON(w, status, map[string]platform.ErrorBody{"error": {Code: code, Message: message}})
}

// importerStub stands in for the importer. Every link gets the same deck, unless failWith is set.
type importerStub struct {
	srv           *httptest.Server
	deck          commonapi.NormalisedDeck
	failWith      *commonapi.Error // when set, /fetch answers 422 with this body
	parseFailWith *commonapi.Error // when set, /parse answers 422 with this body
}

func newImporterStub(t *testing.T) *importerStub {
	st := &importerStub{}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /fetch", func(w http.ResponseWriter, r *http.Request) {
		if st.failWith != nil {
			platform.WriteJSON(w, http.StatusUnprocessableEntity, st.failWith)
			return
		}
		platform.WriteJSON(w, http.StatusOK, st.deck)
	})
	mux.HandleFunc("POST /parse", func(w http.ResponseWriter, r *http.Request) {
		if st.parseFailWith != nil {
			platform.WriteJSON(w, http.StatusUnprocessableEntity, st.parseFailWith)
			return
		}
		// A pasted list has no link and no site id; the same cards come back, with source "text".
		deck := st.deck
		deck.Source = "text"
		deck.SourceUrl = ""
		deck.SourceDeckId = nil
		platform.WriteJSON(w, http.StatusOK, deck)
	})
	mux.HandleFunc("GET /sources", func(w http.ResponseWriter, r *http.Request) {
		platform.WriteJSON(w, http.StatusOK, map[string]any{"sources": []importerapi.Source{
			{Id: "archidekt", Name: "Archidekt", Status: importerapi.SourceStatus("supported"), Hosts: []string{"archidekt.com"}},
			{Id: "edhrec", Name: "EDHREC", Status: importerapi.SourceStatus("coming_later"), Hosts: []string{"edhrec.com"}},
			{Id: "moxfield", Name: "Moxfield", Status: importerapi.SourceStatus("coming_later"), Hosts: []string{"moxfield.com"}},
		}})
	})
	mux.HandleFunc("GET /health", platform.HealthHandler)
	st.srv = httptest.NewServer(mux)
	t.Cleanup(st.srv.Close)
	return st
}

// carddbStub resolves names from a fixed catalogue. Names listed in ambiguous match several cards.
type carddbStub struct {
	srv         *httptest.Server
	cards       map[string]commonapi.Card
	names       map[string]string   // exact card name -> oracle id
	ambiguous   map[string][]string // card name -> candidate oracle ids
	combos      []commonapi.Combo
	dataVersion string
}

func newCarddbStub(t *testing.T) *carddbStub {
	cards, combos := fixtureCatalogue()
	st := &carddbStub{
		cards:       map[string]commonapi.Card{},
		names:       map[string]string{},
		ambiguous:   map[string][]string{},
		combos:      combos,
		dataVersion: "data-1",
	}
	for _, c := range cards {
		st.cards[c.OracleId] = c
		st.names[c.Name] = c.OracleId
	}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /resolve", func(w http.ResponseWriter, r *http.Request) {
		var body carddbapi.ResolveRefsJSONBody
		_ = json.NewDecoder(r.Body).Decode(&body)
		results := []commonapi.ResolvedRef{}
		for i, ref := range body.Refs {
			results = append(results, st.resolveOne(i, ref.Name))
		}
		platform.WriteJSON(w, http.StatusOK, map[string]any{"results": results})
	})
	mux.HandleFunc("POST /cards/batch", func(w http.ResponseWriter, r *http.Request) {
		var body carddbapi.GetCardsBatchJSONBody
		_ = json.NewDecoder(r.Body).Decode(&body)
		found := []commonapi.Card{}
		missing := []string{}
		for _, id := range body.OracleIds {
			if c, ok := st.cards[id]; ok {
				found = append(found, c)
			} else {
				missing = append(missing, id)
			}
		}
		platform.WriteJSON(w, http.StatusOK, map[string]any{"cards": found, "missing": missing})
	})
	mux.HandleFunc("GET /cards/{id}", func(w http.ResponseWriter, r *http.Request) {
		c, ok := st.cards[r.PathValue("id")]
		if !ok {
			writeStubError(w, http.StatusNotFound, "not_found", "Card not found.")
			return
		}
		platform.WriteJSON(w, http.StatusOK, c)
	})
	mux.HandleFunc("POST /combos/match", func(w http.ResponseWriter, r *http.Request) {
		var body carddbapi.MatchCombosJSONBody
		_ = json.NewDecoder(r.Body).Decode(&body)
		have := map[string]bool{}
		for _, id := range body.OracleIds {
			have[id] = true
		}
		matched := []commonapi.Combo{}
		for _, c := range st.combos {
			all := true
			for _, id := range c.OracleIds {
				all = all && have[id]
			}
			if all {
				matched = append(matched, c)
			}
		}
		platform.WriteJSON(w, http.StatusOK, map[string]any{"combos": matched})
	})
	mux.HandleFunc("GET /meta/versions", func(w http.ResponseWriter, r *http.Request) {
		platform.WriteJSON(w, http.StatusOK, map[string]any{
			"data_version": st.dataVersion,
			"sources": []commonapi.DataVersion{{
				Source: "scryfall", LoadedAt: fixedTime(), Records: intPtr(len(st.cards)),
			}},
		})
	})
	mux.HandleFunc("GET /health", platform.HealthHandler)
	st.srv = httptest.NewServer(mux)
	t.Cleanup(st.srv.Close)
	return st
}

// resolveOne matches one card name the way carddb does: ambiguous names give candidates, known names match, others are not found.
func (st *carddbStub) resolveOne(index int, name string) commonapi.ResolvedRef {
	if ids, ok := st.ambiguous[name]; ok {
		cands := []commonapi.CardCandidate{}
		for _, id := range ids {
			c := st.cards[id]
			cands = append(cands, commonapi.CardCandidate{OracleId: id, Name: c.Name})
		}
		return commonapi.ResolvedRef{Index: index, Status: commonapi.ResolvedRefStatusAmbiguous, Candidates: &cands}
	}
	if id, ok := st.names[name]; ok {
		matched := commonapi.ResolvedRefMatchedBy("exact_name")
		oracle, full := id, st.cards[id].Name
		return commonapi.ResolvedRef{Index: index, Status: commonapi.ResolvedRefStatusResolved, MatchedBy: &matched, OracleId: &oracle, Name: &full}
	}
	cands := []commonapi.CardCandidate{}
	return commonapi.ResolvedRef{Index: index, Status: commonapi.ResolvedRefStatusNotFound, Candidates: &cands}
}

// analysisStub stands in for the analysis service. It keeps the last analyse request and which versions it analysed.
type analysisStub struct {
	srv         *httptest.Server
	mu          sync.Mutex
	analysed    map[int64]bool
	lastAnalyse analysisapi.AnalyseRequest
	analyses    int
	purged      [][]int64 // version ids of each purge request
	dataVersion string
	estimate    int
	power       float64
	lastTarget  string // target_bracket of the last suggestions request
	lastTrial   string // the trial cards of the last balance request
	lastWhatIf  commonapi.WhatIfRequest
	override    map[string]any // keys replace the fake analysis's keys (the insight tests set cards, edges, bracket)
}

// reply is the analysis for one version: the fake analysis with any override keys replaced. Callers hold st.mu.
func (st *analysisStub) reply(versionID int64) map[string]any {
	out := fakeAnalysis(versionID, st.dataVersion, st.estimate, st.power)
	for k, v := range st.override {
		out[k] = v
	}
	return out
}

func newAnalysisStub(t *testing.T) *analysisStub {
	st := &analysisStub{analysed: map[int64]bool{}, dataVersion: "data-1", estimate: 3, power: 6.5}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /purge", func(w http.ResponseWriter, r *http.Request) {
		var body analysisapi.PurgeAnalysesJSONBody
		_ = json.NewDecoder(r.Body).Decode(&body)
		st.mu.Lock()
		st.purged = append(st.purged, body.DeckVersionIds)
		st.mu.Unlock()
		platform.WriteJSON(w, http.StatusOK, map[string]any{"deleted": len(body.DeckVersionIds)})
	})
	mux.HandleFunc("POST /analyse", func(w http.ResponseWriter, r *http.Request) {
		var body analysisapi.AnalyseRequest
		_ = json.NewDecoder(r.Body).Decode(&body)
		st.mu.Lock()
		st.lastAnalyse = body
		st.analyses++
		st.analysed[body.DeckVersionId] = true
		reply := st.reply(body.DeckVersionId)
		st.mu.Unlock()
		platform.WriteJSON(w, http.StatusOK, reply)
	})
	mux.HandleFunc("GET /analysis/{id}", func(w http.ResponseWriter, r *http.Request) {
		id, _ := strconv.ParseInt(r.PathValue("id"), 10, 64)
		st.mu.Lock()
		ok := st.analysed[id]
		reply := st.reply(id)
		st.mu.Unlock()
		if !ok {
			writeStubError(w, http.StatusNotFound, "not_found", "Not analysed yet.")
			return
		}
		platform.WriteJSON(w, http.StatusOK, reply)
	})
	mux.HandleFunc("GET /analysis/{id}/focus", func(w http.ResponseWriter, r *http.Request) {
		id, _ := strconv.ParseInt(r.PathValue("id"), 10, 64)
		st.mu.Lock()
		ok := st.analysed[id]
		st.mu.Unlock()
		oracle := r.URL.Query().Get("oracle_id")
		if !ok {
			writeStubError(w, http.StatusNotFound, "not_found", "Version not analysed.")
			return
		}
		platform.WriteJSON(w, http.StatusOK, map[string]any{
			"center": oracle, "rank": 1,
			"nodes": []commonapi.FocusNode{{OracleId: oracle, Name: "Focus card", Depth: 0, Score: 10}},
			"edges": []commonapi.SynergyEdge{}, "groups": []commonapi.FocusGroup{},
		})
	})
	mux.HandleFunc("GET /analysis/{id}/suggestions/engine", func(w http.ResponseWriter, r *http.Request) {
		id, _ := strconv.ParseInt(r.PathValue("id"), 10, 64)
		st.mu.Lock()
		ok := st.analysed[id]
		st.lastTarget = r.URL.Query().Get("target_bracket")
		st.mu.Unlock()
		if !ok {
			writeStubError(w, http.StatusNotFound, "not_found", "Version not analysed.")
			return
		}
		platform.WriteJSON(w, http.StatusOK, commonapi.EngineSuggestions{
			DeckVersionId: id, MainThemes: []commonapi.DeckTheme{}, Gaps: []commonapi.EngineGap{},
			Categories: []commonapi.SuggestionCategory{},
			Cuts:       []commonapi.CutCard{{OracleId: "main-001", Name: "Card", Themes: []string{}, Reason: "Why."}},
		})
	})
	balance := func(reply func(id int64) any) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			id, _ := strconv.ParseInt(r.PathValue("id"), 10, 64)
			st.mu.Lock()
			ok := st.analysed[id]
			st.lastTarget, st.lastTrial = r.URL.Query().Get("target_bracket"), r.URL.Query().Get("trial")
			st.mu.Unlock()
			if !ok {
				writeStubError(w, http.StatusNotFound, "not_found", "Version not analysed.")
				return
			}
			platform.WriteJSON(w, http.StatusOK, reply(id))
		}
	}
	mux.HandleFunc("GET /analysis/{id}/balance", balance(func(id int64) any {
		return commonapi.DeckBalance{DeckVersionId: id, NotCompared: []string{}, Rows: []commonapi.BalanceRow{
			{Keyword: "theft", Title: "Theft", Theme: "Theft", EnablerIds: []string{"main-001"}, PayoffIds: []string{}}}}
	}))
	mux.HandleFunc("GET /analysis/{id}/balance/cards", balance(func(id int64) any {
		return commonapi.BalanceCards{DeckVersionId: id, Rows: []commonapi.BalanceCardsRow{}, Cards: []commonapi.BalanceCard{},
			CutIds: []string{"main-001"}}
	}))
	mux.HandleFunc("POST /analysis/{id}/what-if", func(w http.ResponseWriter, r *http.Request) {
		var body commonapi.WhatIfRequest
		_ = json.NewDecoder(r.Body).Decode(&body)
		st.mu.Lock()
		st.lastWhatIf = body
		st.mu.Unlock()
		if slices.Contains(body.Cut, "missing") {
			writeStubError(w, http.StatusUnprocessableEntity, "validation_failed", "A card to cut isn't in the deck: missing.")
			return
		}
		side := func(cards int) commonapi.DeckMeasures {
			return commonapi.DeckMeasures{TotalCards: cards, Bracket: 2, BracketName: "Battlecruiser",
				Health: []commonapi.HealthCheck{}, DeckThemes: []commonapi.DeckTheme{}}
		}
		platform.WriteJSON(w, http.StatusOK, commonapi.WhatIfResult{
			Before: side(100), After: side(100 + len(body.Add) - len(body.Cut)),
		})
	})
	mux.HandleFunc("GET /health", platform.HealthHandler)
	st.srv = httptest.NewServer(mux)
	t.Cleanup(st.srv.Close)
	return st
}

// ingestStub stands in for the ingest service.
type ingestStub struct {
	srv      *httptest.Server
	conflict bool // POST /runs answers 409
	latest   bool // whether GET /runs/latest has a run
}

func newIngestStub(t *testing.T) *ingestStub {
	st := &ingestStub{latest: true}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /runs", func(w http.ResponseWriter, r *http.Request) {
		if st.conflict {
			writeStubError(w, http.StatusConflict, "conflict", "A run is already going.")
			return
		}
		platform.WriteJSON(w, http.StatusAccepted, fakeIngestRun(2, "running"))
	})
	mux.HandleFunc("GET /runs/latest", func(w http.ResponseWriter, r *http.Request) {
		if !st.latest {
			writeStubError(w, http.StatusNotFound, "not_found", "No run yet.")
			return
		}
		platform.WriteJSON(w, http.StatusOK, fakeIngestRun(1, "success"))
	})
	mux.HandleFunc("GET /health", platform.HealthHandler)
	st.srv = httptest.NewServer(mux)
	t.Cleanup(st.srv.Close)
	return st
}

// llmStub stands in for the llm service. It records the jobs it is sent and answers from what the test sets.
// A review is stored once queued, so a second read sees it; killing srv simulates llm being down.
type llmStub struct {
	srv          *httptest.Server
	mu           sync.Mutex
	cardPassJobs []llmapi.QueueCardPassJSONBody // queued card passes
	reviewJobs   []llmapi.QueueReviewJSONBody   // queued reviews (cached answers are not recorded)
	purges       []llmapi.PurgeDeckDataJSONBody // purge requests received
	reasonJobs   []llmapi.QueueSuggestionReasonJSONBody
	chatCalls    []chatCall                // calls about conversations
	chatRefusal  *stubRefusal              // when set, every conversation call is refused with it
	reviews      map[string]map[string]any // "hash|level" -> DeckReview JSON
	cardsAI      map[string]map[string]any // oracle id -> CardAITags JSON; absent means no AI result
	status       commonapi.AIStatus        // what GET /status answers
	usage        llmapi.Usage              // what GET /usage answers
}

func newLLMStub(t *testing.T) *llmStub {
	st := &llmStub{
		reviews: map[string]map[string]any{},
		cardsAI: map[string]map[string]any{},
		status:  commonapi.AIStatus{State: commonapi.AIStatusStateReady, CardsTotal: 99, CardsDone: 99},
		usage:   llmapi.Usage{Enabled: true, Month: "2026-12", Calls: 4, InputTokens: 1200, OutputTokens: 300},
	}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /jobs/card-pass", func(w http.ResponseWriter, r *http.Request) {
		var body llmapi.QueueCardPassJSONBody
		_ = json.NewDecoder(r.Body).Decode(&body)
		st.mu.Lock()
		st.cardPassJobs = append(st.cardPassJobs, body)
		st.mu.Unlock()
		platform.WriteJSON(w, http.StatusAccepted, map[string]any{
			"state": "queued", "cards_total": len(body.OracleIds), "cards_done": 0,
		})
	})
	mux.HandleFunc("POST /purge", func(w http.ResponseWriter, r *http.Request) {
		var body llmapi.PurgeDeckDataJSONBody
		_ = json.NewDecoder(r.Body).Decode(&body)
		st.mu.Lock()
		st.purges = append(st.purges, body)
		st.mu.Unlock()
		platform.WriteJSON(w, http.StatusOK, map[string]any{"jobs_deleted": 0, "reviews_deleted": 0, "chats_deleted": 0})
	})
	mux.HandleFunc("POST /jobs/review", func(w http.ResponseWriter, r *http.Request) {
		var body llmapi.QueueReviewJSONBody
		_ = json.NewDecoder(r.Body).Decode(&body)
		key := body.DecklistHash + "|" + string(body.Level)
		st.mu.Lock()
		defer st.mu.Unlock()
		if stored, ok := st.reviews[key]; ok {
			platform.WriteJSON(w, http.StatusAccepted, stored)
			return
		}
		st.reviewJobs = append(st.reviewJobs, body)
		queued := map[string]any{"level": string(body.Level), "status": "queued"}
		st.reviews[key] = queued
		platform.WriteJSON(w, http.StatusAccepted, queued)
	})
	mux.HandleFunc("POST /jobs/deck-notes", func(w http.ResponseWriter, _ *http.Request) {
		platform.WriteJSON(w, http.StatusAccepted, map[string]any{
			"status": "ready", "notes": []map[string]any{{"oracle_id": "main-001", "note": "Feeds the plan."}},
		})
	})
	reasons := func() map[string]any {
		return map[string]any{"status": "on", "daily_limit": 50, "left": 49, "reasons": []map[string]any{
			{"oracle_id": "main-001", "side": "cut", "status": "ready", "text": "It does little here."},
		}}
	}
	mux.HandleFunc("POST /jobs/suggestion-reason", func(w http.ResponseWriter, r *http.Request) {
		var body llmapi.QueueSuggestionReasonJSONBody
		_ = json.NewDecoder(r.Body).Decode(&body)
		st.mu.Lock()
		st.reasonJobs = append(st.reasonJobs, body)
		st.mu.Unlock()
		platform.WriteJSON(w, http.StatusAccepted, reasons())
	})
	mux.HandleFunc("GET /suggestion-reasons/{hash}", func(w http.ResponseWriter, _ *http.Request) {
		platform.WriteJSON(w, http.StatusOK, reasons())
	})
	st.chatRoutes(mux)
	mux.HandleFunc("GET /reviews/{hash}", func(w http.ResponseWriter, r *http.Request) {
		key := r.PathValue("hash") + "|" + r.URL.Query().Get("level")
		st.mu.Lock()
		stored, ok := st.reviews[key]
		st.mu.Unlock()
		if !ok {
			writeStubError(w, http.StatusNotFound, "not_found", "Never requested.")
			return
		}
		platform.WriteJSON(w, http.StatusOK, stored)
	})
	mux.HandleFunc("GET /status/{id}", func(w http.ResponseWriter, r *http.Request) {
		st.mu.Lock()
		status := st.status
		st.mu.Unlock()
		platform.WriteJSON(w, http.StatusOK, status)
	})
	mux.HandleFunc("POST /cards/ai", func(w http.ResponseWriter, r *http.Request) {
		var body llmapi.GetCardsAIJSONBody
		_ = json.NewDecoder(r.Body).Decode(&body)
		cards := []map[string]any{}
		st.mu.Lock()
		for _, id := range body.OracleIds {
			if c, ok := st.cardsAI[id]; ok {
				cards = append(cards, c)
			}
		}
		st.mu.Unlock()
		platform.WriteJSON(w, http.StatusOK, map[string]any{"cards": cards})
	})
	mux.HandleFunc("GET /usage", func(w http.ResponseWriter, r *http.Request) {
		st.mu.Lock()
		usage := st.usage
		st.mu.Unlock()
		platform.WriteJSON(w, http.StatusOK, usage)
	})
	mux.HandleFunc("GET /health", platform.HealthHandler)
	st.srv = httptest.NewServer(mux)
	t.Cleanup(st.srv.Close)
	return st
}

// chatCall is one call about conversations that the llm stub received.
type chatCall struct {
	call string // method and path
	body llmapi.ChatQuestion
}

type stubRefusal struct {
	status        int
	code, message string
}

// chatRoutes answers for deck 1's conversation 7 with a finished answer.
func (st *llmStub) chatRoutes(mux *http.ServeMux) {
	now := "2026-12-27T10:00:00Z"
	measures := map[string]any{"total_cards": 100, "lands": 36, "avg_mana_value": 3.1, "bracket": 2, "bracket_name": "Battlecruiser",
		"game_changers": 0, "power": 5.5, "synergy": 60, "engine_cards": 40, "combos": 0, "health": []any{}, "deck_themes": []any{}}
	figures := map[string]any{"cards": 100, "bracket": 2, "power": 5.5, "synergy": 60}
	named := []any{map[string]any{"oracle_id": "main-001", "name": "Card"}}
	chat := map[string]any{"id": 7, "title": "What to cut?", "created_at": now, "updated_at": now,
		"memory": map[string]any{"goals": []string{}, "rules": []string{"No tutors"}, "decisions": []string{}, "open_ideas": []string{}, "understanding": []string{}},
		"messages": []any{map[string]any{
			"id": 9, "question": "What to cut?", "status": "done", "deck_version_id": 1, "created_at": now, "finished_at": now, "answer": "Cut Card.",
			"steps": []any{map[string]any{"tool": "get_cards", "inputs": map[string]any{"names": []string{"Card"}}, "outcome": "ok", "seconds": 0.1}},
			"cards": []any{map[string]any{"name": "Card", "role": "cut", "reason": "It does little.", "oracle_id": "main-001",
				"in_deck": true, "legal": true, "game_changer": false, "checked": true}},
			"changes":     map[string]any{"add": []any{}, "cut": named, "before": measures, "after": measures, "matches_answer": true},
			"deck_change": map[string]any{"added": []any{}, "removed": named, "before": figures, "after": figures},
		}}}
	handle := func(route string, status int, reply any) {
		mux.HandleFunc(route, func(w http.ResponseWriter, r *http.Request) {
			c := chatCall{call: r.Method + " " + r.URL.Path}
			_ = json.NewDecoder(r.Body).Decode(&c.body)
			st.mu.Lock()
			st.chatCalls = append(st.chatCalls, c)
			refusal := st.chatRefusal
			st.mu.Unlock()
			switch {
			case refusal != nil:
				writeStubError(w, refusal.status, refusal.code, refusal.message)
			case reply == nil:
				w.WriteHeader(status)
			default:
				platform.WriteJSON(w, status, reply)
			}
		})
	}
	handle("GET /decks/{deck}/chats", http.StatusOK, map[string]any{"status": "on", "daily_limit": 30, "left": 29, "chats": []any{
		map[string]any{"id": 7, "title": "What to cut?", "messages": 1, "in_progress": false, "created_at": now, "updated_at": now}}})
	handle("POST /decks/{deck}/chats", http.StatusAccepted, chat)
	handle("GET /decks/{deck}/chats/{chat}", http.StatusOK, chat)
	handle("DELETE /decks/{deck}/chats/{chat}", http.StatusNoContent, nil)
	handle("POST /decks/{deck}/chats/{chat}/messages", http.StatusAccepted, chat)
	handle("POST /decks/{deck}/chats/{chat}/stop", http.StatusOK, chat)
}

// fakeCardAI is a CardAITags reply that passes the contract: every required field present.
func fakeCardAI(oracleID string, remove []string) map[string]any {
	if remove == nil {
		remove = []string{}
	}
	return map[string]any{
		"oracle_id": oracleID, "model": "test-model", "prompt_version": "v1",
		"confirm": []string{}, "remove": remove, "add": []any{}, "note": nil,
		"confidence": "high", "created_at": "2026-01-01T00:00:00Z",
	}
}

// ---------- fixtures ----------

// fixedTime is a fixed timestamp for stub replies.
func fixedTime() time.Time { return time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC) }

func intPtr(n int) *int { return &n }

// fakeAnalysis is a DeckAnalysis that passes the contract: every required field present.
func fakeAnalysis(versionID int64, dataVersion string, estimate int, power float64) map[string]any {
	return map[string]any{
		"deck_version_id": versionID,
		"rules_version":   "rules-1",
		"data_version":    dataVersion,
		"computed_at":     "2026-01-01T00:00:00Z",
		"keywords":        []any{},
		"cards":           []any{},
		"stats": map[string]any{
			"total_cards": 99, "lands": 0, "nonlands": 99, "avg_mana_value": 3.0,
			"curve": []any{}, "pips": map[string]int{"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
			"color_identity": []string{"W", "U"},
		},
		"edges":       []any{},
		"keyword_map": map[string]any{"keywords": []any{}, "pairs": []any{}},
		"themes":      map[string]any{"themes": []any{}, "outside_count": 0},
		"health":      []any{},
		"bracket": map[string]any{
			"estimate": estimate, "estimate_name": "Clash", "target": nil, "over_by": 0,
			"cards_to_cut": []string{}, "rules": []any{}, "combos": []any{}, "unknowns": []string{}, "source": "rules",
		},
		"power": map[string]any{
			"score": power, "raw_score": power, "band": map[string]any{"min": 0, "max": 10},
			"subscores": []any{}, "source": "rules",
		},
	}
}

// fakeIngestRun is one ingest run in the ingest contract's shape.
func fakeIngestRun(id int64, status string) map[string]any {
	return map[string]any{
		"id": id, "source": "all", "trigger": "api", "status": status,
		"counts": map[string]int{"cards": 99}, "started_at": "2026-01-01T00:00:00Z",
	}
}

// mainName is the name of main card i in the fixture deck.
func mainName(i int) string { return fmt.Sprintf("Main %03d", i) }

// fixtureDeck is an Archidekt-like deck: a commander (unless withCommander is false), 98 main cards with
// made-up ids, and one Game Changer (Main 007). Total: 99 cards with the commander.
func fixtureDeck(name string, withCommander bool) commonapi.NormalisedDeck {
	id := "123456"
	edh := 3
	deck := commonapi.NormalisedDeck{
		Source: "archidekt", SourceUrl: archidektURL, SourceDeckId: &id, Name: name, EdhBracket: &edh,
		Cards: []commonapi.CardRef{},
	}
	if withCommander {
		deck.Cards = append(deck.Cards, commonapi.CardRef{Qty: 1, Name: "Test Commander", Board: commonapi.BoardCommander})
	}
	for i := 0; i < 98; i++ {
		deck.Cards = append(deck.Cards, commonapi.CardRef{Qty: 1, Name: mainName(i), Board: commonapi.BoardMain})
	}
	return deck
}

// swapCard returns a copy of the deck with one main card replaced by another name.
func swapCard(deck commonapi.NormalisedDeck, from, to string) commonapi.NormalisedDeck {
	out := deck
	out.Cards = append([]commonapi.CardRef{}, deck.Cards...)
	for i := range out.Cards {
		if out.Cards[i].Name == from {
			out.Cards[i].Name = to
		}
	}
	return out
}

// indexOfCard is the position of a card name in the deck's card list.
func indexOfCard(t *testing.T, deck commonapi.NormalisedDeck, name string) int {
	t.Helper()
	for i, c := range deck.Cards {
		if c.Name == name {
			return i
		}
	}
	t.Fatalf("%q is not in the fixture deck", name)
	return -1
}

// fixtureCatalogue is the card data the carddb stub serves, and the combos it knows.
func fixtureCatalogue() ([]commonapi.Card, []commonapi.Combo) {
	var cards []commonapi.Card
	cards = append(cards, card("cmdr-1", "Test Commander", "Legendary Creature — Human Wizard", []string{"W", "U"}, false, ""))
	for i := 0; i < 99; i++ {
		typeLine := "Creature — Elf"
		identity := []string{"W"}
		gc := false
		if i == 0 {
			typeLine = "Legendary Creature — Elf Warrior" // a commander candidate, for the no-commander deck
		}
		if i == 5 {
			identity = []string{"R"} // off colour for a W/U commander
		}
		if i == 7 {
			gc = true
		}
		cards = append(cards, card(fmt.Sprintf("main-%03d", i), mainName(i), typeLine, identity, gc, ""))
	}
	cards = append(cards, card("alt-010", "Main 010 (alt)", "Creature — Elf", []string{"W"}, false, ""))
	combos := []commonapi.Combo{
		{Id: "combo-a", CardCount: 2, OracleIds: []string{"cmdr-1", "main-001"}, Produces: []string{"infinite mana"}},
		{Id: "combo-b", CardCount: 3, OracleIds: []string{"cmdr-1", "main-002", "main-003"}, Produces: []string{"win"}},
	}
	return cards, combos
}

// card builds one card of the catalogue.
func card(oracle, name, typeLine string, identity []string, gc bool, text string) commonapi.Card {
	c := commonapi.Card{
		OracleId: oracle, Name: name, TypeLine: typeLine, Cmc: 3,
		ColorIdentity: identity, LegalCommander: true, GameChanger: gc,
	}
	if c.ColorIdentity == nil {
		c.ColorIdentity = []string{}
	}
	if text != "" {
		c.OracleText = &text
	}
	return c
}

// ---------- harness ----------

// harness is the API under test with its four stubs and the test database.
type harness struct {
	t        *testing.T
	api      *httptest.Server
	pool     *pgxpool.Pool
	importer *importerStub
	carddb   *carddbStub
	analysis *analysisStub
	ingest   *ingestStub
	llm      *llmStub
}

// newHarness starts the stubs and the API on a freshly reset test database. It skips without TEST_DATABASE_URL.
func newHarness(t *testing.T) *harness {
	t.Helper()
	dsn := os.Getenv("TEST_DATABASE_URL")
	if dsn == "" {
		t.Skip("TEST_DATABASE_URL is not set")
	}
	pool, err := platform.NewPool(context.Background(), dsn)
	if err != nil {
		t.Fatalf("open test database: %v", err)
	}
	t.Cleanup(pool.Close)
	resetDB(t, pool)

	h := &harness{
		t:        t,
		pool:     pool,
		importer: newImporterStub(t),
		carddb:   newCarddbStub(t),
		analysis: newAnalysisStub(t),
		ingest:   newIngestStub(t),
		llm:      newLLMStub(t),
	}
	h.importer.deck = fixtureDeck("Test Deck", true)

	imp, err := importerapi.NewClientWithResponses(h.importer.srv.URL)
	if err != nil {
		t.Fatal(err)
	}
	cdb, err := carddbapi.NewClientWithResponses(h.carddb.srv.URL)
	if err != nil {
		t.Fatal(err)
	}
	ana, err := analysisapi.NewClientWithResponses(h.analysis.srv.URL)
	if err != nil {
		t.Fatal(err)
	}
	ing, err := ingestapi.NewClientWithResponses(h.ingest.srv.URL)
	if err != nil {
		t.Fatal(err)
	}
	ll, err := llmapi.NewClientWithResponses(h.llm.srv.URL)
	if err != nil {
		t.Fatal(err)
	}
	h.api = httptest.NewServer(NewHandler(NewServer(pool, imp, cdb, ana, ing, ll)))
	t.Cleanup(h.api.Close)
	return h
}

// resetDB empties the app tables and restores the default setting.
func resetDB(t *testing.T, pool *pgxpool.Pool) {
	t.Helper()
	ctx := context.Background()
	if _, err := pool.Exec(ctx, `TRUNCATE app.deck_cards, app.deck_versions, app.deck_intent, app.imports, app.decks RESTART IDENTITY CASCADE`); err != nil {
		t.Fatalf("reset app tables: %v", err)
	}
	if _, err := pool.Exec(ctx, `DELETE FROM app.settings`); err != nil {
		t.Fatalf("reset settings: %v", err)
	}
	if _, err := pool.Exec(ctx, `INSERT INTO app.settings (key, value) VALUES ('extra_turn_threshold', '2')`); err != nil {
		t.Fatalf("seed settings: %v", err)
	}
}

// call sends one request to the API and checks the reply against the contract. body is JSON-encoded when set.
func (h *harness) call(method, path string, body any) (int, []byte) {
	h.t.Helper()
	var reader io.Reader
	if body != nil {
		raw, err := json.Marshal(body)
		if err != nil {
			h.t.Fatal(err)
		}
		reader = bytes.NewReader(raw)
	}
	req, err := http.NewRequest(method, h.api.URL+path, reader)
	if err != nil {
		h.t.Fatal(err)
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := h.api.Client().Do(req)
	if err != nil {
		h.t.Fatalf("%s %s: %v", method, path, err)
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(resp.Body)
	if err != nil {
		h.t.Fatal(err)
	}
	validateReply(h.t, req, resp.StatusCode, resp.Header, data)
	return resp.StatusCode, data
}

// decode unmarshals a reply body into v, failing the test on error.
func decode(t *testing.T, data []byte, v any) {
	t.Helper()
	if err := json.Unmarshal(data, v); err != nil {
		t.Fatalf("decode reply: %v\nbody: %s", err, data)
	}
}

// importLink posts the fixture link and returns the import.
func (h *harness) importLink() (int, publicapi.Import) {
	h.t.Helper()
	status, body := h.call(http.MethodPost, "/api/v1/imports", map[string]string{"url": archidektURL})
	var imp publicapi.Import
	if status == http.StatusCreated {
		decode(h.t, body, &imp)
	}
	return status, imp
}

// answer posts answers for an import and returns the status and the import.
func (h *harness) answer(id int64, answers any) (int, publicapi.Import) {
	h.t.Helper()
	status, body := h.call(http.MethodPost, fmt.Sprintf("/api/v1/imports/%d/answers", id), answers)
	var imp publicapi.Import
	if status == http.StatusOK {
		decode(h.t, body, &imp)
	}
	return status, imp
}

// scalar runs a query that returns one integer.
func (h *harness) scalar(sql string, args ...any) int64 {
	h.t.Helper()
	var n int64
	if err := h.pool.QueryRow(context.Background(), sql, args...).Scan(&n); err != nil {
		h.t.Fatalf("query %q: %v", sql, err)
	}
	return n
}
