// Package carddb implements the read API over the card schema (contracts/cards-database.yaml).
// store.go holds the plain SQL queries; resolve.go and server.go build on them.
package carddb

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
	openapi_types "github.com/oapi-codegen/runtime/types"

	"mtgviz/libs/go-contracts/commonapi"
)

// ErrNotFound is returned by single-row lookups when nothing matches.
var ErrNotFound = errors.New("not found")

// Store runs the read queries. Values always travel as $n parameters.
type Store struct {
	pool *pgxpool.Pool
}

// NewStore wraps an open pool.
func NewStore(pool *pgxpool.Pool) *Store {
	return &Store{pool: pool}
}

// cardSelect reads one card row plus its sorted oracle tag slugs.
// Callers append a WHERE clause on c.oracle_id.
const cardSelect = `
SELECT c.oracle_id, c.name, c.layout, c.mana_cost, c.cmc, c.type_line, c.oracle_text,
       c.colors, c.color_identity, c.keywords, c.legal_commander, c.game_changer,
       c.edhrec_rank, c.faces, c.image_uris,
       COALESCE((SELECT array_agg(t.slug ORDER BY t.slug)
                 FROM card.card_oracle_tags ct
                 JOIN card.oracle_tags t ON t.id = ct.tag_id
                 WHERE ct.oracle_id = c.oracle_id AND t.slug IS NOT NULL), '{}') AS oracle_tags
FROM card.cards c`

// GetCard returns one card, or ErrNotFound.
func (s *Store) GetCard(ctx context.Context, oracleID string) (commonapi.Card, error) {
	row := s.pool.QueryRow(ctx, cardSelect+" WHERE c.oracle_id = $1", oracleID)
	card, err := scanCard(row)
	if errors.Is(err, pgx.ErrNoRows) {
		return commonapi.Card{}, ErrNotFound
	}
	return card, err
}

// GetCards returns every card whose oracle_id is in ids, in one query. Order is not defined.
func (s *Store) GetCards(ctx context.Context, ids []string) ([]commonapi.Card, error) {
	rows, err := s.pool.Query(ctx, cardSelect+" WHERE c.oracle_id = ANY($1)", nonNilStrings(ids))
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	cards := make([]commonapi.Card, 0, len(ids))
	for rows.Next() {
		card, err := scanCard(rows)
		if err != nil {
			return nil, err
		}
		cards = append(cards, card)
	}
	return cards, rows.Err()
}

// GetPrinting returns one printing, or ErrNotFound.
func (s *Store) GetPrinting(ctx context.Context, scryfallID string) (commonapi.Printing, error) {
	const q = `
SELECT scryfall_id, oracle_id, name, set_code, collector_number, lang, rarity, released_at, image_uris
FROM card.printings WHERE scryfall_id = $1`
	var (
		p         commonapi.Printing
		oracleID  *string
		name      *string
		setCode   *string
		number    *string
		lang      *string
		rarity    *string
		released  *time.Time
		imageURIs []byte
	)
	err := s.pool.QueryRow(ctx, q, scryfallID).Scan(&p.ScryfallId, &oracleID, &name, &setCode,
		&number, &lang, &rarity, &released, &imageURIs)
	if errors.Is(err, pgx.ErrNoRows) {
		return p, ErrNotFound
	}
	if err != nil {
		return p, err
	}
	p.OracleId = deref(oracleID)
	p.Name = deref(name)
	p.SetCode = deref(setCode)
	p.CollectorNumber = deref(number)
	p.Lang = lang
	p.Rarity = rarity
	if released != nil {
		p.ReleasedAt = &openapi_types.Date{Time: *released}
	}
	p.ImageUris, err = parseImageURIs(imageURIs)
	return p, err
}

