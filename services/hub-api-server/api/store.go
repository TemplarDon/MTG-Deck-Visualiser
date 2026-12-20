package api

// All SQL on the app schema lives here. Functions take a dbtx so the same code runs on the pool
// or inside a transaction.

import (
	"context"
	"encoding/json"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"

	"mtgviz/libs/go-contracts/analysisapi"
	"mtgviz/libs/go-contracts/commonapi"
	"mtgviz/libs/go-contracts/publicapi"
)

// dbtx is the part of *pgxpool.Pool and pgx.Tx that the store uses.
type dbtx interface {
	Exec(ctx context.Context, sql string, args ...any) (pgconn.CommandTag, error)
	Query(ctx context.Context, sql string, args ...any) (pgx.Rows, error)
	QueryRow(ctx context.Context, sql string, args ...any) pgx.Row
}

const defaultThreshold = 2

// importRow is one row of app.imports, with its JSON columns decoded.
type importRow struct {
	ID         int64
	URL        string
	Status     string
	Normalised commonapi.NormalisedDeck
	State      resolvedState
	Preview    *publicapi.ImportPreview
	Pending    *publicapi.PendingChoices
	DeckID     *int64
	CreatedAt  time.Time
}

// cardRow is one line of app.deck_cards.
type cardRow struct {
	OracleID   string
	Board      string
	Qty        int
	Name       string
	ScryfallID *string
	SiteTags   []string
}

// deckRow is one deck with its current version's card count and its intent target.
type deckRow struct {
	ID            int64
	Name          string
	CommanderIDs  []string
	ColorIdentity []string
	SourceSite    string
	SourceURL     *string
	VersionID     int64 // 0 when the deck has no version
	CardCount     int
	TargetBracket *int
	CreatedAt     time.Time
	UpdatedAt     time.Time
	OpenedAt      *time.Time
}

// pendingRow is an import that is not saved yet.
type pendingRow struct {
	ID        int64
	URL       string
	Status    string
	Preview   *publicapi.ImportPreview
	Pending   *publicapi.PendingChoices
	CreatedAt time.Time
}

// decodeJSON unmarshals a jsonb column. A NULL column (empty bytes) leaves v alone.
func decodeJSON(raw []byte, v any) error {
	if len(raw) == 0 {
		return nil
	}
	return json.Unmarshal(raw, v)
}

// jsonArg encodes a value for a jsonb parameter. A nil pointer becomes SQL NULL.
func jsonArg(v any) ([]byte, error) {
	if v == nil {
		return nil, nil
	}
	return json.Marshal(v)
}

// nonNil returns s, or an empty slice when s is nil, so JSON shows [] and not null.
func nonNil(s []string) []string {
	if s == nil {
		return []string{}
	}
	return s
}

// ---------- imports ----------

func (s *Server) loadImport(ctx context.Context, db dbtx, id int64) (importRow, error) {
	var r importRow
	var normalised, resolved, preview, pending []byte
	err := db.QueryRow(ctx, `
		SELECT id, url, status, normalised, resolved, preview, pending_choices, deck_id, created_at
		FROM app.imports WHERE id = $1`, id).
		Scan(&r.ID, &r.URL, &r.Status, &normalised, &resolved, &preview, &pending, &r.DeckID, &r.CreatedAt)
	if errors.Is(err, pgx.ErrNoRows) {
		return r, notFound("Import")
	}
	if err != nil {
		return r, err
	}
	if err := decodeJSON(normalised, &r.Normalised); err != nil {
		return r, err
	}
	if err := decodeJSON(resolved, &r.State); err != nil {
		return r, err
	}
	if len(preview) > 0 {
		r.Preview = new(publicapi.ImportPreview)
		if err := decodeJSON(preview, r.Preview); err != nil {
			return r, err
		}
	}
	if len(pending) > 0 {
		r.Pending = new(publicapi.PendingChoices)
		if err := decodeJSON(pending, r.Pending); err != nil {
			return r, err
		}
	}
	return r, nil
}

