package carddb

import (
	"context"
	"sort"
	"strings"

	"mtgviz/libs/go-contracts/commonapi"
)

// match is a card found by one step: its oracle_id, our full name and, for printings, the scryfall_id.
type match struct {
	oracleID   string
	name       string
	scryfallID string
}

// resolveState tracks each ref while the five steps run in order.
// open[i] is true until ref i has an answer (resolved, ambiguous or not_found).
type resolveState struct {
	refs []commonapi.CardRef
	out  []commonapi.ResolvedRef
	open []bool
}

// ResolveRefs matches each decklist ref to a card using the order in contracts/cards-database.yaml.
// Each step is one query over all refs still open, so the query count does not grow with refs.
func (s *Store) ResolveRefs(ctx context.Context, refs []commonapi.CardRef) ([]commonapi.ResolvedRef, error) {
	st := &resolveState{
		refs: refs,
		out:  make([]commonapi.ResolvedRef, len(refs)),
		open: make([]bool, len(refs)),
	}
	for i := range refs {
		st.out[i] = commonapi.ResolvedRef{Index: i, Status: commonapi.ResolvedRefStatusNotFound}
		st.open[i] = true
	}
	steps := []func(context.Context, *resolveState) error{
		s.matchByScryfallID,
		s.matchByOracleID,
		s.matchBySetNumber,
		s.matchByName,
	}
	for _, step := range steps {
		if err := step(ctx, st); err != nil {
			return nil, err
		}
	}
	if err := s.attachTrigramCandidates(ctx, st); err != nil {
		return nil, err
	}
	return st.out, nil
}

// matchByScryfallID is step 1: a printing id gives its card.
func (s *Store) matchByScryfallID(ctx context.Context, st *resolveState) error {
	var ids []string
	for i, r := range st.refs {
		if st.open[i] && r.ScryfallId != nil && *r.ScryfallId != "" {
			ids = append(ids, *r.ScryfallId)
		}
	}
	if len(ids) == 0 {
		return nil
	}
	hits, err := s.printingsByID(ctx, ids)
	if err != nil {
		return err
	}
	for i, r := range st.refs {
		if !st.open[i] || r.ScryfallId == nil {
			continue
		}
		if m, ok := hits[*r.ScryfallId]; ok {
			st.found(i, commonapi.ScryfallId, m)
		}
	}
	return nil
}

// matchByOracleID is step 2: an oracle id that we hold.
func (s *Store) matchByOracleID(ctx context.Context, st *resolveState) error {
	var ids []string
	for i, r := range st.refs {
		if st.open[i] && r.OracleId != nil && *r.OracleId != "" {
			ids = append(ids, *r.OracleId)
		}
	}
	if len(ids) == 0 {
		return nil
	}
	hits, err := s.cardsByOracleID(ctx, ids)
	if err != nil {
		return err
	}
	for i, r := range st.refs {
		if !st.open[i] || r.OracleId == nil {
			continue
		}
		if m, ok := hits[*r.OracleId]; ok {
			st.found(i, commonapi.OracleId, m)
		}
	}
	return nil
}

// matchBySetNumber is step 3: set code plus collector number.
func (s *Store) matchBySetNumber(ctx context.Context, st *resolveState) error {
	var sets, numbers []string
	for i, r := range st.refs {
		if st.open[i] && hasSetNumber(r) {
			sets = append(sets, strings.ToLower(*r.Set))
			numbers = append(numbers, *r.CollectorNumber)
		}
	}
	if len(sets) == 0 {
		return nil
	}
	hits, err := s.printingsBySetNumber(ctx, sets, numbers)
	if err != nil {
		return err
	}
	for i, r := range st.refs {
		if !st.open[i] || !hasSetNumber(r) {
			continue
		}
		if m, ok := hits[setNumberKey(strings.ToLower(*r.Set), *r.CollectorNumber)]; ok {
			st.found(i, commonapi.SetNumber, m)
		}
	}
	return nil
}