// SearchCards finds cards whose name starts with q or is similar to it (pg_trgm).
// Prefix matches come first, then by similarity. q must already be lower-case.
func (s *Store) SearchCards(ctx context.Context, q string, limit int) ([]commonapi.CardCandidate, error) {
	const sqlText = `
WITH hits AS (
  SELECT DISTINCT ON (c.oracle_id) c.oracle_id, c.name, c.type_line, c.image_uris,
         starts_with(n.name, $1) AS prefix, similarity(n.name, $1) AS sim
  FROM card.card_names n
  JOIN card.cards c ON c.oracle_id = n.oracle_id
  WHERE n.name % $1 OR starts_with(n.name, $1)
  ORDER BY c.oracle_id, prefix DESC, sim DESC
)
SELECT oracle_id, name, type_line, image_uris FROM hits
ORDER BY prefix DESC, sim DESC, name, oracle_id
LIMIT $2`
	rows, err := s.pool.Query(ctx, sqlText, q, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]commonapi.CardCandidate, 0, limit)
	for rows.Next() {
		c, err := scanCandidate(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, c)
	}
	return out, rows.Err()
}

// MatchCombos returns every combo whose cards are all in ids, fewest cards first.
func (s *Store) MatchCombos(ctx context.Context, ids []string) ([]commonapi.Combo, error) {
	const sqlText = `
SELECT cb.id, cb.card_count, cb.bracket_tag, cb.mana_needed, cb.produces, cb.description,
       array_agg(cc.oracle_id ORDER BY cc.oracle_id) AS oracle_ids
FROM card.combos cb
JOIN card.combo_cards cc ON cc.combo_id = cb.id
WHERE cb.id IN (SELECT combo_id FROM card.combo_cards WHERE oracle_id = ANY($1))
GROUP BY cb.id
HAVING count(*) FILTER (WHERE cc.oracle_id = ANY($1)) = count(*)
ORDER BY cb.card_count, cb.id`
	ids = nonNilStrings(ids)
	rows, err := s.pool.Query(ctx, sqlText, ids)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	combos := make([]commonapi.Combo, 0)
	for rows.Next() {
		var c commonapi.Combo
		var produces []string
		if err := rows.Scan(&c.Id, &c.CardCount, &c.BracketTag, &c.ManaNeeded, &produces,
			&c.Description, &c.OracleIds); err != nil {
			return nil, err
		}
		c.Produces = nonNilStrings(produces)
		c.OracleIds = nonNilStrings(c.OracleIds)
		combos = append(combos, c)
	}
	return combos, rows.Err()
}

// DataVersions returns every row of card.data_versions, sorted by source in byte order.
func (s *Store) DataVersions(ctx context.Context) ([]commonapi.DataVersion, error) {
	const sqlText = `
SELECT source, bulk_updated_at, records, loaded_at FROM card.data_versions ORDER BY source COLLATE "C"`
	rows, err := s.pool.Query(ctx, sqlText)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([]commonapi.DataVersion, 0)
	for rows.Next() {
		var v commonapi.DataVersion
		var records *int32
		if err := rows.Scan(&v.Source, &v.BulkUpdatedAt, &records, &v.LoadedAt); err != nil {
			return nil, err
		}
		if records != nil {
			n := int(*records)
			v.Records = &n
		}
		out = append(out, v)
	}
	return out, rows.Err()
}

// printingsByID maps scryfall_id to its oracle_id and our card name, for printings whose card exists.
func (s *Store) printingsByID(ctx context.Context, ids []string) (map[string]match, error) {
	const sqlText = `
SELECT p.scryfall_id, p.oracle_id, c.name
FROM card.printings p
JOIN card.cards c ON c.oracle_id = p.oracle_id
WHERE p.scryfall_id = ANY($1)`
	rows, err := s.pool.Query(ctx, sqlText, ids)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make(map[string]match)
	for rows.Next() {
		var scryfallID string
		var m match
		if err := rows.Scan(&scryfallID, &m.oracleID, &m.name); err != nil {
			return nil, err
		}
		m.scryfallID = scryfallID
		out[scryfallID] = m
	}
	return out, rows.Err()
}