// insertImport saves a new import and fills in its id and created_at.
func (s *Server) insertImport(ctx context.Context, db dbtx, r importRow) (importRow, error) {
	normalised, err := json.Marshal(r.Normalised)
	if err != nil {
		return r, err
	}
	resolved, err := json.Marshal(r.State)
	if err != nil {
		return r, err
	}
	preview, err := jsonArg(r.Preview)
	if err != nil {
		return r, err
	}
	pending, err := jsonArg(r.Pending)
	if err != nil {
		return r, err
	}
	err = db.QueryRow(ctx, `
		INSERT INTO app.imports (url, status, normalised, resolved, preview, pending_choices)
		VALUES ($1, $2, $3, $4, $5, $6)
		RETURNING id, created_at`,
		r.URL, r.Status, normalised, resolved, preview, pending).Scan(&r.ID, &r.CreatedAt)
	return r, err
}

// saveImport writes the import's progress: status, the working deck and state, preview, pending choices and deck id.
func (s *Server) saveImport(ctx context.Context, db dbtx, r importRow, status string, deckID *int64) error {
	normalised, err := json.Marshal(r.Normalised)
	if err != nil {
		return err
	}
	resolved, err := json.Marshal(r.State)
	if err != nil {
		return err
	}
	preview, err := jsonArg(r.Preview)
	if err != nil {
		return err
	}
	pending, err := jsonArg(r.Pending)
	if err != nil {
		return err
	}
	_, err = db.Exec(ctx, `
		UPDATE app.imports
		SET status = $2, normalised = $3, resolved = $4, preview = $5, pending_choices = $6,
		    deck_id = $7, updated_at = now()
		WHERE id = $1`,
		r.ID, status, normalised, resolved, preview, pending, deckID)
	return err
}

