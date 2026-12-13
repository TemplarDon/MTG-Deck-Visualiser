package api

import (
	"io"
	"net/http"
	"testing"

	"mtgviz/libs/go-contracts/publicapi"
)

// TestImportSources: the sources list carries each site's status and note.
func TestImportSources(t *testing.T) {
	h := newHarness(t)
	status, body := h.call(http.MethodGet, "/api/v1/import/sources", nil)
	if status != http.StatusOK {
		t.Fatalf("GET /import/sources = %d, want 200", status)
	}
	var reply publicapi.ListImportSources200JSONResponse
	decode(t, body, &reply)
	notes := map[string]string{}
	statuses := map[string]publicapi.SiteInfoStatus{}
	for _, s := range reply.Sources {
		notes[s.Id] = s.Note
		statuses[s.Id] = s.Status
	}
	if notes["archidekt"] != "Public and unlisted decks" || statuses["archidekt"] != publicapi.Supported {
		t.Errorf("archidekt = %q %q, want supported with its note", statuses["archidekt"], notes["archidekt"])
	}
	if notes["edhrec"] != "Can't import EDHREC pages; use the deck's Archidekt link" {
		t.Errorf("edhrec note = %q", notes["edhrec"])
	}
	if notes["moxfield"] != "Coming later" || statuses["moxfield"] != publicapi.ComingLater {
		t.Errorf("moxfield = %q %q, want coming later", statuses["moxfield"], notes["moxfield"])
	}
}

// TestSystemStatusOneServiceDown: the status page is 200 with one service down and the last ingest run.
func TestSystemStatusOneServiceDown(t *testing.T) {
	h := newHarness(t)
	h.importer.srv.Close()

	status, body := h.call(http.MethodGet, "/api/v1/system/status", nil)
	if status != http.StatusOK {
		t.Fatalf("GET /system/status = %d, want 200", status)
	}
	var reply publicapi.SystemStatus
	decode(t, body, &reply)
	if reply.DataVersion != "data-1" || len(reply.Sources) != 1 {
		t.Errorf("data_version = %q sources = %d, want data-1 and 1 source", reply.DataVersion, len(reply.Sources))
	}
	if reply.LastIngest == nil || reply.LastIngest.Status != publicapi.IngestRunSummaryStatusSuccess {
		t.Errorf("last_ingest = %+v, want a success run", reply.LastIngest)
	}
	want := map[string]bool{"carddb": true, "importer": false, "analysis": true, "ingest": true}
	if len(reply.Services) != len(want) {
		t.Fatalf("services = %+v, want four", reply.Services)
	}
	for _, s := range reply.Services {
		if ok, known := want[s.Name]; !known || s.Ok != ok {
			t.Errorf("service %s ok = %v, want %v", s.Name, s.Ok, ok)
		}
	}
}

// TestSystemStatusNoIngestRun: with no ingest run yet, last_ingest is null and the page is still 200.
func TestSystemStatusNoIngestRun(t *testing.T) {
	h := newHarness(t)
	h.ingest.latest = false
	status, body := h.call(http.MethodGet, "/api/v1/system/status", nil)
	if status != http.StatusOK {
		t.Fatalf("GET /system/status = %d, want 200", status)
	}
	var reply publicapi.SystemStatus
	decode(t, body, &reply)
	if reply.LastIngest != nil {
		t.Errorf("last_ingest = %+v, want null", reply.LastIngest)
	}
}

// TestStartIngest: starting a refresh answers 202 with the run; a run already going answers 409.
func TestStartIngest(t *testing.T) {
	h := newHarness(t)
	status, body := h.call(http.MethodPost, "/api/v1/system/ingest", nil)
	if status != http.StatusAccepted {
		t.Fatalf("POST /system/ingest = %d, want 202", status)
	}
	var run publicapi.IngestRunSummary
	decode(t, body, &run)
	if run.Status != publicapi.IngestRunSummaryStatusRunning || run.Id != 2 {
		t.Errorf("run = %+v, want running run 2", run)
	}

	h.ingest.conflict = true
	status, _ = h.call(http.MethodPost, "/api/v1/system/ingest", nil)
	if status != http.StatusConflict {
		t.Errorf("second POST /system/ingest = %d, want 409", status)
	}
}

// TestSettingsRoundTrip: the threshold defaults to 2, saves, and rejects 0.
func TestSettingsRoundTrip(t *testing.T) {
	h := newHarness(t)
	threshold := func() int {
		_, body := h.call(http.MethodGet, "/api/v1/settings", nil)
		var s publicapi.Settings
		decode(t, body, &s)
		return s.ExtraTurnThreshold
	}
	if got := threshold(); got != 2 {
		t.Fatalf("default threshold = %d, want 2", got)
	}

	status, body := h.call(http.MethodPut, "/api/v1/settings", map[string]int{"extra_turn_threshold": 5})
	if status != http.StatusOK {
		t.Fatalf("PUT settings = %d, want 200", status)
	}
	var saved publicapi.Settings
	decode(t, body, &saved)
	if saved.ExtraTurnThreshold != 5 || threshold() != 5 {
		t.Errorf("saved threshold = %d, read back %d, want 5", saved.ExtraTurnThreshold, threshold())
	}

	for _, bad := range []int{0, 11} {
		if status, _ := h.call(http.MethodPut, "/api/v1/settings", map[string]int{"extra_turn_threshold": bad}); status != http.StatusUnprocessableEntity {
			t.Errorf("PUT threshold %d = %d, want 422", bad, status)
		}
	}
	if got := threshold(); got != 5 {
		t.Errorf("threshold after rejected values = %d, want still 5", got)
	}
}

// TestHealth: the API answers its health check, and the platform's root /health answers too.
func TestHealth(t *testing.T) {
	h := newHarness(t)
	if status, _ := h.call(http.MethodGet, "/api/v1/health", nil); status != http.StatusOK {
		t.Errorf("GET /api/v1/health = %d, want 200", status)
	}
	resp, err := http.Get(h.api.URL + "/health")
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	data, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != http.StatusOK || string(data) == "" {
		t.Errorf("GET /health = %d %s, want 200", resp.StatusCode, data)
	}
}