// cardsByOracleID maps oracle_id to our card name, for ids present in card.cards.
func (s *Store) cardsByOracleID(ctx context.Context, ids []string) (map[string]match, error) {
	rows, err := s.pool.Query(ctx, `SELECT oracle_id, name FROM card.cards WHERE oracle_id = ANY($1)`, ids)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make(map[string]match)
	for rows.Next() {
		var m match
		if err := rows.Scan(&m.oracleID, &m.name); err != nil {
			return nil, err
		}
		out[m.oracleID] = m
	}
	return out, rows.Err()
}

// printingsBySetNumber maps "set|number" to a printing. sets are lower case; sets[i] pairs with numbers[i].
func (s *Store) printingsBySetNumber(ctx context.Context, sets, numbers []string) (map[string]match, error) {
	const sqlText = `
SELECT DISTINCT ON (p.set_code, p.collector_number)
       p.set_code, p.collector_number, p.scryfall_id, p.oracle_id, c.name
FROM card.printings p
JOIN card.cards c ON c.oracle_id = p.oracle_id
WHERE (p.set_code, p.collector_number) IN (SELECT * FROM unnest($1::text[], $2::text[]))
ORDER BY p.set_code, p.collector_number, p.scryfall_id`
	rows, err := s.pool.Query(ctx, sqlText, sets, numbers)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make(map[string]match)
	for rows.Next() {
		var set, number string
		var m match
		if err := rows.Scan(&set, &number, &m.scryfallID, &m.oracleID, &m.name); err != nil {
			return nil, err
		}
		out[setNumberKey(set, number)] = m
	}
	return out, rows.Err()
}

// nameHit is one row of card.card_names joined to its card.
type nameHit struct {
	name    string // lower-case name as stored in card_names
	isExact bool
	card    commonapi.CardCandidate
}

// namesLike returns every card_names row for the given lower-case names.
func (s *Store) namesLike(ctx context.Context, names []string) ([]nameHit, error) {
	const sqlText = `
SELECT n.name, n.is_exact, c.oracle_id, c.name, c.type_line, c.image_uris
FROM card.card_names n
JOIN card.cards c ON c.oracle_id = n.oracle_id
WHERE n.name = ANY($1)`
	rows, err := s.pool.Query(ctx, sqlText, names)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []nameHit
	for rows.Next() {
		var h nameHit
		var typeLine *string
		var imageURIs []byte
		if err := rows.Scan(&h.name, &h.isExact, &h.card.OracleId, &h.card.Name, &typeLine, &imageURIs); err != nil {
			return nil, err
		}
		h.card.TypeLine = typeLine
		if h.card.ImageUris, err = parseImageURIs(imageURIs); err != nil {
			return nil, err
		}
		out = append(out, h)
	}
	return out, rows.Err()
}

// trigramCandidates returns up to 5 similar cards for each name, in the same order as names.
// The query runs once for all names, using unnest WITH ORDINALITY and a LATERAL subquery.
func (s *Store) trigramCandidates(ctx context.Context, names []string) ([][]commonapi.CardCandidate, error) {
	const sqlText = `
SELECT q.ord, m.oracle_id, m.name, m.type_line, m.image_uris
FROM unnest($1::text[]) WITH ORDINALITY AS q(query, ord)
CROSS JOIN LATERAL (
  SELECT x.oracle_id, x.name, x.type_line, x.image_uris, x.sim
  FROM (
    SELECT DISTINCT ON (c.oracle_id) c.oracle_id, c.name, c.type_line, c.image_uris,
           similarity(n.name, q.query) AS sim
    FROM card.card_names n
    JOIN card.cards c ON c.oracle_id = n.oracle_id
    WHERE n.name % q.query
    ORDER BY c.oracle_id, sim DESC
  ) x
  ORDER BY x.sim DESC, x.name, x.oracle_id
  LIMIT 5
) m
ORDER BY q.ord, m.sim DESC, m.name, m.oracle_id`
	rows, err := s.pool.Query(ctx, sqlText, names)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := make([][]commonapi.CardCandidate, len(names))
	for rows.Next() {
		var ord int64
		var c commonapi.CardCandidate
		var typeLine *string
		var imageURIs []byte
		if err := rows.Scan(&ord, &c.OracleId, &c.Name, &typeLine, &imageURIs); err != nil {
			return nil, err
		}
		c.TypeLine = typeLine
		if c.ImageUris, err = parseImageURIs(imageURIs); err != nil {
			return nil, err
		}
		out[ord-1] = append(out[ord-1], c)
	}
	return out, rows.Err()
}