// pendingImports lists unfinished imports from the last 30 days, newest first.
func (s *Server) pendingImports(ctx context.Context) ([]pendingRow, error) {
	rows, err := s.pool.Query(ctx, `
		SELECT id, url, status, preview, pending_choices, created_at
		FROM app.imports
		WHERE deck_id IS NULL AND status IN ('needs_input', 'ready')
		  AND created_at > now() - interval '30 days'
		ORDER BY created_at DESC, id DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []pendingRow
	for rows.Next() {
		var r pendingRow
		var preview, pending []byte
		if err := rows.Scan(&r.ID, &r.URL, &r.Status, &preview, &pending, &r.CreatedAt); err != nil {
			return nil, err
		}
		if len(preview) > 0 {
			r.Preview = new(publicapi.ImportPreview)
			if err := decodeJSON(preview, r.Preview); err != nil {
				return nil, err
			}
		}
		if len(pending) > 0 {
			r.Pending = new(publicapi.PendingChoices)
			if err := decodeJSON(pending, r.Pending); err != nil {
				return nil, err
			}
		}
		out = append(out, r)
	}
	return out, rows.Err()
}

// ---------- decks ----------

// deckSelect reads a deck with its card count and intent target. Callers add WHERE or ORDER BY.
const deckSelect = `
	SELECT d.id, d.name, d.commander_oracle_ids, d.color_identity, d.source_site, d.source_url,
	       d.current_version_id,
	       COALESCE((SELECT SUM(c.qty) FROM app.deck_cards c
	                 WHERE c.version_id = d.current_version_id AND c.board IN ('commander', 'main')), 0),
	       i.target_bracket, d.created_at, d.updated_at, d.opened_at
	FROM app.decks d
	LEFT JOIN app.deck_intent i ON i.deck_id = d.id`

func scanDeck(row pgx.Row) (deckRow, error) {
	var d deckRow
	var versionID *int64
	var cardCount int64
	var target *int32
	err := row.Scan(&d.ID, &d.Name, &d.CommanderIDs, &d.ColorIdentity, &d.SourceSite, &d.SourceURL,
		&versionID, &cardCount, &target, &d.CreatedAt, &d.UpdatedAt, &d.OpenedAt)
	if err != nil {
		return d, err
	}
	if versionID != nil {
		d.VersionID = *versionID
	}
	d.CardCount = int(cardCount)
	if target != nil {
		t := int(*target)
		d.TargetBracket = &t
	}
	d.CommanderIDs = nonNil(d.CommanderIDs)
	d.ColorIdentity = nonNil(d.ColorIdentity)
	return d, nil
}

// listDecks returns every deck, most recently opened or updated first.
func (s *Server) listDecks(ctx context.Context) ([]deckRow, error) {
	rows, err := s.pool.Query(ctx, deckSelect+`
		ORDER BY GREATEST(d.updated_at, COALESCE(d.opened_at, d.updated_at)) DESC, d.id DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []deckRow
	for rows.Next() {
		d, err := scanDeck(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, d)
	}
	return out, rows.Err()
}

// deckByID returns one deck, or a 404.
func (s *Server) deckByID(ctx context.Context, id int64) (deckRow, error) {
	d, err := scanDeck(s.pool.QueryRow(ctx, deckSelect+` WHERE d.id = $1`, id))
	if errors.Is(err, pgx.ErrNoRows) {
		return d, notFound("Deck")
	}
	return d, err
}

// renameDeck sets the deck's name, or returns a 404.
func (s *Server) renameDeck(ctx context.Context, id int64, name string) error {
	tag, err := s.pool.Exec(ctx, `UPDATE app.decks SET name = $2, updated_at = now() WHERE id = $1`, id, name)
	if err != nil {
		return err
	}
	if tag.RowsAffected() == 0 {
		return notFound("Deck")
	}
	return nil
}

// deletedVersions is what a deleted deck leaves behind in the other services: its version ids, and the decklist
// hashes that no remaining deck uses (reviews are stored per hash, so a hash another deck still has must stay).
type deletedVersions struct {
	versionIDs   []int64
	unusedHashes []string
}

// deleteDeck removes a deck and, by cascade, its versions and cards. Returns a 404 when it doesn't exist, and
// the versions it had so the caller can clear the data other services keep for them.
func (s *Server) deleteDeck(ctx context.Context, id int64) (deletedVersions, error) {
	var out deletedVersions
	rows, err := s.pool.Query(ctx, `SELECT id, decklist_hash FROM app.deck_versions WHERE deck_id = $1`, id)
	if err != nil {
		return out, err
	}
	hashes := []string{}
	for rows.Next() {
		var vid int64
		var hash string
		if err := rows.Scan(&vid, &hash); err != nil {
			rows.Close()
			return out, err
		}
		out.versionIDs = append(out.versionIDs, vid)
		hashes = append(hashes, hash)
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		return out, err
	}
	tag, err := s.pool.Exec(ctx, `DELETE FROM app.decks WHERE id = $1`, id)
	if err != nil {
		return out, err
	}
	if tag.RowsAffected() == 0 {
		return out, notFound("Deck")
	}
	if len(hashes) > 0 {
		hrows, err := s.pool.Query(ctx, `
			SELECT h FROM unnest($1::text[]) AS h
			WHERE NOT EXISTS (SELECT 1 FROM app.deck_versions v WHERE v.decklist_hash = h)`, hashes)
		if err != nil {
			return out, err
		}
		defer hrows.Close()
		for hrows.Next() {
			var h string
			if err := hrows.Scan(&h); err != nil {
				return out, err
			}
			out.unusedHashes = append(out.unusedHashes, h)
		}
		if err := hrows.Err(); err != nil {
			return out, err
		}
	}
	return out, nil
}

// touchOpened sets opened_at to now.
func (s *Server) touchOpened(ctx context.Context, id int64) error {
	_, err := s.pool.Exec(ctx, `UPDATE app.decks SET opened_at = now() WHERE id = $1`, id)
	return err
}

// findDeckBySource returns the newest deck with this site and source deck id.
func findDeckBySource(ctx context.Context, db dbtx, site string, sourceDeckID string) (int64, bool, error) {
	var id int64
	err := db.QueryRow(ctx, `
		SELECT id FROM app.decks WHERE source_site = $1 AND source_deck_id = $2
		ORDER BY id DESC LIMIT 1`, site, sourceDeckID).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		return 0, false, nil
	}
	return id, err == nil, err
}

// insertDeck creates a deck without a version. setCurrentVersion fills in the rest. inserted is false when a deck
// with the same source already exists (a racing import saved it first); the caller then looks that deck up.
func insertDeck(ctx context.Context, db dbtx, name, site string, sourceURL, sourceDeckID *string) (id int64, inserted bool, err error) {
	err = db.QueryRow(ctx, `
		INSERT INTO app.decks (name, source_site, source_url, source_deck_id)
		VALUES ($1, $2, $3, $4)
		ON CONFLICT (source_site, source_deck_id) WHERE source_deck_id IS NOT NULL DO NOTHING
		RETURNING id`, name, site, sourceURL, sourceDeckID).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		return 0, false, nil
	}
	return id, err == nil, err
}