// matchByName is steps 4 and 5: the full card name, then a face name.
func (s *Store) matchByName(ctx context.Context, st *resolveState) error {
	var names []string
	for i, r := range st.refs {
		if st.open[i] && nameKey(r.Name) != "" {
			names = append(names, nameKey(r.Name))
		}
	}
	if len(names) == 0 {
		return nil
	}
	hits, err := s.namesLike(ctx, names)
	if err != nil {
		return err
	}
	exact := make(map[string][]commonapi.CardCandidate)
	face := make(map[string][]commonapi.CardCandidate)
	for _, h := range hits {
		if h.isExact {
			exact[h.name] = append(exact[h.name], h.card)
		} else {
			face[h.name] = append(face[h.name], h.card)
		}
	}
	for i, r := range st.refs {
		if !st.open[i] || nameKey(r.Name) == "" {
			continue
		}
		key := nameKey(r.Name)
		if cands := exact[key]; len(cands) > 0 {
			st.matchCandidates(i, commonapi.ExactName, cands)
		} else if cands := face[key]; len(cands) > 0 {
			st.matchCandidates(i, commonapi.FaceName, cands)
		}
	}
	return nil
}

// attachTrigramCandidates gives each still-open ref its similar cards as not_found candidates.
func (s *Store) attachTrigramCandidates(ctx context.Context, st *resolveState) error {
	var idx []int
	var names []string
	for i, r := range st.refs {
		if st.open[i] && nameKey(r.Name) != "" {
			idx = append(idx, i)
			names = append(names, nameKey(r.Name))
		}
	}
	if len(names) == 0 {
		return nil
	}
	cands, err := s.trigramCandidates(ctx, names)
	if err != nil {
		return err
	}
	for k, i := range idx {
		if len(cands[k]) > 0 {
			st.out[i].Candidates = ptr(cands[k])
		}
	}
	return nil
}

// found records a single match for ref i.
func (st *resolveState) found(i int, by commonapi.ResolvedRefMatchedBy, m match) {
	st.open[i] = false
	st.out[i] = commonapi.ResolvedRef{
		Index:     i,
		Status:    commonapi.ResolvedRefStatusResolved,
		MatchedBy: ptr(by),
		OracleId:  ptr(m.oracleID),
		Name:      ptr(m.name),
	}
	if m.scryfallID != "" {
		st.out[i].ScryfallId = ptr(m.scryfallID)
	}
}

// matchCandidates handles a name step: one distinct card resolves the ref, more than one is ambiguous.
func (st *resolveState) matchCandidates(i int, by commonapi.ResolvedRefMatchedBy, cands []commonapi.CardCandidate) {
	cands = distinctByOracle(cands)
	sort.Slice(cands, func(a, b int) bool {
		if cands[a].Name != cands[b].Name {
			return cands[a].Name < cands[b].Name
		}
		return cands[a].OracleId < cands[b].OracleId
	})
	if len(cands) == 1 {
		st.found(i, by, match{oracleID: cands[0].OracleId, name: cands[0].Name})
		return
	}
	st.open[i] = false
	st.out[i] = commonapi.ResolvedRef{Index: i, Status: commonapi.ResolvedRefStatusAmbiguous, Candidates: ptr(cands)}
}

func distinctByOracle(cands []commonapi.CardCandidate) []commonapi.CardCandidate {
	seen := make(map[string]bool)
	out := make([]commonapi.CardCandidate, 0, len(cands))
	for _, c := range cands {
		if !seen[c.OracleId] {
			seen[c.OracleId] = true
			out = append(out, c)
		}
	}
	return out
}

func hasSetNumber(r commonapi.CardRef) bool {
	return r.Set != nil && *r.Set != "" && r.CollectorNumber != nil && *r.CollectorNumber != ""
}

func setNumberKey(set, number string) string {
	return set + "|" + number
}

// nameKey is the lower-case, trimmed name used to match card_names.
func nameKey(name string) string {
	return strings.ToLower(strings.TrimSpace(name))
}

func ptr[T any](v T) *T {
	return &v
}
