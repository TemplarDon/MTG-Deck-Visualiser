package api

// System: the import sources, the status page, the ingest trigger and the settings.

import (
	"context"
	"log/slog"
	"sync"
	"time"

	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/ingestapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// serviceStatus is the element type of SystemStatus.services (an anonymous struct in the generated code).
type serviceStatus = struct {
	Name string `json:"name"`
	Ok   bool   `json:"ok"`
}

// systemAI is SystemStatus.ai (an anonymous struct in the generated code): this month's AI token usage.
type systemAI = struct {
	Calls        int  `json:"calls"`
	Enabled      bool `json:"enabled"`
	InputTokens  int  `json:"input_tokens"`
	OutputTokens int  `json:"output_tokens"`
}

// healthTimeout is how long one service gets to answer the status page.
const healthTimeout = 2 * time.Second

// siteNote is the short line the sources list shows for each site.
func siteNote(id string) string {
	switch id {
	case "archidekt":
		return "Public and unlisted decks"
	case "edhrec":
		return "Can't import EDHREC pages; use the deck's Archidekt link"
	}
	return "Coming later"
}

// ListImportSources returns the deck sites and whether each one is supported.
func (s *Server) ListImportSources(ctx context.Context, _ publicapi.ListImportSourcesRequestObject) (publicapi.ListImportSourcesResponseObject, error) {
	resp, err := s.importer.ListSourcesWithResponse(ctx)
	if err != nil || resp.StatusCode() >= 500 {
		return nil, serviceDown("importer", err)
	}
	if resp.JSON200 == nil {
		return nil, unexpectedReply("importer", resp.StatusCode())
	}
	sites := make([]publicapi.SiteInfo, 0, len(resp.JSON200.Sources))
	for _, src := range resp.JSON200.Sources {
		hosts := src.Hosts
		if hosts == nil {
			hosts = []string{}
		}
		sites = append(sites, publicapi.SiteInfo{
			Id:     src.Id,
			Name:   src.Name,
			Status: publicapi.SiteInfoStatus(src.Status),
			Hosts:  hosts,
			Note:   siteNote(src.Id),
		})
	}
	return publicapi.ListImportSources200JSONResponse{Sources: sites}, nil
}

// StartIngest asks the ingest service to refresh all card data now.
func (s *Server) StartIngest(ctx context.Context, _ publicapi.StartIngestRequestObject) (publicapi.StartIngestResponseObject, error) {
	source := ingestapi.StartRunJSONBodySource("all")
	resp, err := s.ingest.StartRunWithResponse(ctx, ingestapi.StartRunJSONRequestBody{Source: &source})
	if err != nil || resp.StatusCode() >= 500 {
		return nil, serviceDown("ingest", err)
	}
	switch {
	case resp.JSON202 != nil:
		sum := ingestSummary(*resp.JSON202)
		return publicapi.StartIngest202JSONResponse(sum), nil
	case resp.JSON409 != nil:
		return nil, passThrough(409, *resp.JSON409)
	}
	return nil, unexpectedReply("ingest", resp.StatusCode())
}

// GetSystemStatus reports the data version, the last ingest run and whether each service answers.
// It is always 200: a service that is down shows as not ok, and its data is left empty.
func (s *Server) GetSystemStatus(ctx context.Context, _ publicapi.GetSystemStatusRequestObject) (publicapi.GetSystemStatusResponseObject, error) {
	out := publicapi.SystemStatus{Sources: []commonapi.DataVersion{}}
	if resp, err := s.carddb.GetVersionsWithResponse(ctx); err != nil {
		slog.WarnContext(ctx, "carddb unavailable for system status", "err", err)
	} else if resp.JSON200 != nil {
		out.DataVersion = resp.JSON200.DataVersion
		out.Sources = resp.JSON200.Sources
	}
	out.LastIngest = s.latestIngest(ctx)
	out.Services = s.serviceHealth(ctx)
	out.Ai = s.aiUsage(ctx)
	return publicapi.GetSystemStatus200JSONResponse(out), nil
}

// aiUsage is this month's AI spend from llm. It is nil when llm is down.
func (s *Server) aiUsage(ctx context.Context) *systemAI {
	qctx, cancel := context.WithTimeout(ctx, llmQuickTimeout)
	defer cancel()
	resp, err := s.llm.GetUsageWithResponse(qctx)
	if err != nil {
		slog.WarnContext(ctx, "llm unavailable for system status", "err", err)
		return nil
	}
	if resp.JSON200 == nil {
		return nil
	}
	u := resp.JSON200
	return &systemAI{Calls: u.Calls, Enabled: u.Enabled, InputTokens: u.InputTokens, OutputTokens: u.OutputTokens}
}

// latestIngest returns the newest ingest run, or nil when there is none or ingest is down.
func (s *Server) latestIngest(ctx context.Context) *publicapi.IngestRunSummary {
	resp, err := s.ingest.GetLatestRunWithResponse(ctx)
	if err != nil {
		slog.WarnContext(ctx, "ingest unavailable for system status", "err", err)
		return nil
	}
	if resp.JSON200 == nil {
		return nil
	}
	sum := ingestSummary(*resp.JSON200)
	return &sum
}

// ingestSummary converts an ingest run to the contract's summary.
func ingestSummary(run ingestapi.IngestRun) publicapi.IngestRunSummary {
	counts := run.Counts
	return publicapi.IngestRunSummary{
		Id:         run.Id,
		Status:     publicapi.IngestRunSummaryStatus(run.Status),
		Counts:     &counts,
		Error:      run.Error,
		StartedAt:  run.StartedAt,
		FinishedAt: run.FinishedAt,
	}
}

// serviceHealth probes the four services in parallel, each with a short timeout.
func (s *Server) serviceHealth(ctx context.Context) []serviceStatus {
	probes := []struct {
		name  string
		probe func(context.Context) (int, error)
	}{
		{"carddb", func(c context.Context) (int, error) {
			r, err := s.carddb.HealthWithResponse(c)
			if err != nil {
				return 0, err
			}
			return r.StatusCode(), nil
		}},
		{"importer", func(c context.Context) (int, error) {
			r, err := s.importer.HealthWithResponse(c)
			if err != nil {
				return 0, err
			}
			return r.StatusCode(), nil
		}},
		{"analysis", func(c context.Context) (int, error) {
			r, err := s.analysis.HealthWithResponse(c)
			if err != nil {
				return 0, err
			}
			return r.StatusCode(), nil
		}},
		{"ingest", func(c context.Context) (int, error) {
			r, err := s.ingest.HealthWithResponse(c)
			if err != nil {
				return 0, err
			}
			return r.StatusCode(), nil
		}},
	}
	out := make([]serviceStatus, len(probes))
	var wg sync.WaitGroup
	for i, p := range probes {
		wg.Add(1)
		go func() {
			defer wg.Done()
			out[i] = serviceStatus{Name: p.name, Ok: probeOK(ctx, p.probe)}
		}()
	}
	wg.Wait()
	return out
}

// probeOK runs one health probe under the status-page timeout. It is ok only for a 200.
func probeOK(ctx context.Context, probe func(context.Context) (int, error)) bool {
	pctx, cancel := context.WithTimeout(ctx, healthTimeout)
	defer cancel()
	status, err := probe(pctx)
	return err == nil && status == 200
}

// GetSettings returns the settings.
func (s *Server) GetSettings(ctx context.Context, _ publicapi.GetSettingsRequestObject) (publicapi.GetSettingsResponseObject, error) {
	threshold, err := getThreshold(ctx, s.pool)
	if err != nil {
		return nil, err
	}
	return publicapi.GetSettings200JSONResponse{ExtraTurnThreshold: threshold}, nil
}

// PutSettings saves the settings. The extra turn threshold is 1 to 10.
func (s *Server) PutSettings(ctx context.Context, req publicapi.PutSettingsRequestObject) (publicapi.PutSettingsResponseObject, error) {
	if req.Body == nil {
		return nil, validationFailed("Send the extra turn threshold.")
	}
	t := req.Body.ExtraTurnThreshold
	if t < 1 || t > 10 {
		return nil, validationFailed("The extra turn threshold is 1 to 10.")
	}
	if err := putThreshold(ctx, s.pool, t); err != nil {
		return nil, err
	}
	return publicapi.PutSettings200JSONResponse{ExtraTurnThreshold: t}, nil
}