// lockImport locks the import's row until the transaction ends. A second save of the same import waits here, and
// once the first has committed it gets the 409 already_done error.
func lockImport(ctx context.Context, db dbtx, id int64) error {
	var status string
	err := db.QueryRow(ctx, `SELECT status FROM app.imports WHERE id = $1 FOR UPDATE`, id).Scan(&status)
	if errors.Is(err, pgx.ErrNoRows) {
		return notFound("Import")
	}
	if err != nil {
		return err
	}
	if status == statusDone {
		return &apiError{Status: 409, Code: "already_done", Message: "This import is already saved."}
	}
	return nil
}

// versionHead is a deck's current version id and decklist hash.
type versionHead struct {
	ID   int64
	Hash string
}

// currentVersion returns the deck's current version. found is false when there is none.
func currentVersion(ctx context.Context, db dbtx, deckID int64) (head versionHead, found bool, err error) {
	err = db.QueryRow(ctx, `
		SELECT v.id, v.decklist_hash FROM app.decks d
		JOIN app.deck_versions v ON v.id = d.current_version_id
		WHERE d.id = $1`, deckID).Scan(&head.ID, &head.Hash)
	if errors.Is(err, pgx.ErrNoRows) {
		return head, false, nil
	}
	return head, err == nil, err
}

// insertVersion writes a new version and its cards.
func insertVersion(ctx context.Context, db dbtx, deckID int64, hash string, cards []cardRow) (int64, error) {
	var versionID int64
	err := db.QueryRow(ctx, `
		INSERT INTO app.deck_versions (deck_id, decklist_hash) VALUES ($1, $2) RETURNING id`,
		deckID, hash).Scan(&versionID)
	if err != nil {
		return 0, err
	}
	for _, c := range cards {
		_, err := db.Exec(ctx, `
			INSERT INTO app.deck_cards (version_id, oracle_id, board, qty, name, scryfall_id, site_tags)
			VALUES ($1, $2, $3, $4, $5, $6, $7)`,
			versionID, c.OracleID, c.Board, c.Qty, c.Name, c.ScryfallID, nonNil(c.SiteTags))
		if err != nil {
			return 0, err
		}
	}
	return versionID, nil
}

// setCurrentVersion points the deck at a version and refreshes its commander ids and colour identity.
func setCurrentVersion(ctx context.Context, db dbtx, deckID, versionID int64, commanders, colours []string) error {
	_, err := db.Exec(ctx, `
		UPDATE app.decks
		SET current_version_id = $2, commander_oracle_ids = $3, color_identity = $4, updated_at = now()
		WHERE id = $1`, deckID, versionID, nonNil(commanders), nonNil(colours))
	return err
}