// rowScanner is satisfied by both pgx.Row and pgx.Rows.
type rowScanner interface {
	Scan(dest ...any) error
}

// scanCard reads one row written by cardSelect.
func scanCard(row rowScanner) (commonapi.Card, error) {
	var (
		c                                      commonapi.Card
		layout, manaCost, typeLine, oracleText *string
		cmc                                    *float64
		colors, colorIdentity, keywords, tags  []string
		edhrec                                 *int32
		faces, imageURIs                       []byte
	)
	err := row.Scan(&c.OracleId, &c.Name, &layout, &manaCost, &cmc, &typeLine, &oracleText,
		&colors, &colorIdentity, &keywords, &c.LegalCommander, &c.GameChanger,
		&edhrec, &faces, &imageURIs, &tags)
	if err != nil {
		return c, err
	}
	c.Layout = layout
	c.ManaCost = manaCost
	c.OracleText = oracleText
	c.TypeLine = deref(typeLine)
	if cmc != nil {
		c.Cmc = float32(*cmc)
	}
	colors = nonNilStrings(colors)
	keywords = nonNilStrings(keywords)
	tags = nonNilStrings(tags)
	c.Colors = &colors
	c.ColorIdentity = nonNilStrings(colorIdentity)
	c.Keywords = &keywords
	c.OracleTags = &tags
	if edhrec != nil {
		n := int(*edhrec)
		c.EdhrecRank = &n
	}
	if c.Faces, err = parseFaces(faces); err != nil {
		return c, err
	}
	c.ImageUris, err = parseImageURIs(imageURIs)
	return c, err
}

// scanCandidate reads (oracle_id, name, type_line, image_uris) from a search row.
func scanCandidate(row rowScanner) (commonapi.CardCandidate, error) {
	var c commonapi.CardCandidate
	var typeLine *string
	var imageURIs []byte
	if err := row.Scan(&c.OracleId, &c.Name, &typeLine, &imageURIs); err != nil {
		return c, err
	}
	c.TypeLine = typeLine
	var err error
	c.ImageUris, err = parseImageURIs(imageURIs)
	return c, err
}

// parseFaces decodes the faces jsonb array. Each face keeps only the CardFace fields.
func parseFaces(raw []byte) (*[]commonapi.CardFace, error) {
	if isJSONNull(raw) {
		return nil, nil
	}
	var faces []commonapi.CardFace
	if err := json.Unmarshal(raw, &faces); err != nil {
		return nil, err
	}
	return &faces, nil
}

// parseImageURIs decodes an image_uris jsonb object, or returns nil when it is absent.
func parseImageURIs(raw []byte) (*commonapi.ImageUris, error) {
	if isJSONNull(raw) {
		return nil, nil
	}
	var iu commonapi.ImageUris
	if err := json.Unmarshal(raw, &iu); err != nil {
		return nil, err
	}
	return &iu, nil
}

func isJSONNull(raw []byte) bool {
	return len(raw) == 0 || string(raw) == "null"
}

func deref(s *string) string {
	if s == nil {
		return ""
	}
	return *s
}

// nonNilStrings turns a nil slice into an empty one, so JSON shows [] rather than null.
func nonNilStrings(s []string) []string {
	if s == nil {
		return []string{}
	}
	return s
}