// versionCategories returns the site categories of one version's cards, keyed by "oracle_id/board".
func versionCategories(ctx context.Context, db dbtx, versionID int64) (map[string][]string, error) {
	rows, err := db.Query(ctx, `
		SELECT oracle_id::text, board, site_tags FROM app.deck_cards
		WHERE version_id = $1 AND cardinality(site_tags) > 0 ORDER BY oracle_id, board, scryfall_id`, versionID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := map[string][]string{}
	for rows.Next() {
		var oracleID, board string
		var tags []string
		if err := rows.Scan(&oracleID, &board, &tags); err != nil {
			return nil, err
		}
		key := oracleID + "/" + board
		if _, seen := out[key]; !seen {
			out[key] = tags
		}
	}
	return out, rows.Err()
}

// versionCards returns the cards of one version in the shape the analysis service takes.
func versionCards(ctx context.Context, db dbtx, versionID int64) ([]analysisapi.DeckCardInput, error) {
	rows, err := db.Query(ctx, `
		SELECT oracle_id, qty, board FROM app.deck_cards
		WHERE version_id = $1 ORDER BY board, oracle_id`, versionID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []analysisapi.DeckCardInput{}
	for rows.Next() {
		var c analysisapi.DeckCardInput
		var board string
		if err := rows.Scan(&c.OracleId, &c.Qty, &board); err != nil {
			return nil, err
		}
		c.Board = commonapi.Board(board)
		out = append(out, c)
	}
	return out, rows.Err()
}

// ---------- intent ----------

// getIntent returns the deck's intent. A deck without one gets all nulls.
func getIntent(ctx context.Context, db dbtx, deckID int64) (commonapi.Intent, error) {
	var in commonapi.Intent
	var target *int32
	var winTurn, comboTiming *string
	err := db.QueryRow(ctx, `
		SELECT target_bracket, win_turn, is_cedh, combo_timing FROM app.deck_intent WHERE deck_id = $1`,
		deckID).Scan(&target, &winTurn, &in.IsCedh, &comboTiming)
	if errors.Is(err, pgx.ErrNoRows) {
		return commonapi.Intent{}, nil
	}
	if err != nil {
		return in, err
	}
	if target != nil {
		t := int(*target)
		in.TargetBracket = &t
	}
	if winTurn != nil {
		w := commonapi.IntentWinTurn(*winTurn)
		in.WinTurn = &w
	}
	if comboTiming != nil {
		c := commonapi.IntentComboTiming(*comboTiming)
		in.ComboTiming = &c
	}
	return in, nil
}

// upsertIntent saves the intent answers for a deck.
func upsertIntent(ctx context.Context, db dbtx, deckID int64, in commonapi.Intent) error {
	var target *int32
	if in.TargetBracket != nil {
		t := int32(*in.TargetBracket)
		target = &t
	}
	var winTurn, comboTiming *string
	if in.WinTurn != nil {
		w := string(*in.WinTurn)
		winTurn = &w
	}
	if in.ComboTiming != nil {
		c := string(*in.ComboTiming)
		comboTiming = &c
	}
	_, err := db.Exec(ctx, `
		INSERT INTO app.deck_intent (deck_id, target_bracket, win_turn, is_cedh, combo_timing, updated_at)
		VALUES ($1, $2, $3, $4, $5, now())
		ON CONFLICT (deck_id) DO UPDATE SET
		  target_bracket = EXCLUDED.target_bracket, win_turn = EXCLUDED.win_turn,
		  is_cedh = EXCLUDED.is_cedh, combo_timing = EXCLUDED.combo_timing, updated_at = now()`,
		deckID, target, winTurn, in.IsCedh, comboTiming)
	return err
}

// ---------- settings ----------

// getThreshold returns the extra turn threshold, or the default when it isn't set.
func getThreshold(ctx context.Context, db dbtx) (int, error) {
	var raw []byte
	err := db.QueryRow(ctx, `SELECT value FROM app.settings WHERE key = 'extra_turn_threshold'`).Scan(&raw)
	if errors.Is(err, pgx.ErrNoRows) {
		return defaultThreshold, nil
	}
	if err != nil {
		return 0, err
	}
	var v int
	if err := json.Unmarshal(raw, &v); err != nil {
		return 0, err
	}
	return v, nil
}

// putThreshold saves the extra turn threshold.
func putThreshold(ctx context.Context, db dbtx, v int) error {
	raw, err := json.Marshal(v)
	if err != nil {
		return err
	}
	_, err = db.Exec(ctx, `
		INSERT INTO app.settings (key, value) VALUES ('extra_turn_threshold', $1)
		ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value`, raw)
	return err
}

// latestDoneImport returns the newest saved import of this deck. A reimport carries its choices over. found is
// false when the deck has no saved import.
func (s *Server) latestDoneImport(ctx context.Context, deckID int64) (importRow, bool, error) {
	var id int64
	err := s.pool.QueryRow(ctx, `
		SELECT id FROM app.imports WHERE deck_id = $1 AND status = $2
		ORDER BY id DESC LIMIT 1`, deckID, statusDone).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		return importRow{}, false, nil
	}
	if err != nil {
		return importRow{}, false, err
	}
	r, err := s.loadImport(ctx, s.pool, id)
	return r, err == nil, err
}

// lockDeckLink serialises reimports of one deck until the transaction ends, so two reimports can't both store an import.
func lockDeckLink(ctx context.Context, db dbtx, deckID int64) error {
	_, err := db.Exec(ctx, `SELECT pg_advisory_xact_lock($1)`, deckID)
	return err
}

// openImportForLink returns the newest unfinished import for this link, if there is one.
func openImportForLink(ctx context.Context, db dbtx, link string) (int64, bool, error) {
	var id int64
	err := db.QueryRow(ctx, `
		SELECT id FROM app.imports WHERE url = $1 AND status = $2 AND deck_id IS NULL
		ORDER BY id DESC LIMIT 1`, link, statusNeedsInput).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		return 0, false, nil
	}
	return id, err == nil, err
}
